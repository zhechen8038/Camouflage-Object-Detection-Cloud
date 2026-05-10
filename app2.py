from flask import Flask, request, render_template, send_from_directory, redirect, url_for, flash, session,jsonify
from flask_toastr import Toastr
import os
import torch
import torch.nn.functional as F
import numpy as np
import cv2
from torchvision import transforms
from PIL import Image, ImageDraw, ImageFont
from lib.SINet_V2 import Network
from waitress import serve
from database import mysql, init_db
from MySQLdb import IntegrityError
from utils.metric import cal_fm, cal_mae, cal_sm, cal_em
from utils.heatmap import heatmap as generate_heatmap
from zhipuai import ZhipuAI
import base64
from datetime import datetime


def call_glm4v_flash(image_path: str, question: str, api_key: str) -> str:
    """
    调用 GLM-4V-Flash 分析图像
    :param image_path: 图片路径（支持 JPG/PNG）
    :param question: 问题文本（如"分析图中的伪装机制"）
    :param api_key: 你的智谱API Key
    :return: 模型生成的文本回答
    """
    # 初始化客户端
    client = ZhipuAI(api_key=api_key)

    # 将图片转为Base64
    with open(image_path, "rb") as f:
        img_b64 = base64.b64encode(f.read()).decode()

    try:
        # 调用多模态API
        response = client.chat.completions.create(
            model="glm-4v-flash",  # 指定Flash版本
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": question},
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{img_b64}"}}
                    ]
                }
            ],
            max_tokens=1000  # 限制回答长度
        )
        return response.choices[0].message.content

    except Exception as e:
        error_msg = f"""
                AI分析失败，原因：{str(e)}。
                建议操作：
                1. 检查API Key是否有效
                2. 确认图片大小≤10MB
                3. 稍后重试
                """
        return error_msg
app = Flask(__name__)
app.secret_key = 'supersecretkey'
toastr = Toastr(app)



# 初始化数据库
init_db(app)

# 参数设置
testsize = 352
pth_path = './Weights/Net_epoch_best.pth'
output_dir = './Save_Single_Map/'

# 确保输出目录存在
os.makedirs(output_dir, exist_ok=True)

# 创建模型
model = Network(channel=32, imagenet_pretrained=False).cuda()
model.load_state_dict(torch.load(pth_path, map_location='cuda', weights_only=True))
model.cuda()
model.eval()

# 图像预处理
transform = transforms.Compose([
    transforms.Resize((testsize, testsize)),
    transforms.ToTensor(),
    transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225])
])


def analyze_camouflage(pred_map, image_path, gt_path=None):
    """分析伪装状态并返回指标和状态文本"""
    # 加载预测图和ground truth(如果有)
    pred = pred_map  # 直接使用传入的预测图(已归一化)

    if gt_path and os.path.exists(gt_path):
        # 如果有ground truth，加载并计算指标
        gt = cv2.imread(gt_path, cv2.IMREAD_GRAYSCALE) / 255.0
        gt = cv2.resize(gt, (pred_map.shape[1], pred_map.shape[0]))

        sm = cal_sm().cal(pred, gt)
        em = cal_em().cal(pred, gt)
        mae = cal_mae().cal(pred, gt)
        fm = cal_fm().cal(pred, gt)[2]
    else:
        # 如果没有GT，基于预测图本身计算一些基本指标
        # 这里使用预测图的平均值和标准差作为替代指标
        mean_val = np.mean(pred)
        std_val = np.std(pred)

        # 模拟指标计算(因为没有GT，这些值仅供参考)
        sm = 0.8 - (mean_val * 0.5)  # 模拟S-measure
        em = 0.85 - (std_val * 2)  # 模拟E-measure
        mae = mean_val  # 使用均值作为MAE的替代
        fm = 0.75 - (std_val * 1.5)  # 模拟F-measure

    # 伪装目标判断标准
    if sm <= 0.75 and em <= 0.75 and fm <= 0.70 and mae >= 0.09:
        status_text = "高度伪装"
    elif 0.75 < sm <= 0.80 and 0.75 < em <= 0.90 and 0.70 < fm <= 0.90 and 0.09 > mae >= 0.05:
        status_text = "中度伪装"
    else:
        status_text = "普通伪装"

    return {
        'sm': sm,
        'em': em,
        'mae': mae,
        'fm': fm,
        'status_text': status_text
    }


def create_heatmap(image_path, pred_map, output_path, gt_path=None):
    """创建热力图并添加指标信息"""
    # 读取原始图像
    original_img = Image.open(image_path).convert('RGB')
    original_size = original_img.size

    # 将原始图像转换为tensor并进行预处理
    img_tensor = transform(original_img).unsqueeze(0).cuda()

    # 调整预测图大小以匹配原始图像
    pred_map_resized = cv2.resize(pred_map, original_size)

    # 使用utils.heatmap模块生成热力图
    generate_heatmap(pred_map_resized, img_tensor, output_path, original_size)

    # 分析伪装状态(现在传入GT路径)
    analysis = analyze_camouflage(pred_map_resized, image_path, gt_path)

    # 打开生成的热力图图像添加文本标注
    heatmap_img = Image.open(output_path)
    draw = ImageDraw.Draw(heatmap_img)

    try:
        font_path = "C:/Windows/Fonts/simhei.ttf"
        base_font_size = max(10, original_size[1] // 25)  # 自适应字体大小
        font = ImageFont.truetype(font_path, base_font_size)
    except:
        font = ImageFont.load_default()

    # 动态调整文本位置
    line_spacing = int(base_font_size * 1.5)
    start_x, start_y = original_size[0] - 250, max(10, original_size[1] // 20)

    # 添加文本
    draw.text((start_x, start_y), f"S: {analysis['sm']:.4f}", font=font, fill=(0, 255, 255))
    draw.text((start_x, start_y + line_spacing), f"F: {analysis['fm']:.4f}", font=font, fill=(0, 255, 255))
    draw.text((start_x, start_y + 2 * line_spacing), f"E: {analysis['em']:.4f}", font=font, fill=(0, 255, 255))
    draw.text((start_x, start_y + 3 * line_spacing), f"MAE: {analysis['mae']:.4f}", font=font, fill=(0, 255, 255))
    draw.text((start_x, start_y + 4 * line_spacing), f"状态: {analysis['status_text']}", font=font, fill=(255, 0, 0))

    # 保存结果
    heatmap_img.save(output_path)
    return analysis


# 其余的路由和函数保持不变...
@app.route('/home')
def home():
    return render_template('index.html')


@app.route('/')
def root():
    return redirect(url_for('home'))

@app.route('/help')
def help():
    return render_template('help.html')

@app.route('/about')
def about():
    return render_template('about.html')

@app.route('/contact')
def contact():
    return render_template('contact.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST' and 'login-submit' in request.form:
        username = request.form['login-username']
        password = request.form['login-password']

        cur = mysql.connection.cursor()
        cur.execute('SELECT * FROM users WHERE username = %s AND password = %s', (username, password))
        user = cur.fetchone()
        cur.close()

        if user:
            session['logged_in'] = True
            session['username'] = username
            flash('登录成功!', 'success')
            return redirect(url_for('help'))
        else:
            flash('用户名或密码无效', 'error')

    return render_template('login1.html')


@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST' and 'register-submit' in request.form:
        username = request.form['register-username']
        email = request.form['register-email']
        password = request.form['register-password']
        confirm_password = request.form['register-confirm-password']

        if password != confirm_password:
            flash('两次输入的密码不匹配!', 'danger')
            return redirect(url_for('register'))

        cur = mysql.connection.cursor()
        try:
            cur.execute('SELECT * FROM users WHERE username = %s', (username,))
            if cur.fetchone():
                flash('用户已存在，请选择其他用户!', 'error')
            else:
                cur.execute('INSERT INTO users (username, email, password) VALUES (%s, %s, %s)',
                            (username, email, password))
                mysql.connection.commit()
                flash('注册成功！请登录。', 'success')
                return redirect(url_for('login'))
        except IntegrityError:
            flash('用户已存在，请选择其他用户！', 'error')
        finally:
            cur.close()

    return render_template('login1.html')


@app.route('/index_old', methods=['GET', 'POST'])
def index_old():
    if not session.get('logged_in'):
        return redirect(url_for('login'))

    if request.method == 'POST':
        file = request.files['file']
        # 获取用户输入的问题或使用默认问题
        user_question = request.form.get('question', '')

        if file:
            # 保存上传的图片
            image_path = os.path.join(output_dir, file.filename)
            file.save(image_path)

            # 读取和预处理图片
            with open(image_path, 'rb') as f:
                image = Image.open(f).convert('RGB')
            image_tensor = transform(image).unsqueeze(0).cuda()

            # 前向推理
            with torch.no_grad():
                _, _, _, res = model(image_tensor)
                res = F.interpolate(res, size=(testsize, testsize), mode='bilinear', align_corners=False)
                res = res.sigmoid().data.cpu().numpy().squeeze()

            # 归一化
            res = (res - res.min()) / (res.max() - res.min() + 1e-8)

            # 将预测结果保存为图片
            pred_path = os.path.join(output_dir, f"pred_{file.filename}")
            cv2.imwrite(pred_path, (res * 255).astype(np.uint8))

            # 尝试获取对应的GT图像路径
            gt_path = None

            # 假设GT图像与输入图像同名但扩展名为.png，放在GT目录下
            gt_filename = os.path.splitext(file.filename)[0] + '.png'
            possible_gt_paths = [
                os.path.join('./Datasets/TestDataset/CAMO/GT/', gt_filename),
                os.path.join('./Datasets/TestDataset/COD10K/GT/', gt_filename),
                os.path.join('./Datasets/TestDataset/NC4K/GT/', gt_filename)
            ]

            for path in possible_gt_paths:
                if os.path.exists(path):
                    gt_path = path
                    break

            # 创建热力图并分析
            heatmap_path = os.path.join(output_dir, f"heatmap_{file.filename}")
            analysis = create_heatmap(image_path, res, heatmap_path, gt_path)

            # ===== 新增：调用GLM-4V-Flash分析热力图 =====
            # question = """
            #             你是一个军事伪装分析专家，请根据热力图回答：
            #             1. 图中的伪装物体是什么？
            #             2. 图中高亮区域（红色）的伪装技术可能是什么？
            #             3. 这些区域的伪装效果如何评估？
            #             4. 如何加强对伪装物体的识别？
            #             5. 可以采用哪些技术对伪装物体进行识别？
            #             用中文分点回答，语言简洁专业。
            #             """
            api_key = "05bf335a4a9d43b499cb6247e48d4302.WPOolvRcOVPxY129"  # 替换为你的智谱API Key



            ai_analysis = call_glm4v_flash(
                image_path=heatmap_path,  # 传入热力图路径
                question=user_question,  # 使用用户输入的问题
                api_key=api_key
            )


            # 返回结果页面
            return render_template('index_old.html',
                                   original_image=file.filename,
                                   predicted_image=f"pred_{file.filename}",
                                   heatmap_image=f"heatmap_{file.filename}",
                                   analysis=analysis,
                                   ai_analysis=ai_analysis,  # 大模型生成的文本分析
                                   now=datetime.now(),  # 添加当前时间
                                   has_gt=gt_path is not None,
                                   user_question=user_question)   # 将用户问题传回模板

    return render_template('index_old.html',now=datetime.now())


@app.route('/results/<filename>')
def results(filename):
    return send_from_directory(output_dir, filename)


@app.route('/logout')
def logout():
    session.pop('logged_in', None)
    session.pop('username', None)
    flash('您已登出。', 'success')
    return redirect(url_for('login'))


@app.route('/about_old',methods=['GET', 'POST'])
def about_old():
    if not session.get('logged_in'):
        return redirect(url_for('login'))

    if request.method == 'POST':
        # 获取用户输入的问题或使用默认问题
        user_question = request.form.get('question', '')
        file = request.files['file']
        if file:
            # 保存上传的图片
            image_path = os.path.join(output_dir, file.filename)
            file.save(image_path)

            # 读取和预处理图片
            with open(image_path, 'rb') as f:
                image = Image.open(f).convert('RGB')
            image_tensor = transform(image).unsqueeze(0).cuda()

            # 前向推理
            with torch.no_grad():
                _, _, _, res = model(image_tensor)
                res = F.interpolate(res, size=(testsize, testsize), mode='bilinear', align_corners=False)
                res = res.sigmoid().data.cpu().numpy().squeeze()

            # 归一化
            res = (res - res.min()) / (res.max() - res.min() + 1e-8)

            # 将预测结果保存为图片
            pred_path = os.path.join(output_dir, f"pred_{file.filename}")
            cv2.imwrite(pred_path, (res * 255).astype(np.uint8))

            # 尝试获取对应的GT图像路径
            gt_path = None
            # 假设GT图像与输入图像同名但扩展名为.png，放在GT目录下
            gt_filename = os.path.splitext(file.filename)[0] + '.png'
            possible_gt_paths = [
                os.path.join('./Datasets/TestDataset/CAMO/GT/', gt_filename),
                os.path.join('./Datasets/TestDataset/COD10K/GT/', gt_filename),
                os.path.join('./Datasets/TestDataset/NC4K/GT/', gt_filename)
            ]

            for path in possible_gt_paths:
                if os.path.exists(path):
                    gt_path = path
                    break

            # 创建热力图并分析
            heatmap_path = os.path.join(output_dir, f"heatmap_{file.filename}")
            analysis = create_heatmap(image_path, res, heatmap_path, gt_path)

            # ===== 新增：调用GLM-4V-Flash分析热力图 =====
            # question = """
            #             你是一个病灶分析专家，请根据热力图回答：
            #             1. 图中的病灶是什么？
            #             2. 这些区域的病灶隐秘效果如何评估？
            #             3. 这些病灶可能诱发的疾病？
            #             5. 可以采用哪些技术对病灶进行治疗？
            #             用中文分点回答，语言简洁专业。
            #             """
            api_key = "05bf335a4a9d43b499cb6247e48d4302.WPOolvRcOVPxY129"  # 替换为你的智谱API Key



            ai_analysis = call_glm4v_flash(
                image_path=heatmap_path,  # 传入热力图路径
                question=user_question,
                api_key=api_key
            )
            # 返回结果页面
            return render_template('about_old.html',
                                   original_image=file.filename,
                                   predicted_image=f"pred_{file.filename}",
                                   heatmap_image=f"heatmap_{file.filename}",
                                   analysis=analysis,
                                   ai_analysis=ai_analysis,  # 大模型生成的文本分析
                                   now=datetime.now(),  # 添加当前时间
                                   has_gt=gt_path is not None,
                                   user_question=user_question)  # 添加has_gt标识

    return render_template('about_old.html',now=datetime.now())


@app.route('/contact_old',methods=['GET', 'POST'])
def contact_old():
    if not session.get('logged_in'):
        return redirect(url_for('login'))

    if request.method == 'POST':
        # 获取用户输入的问题或使用默认问题
        user_question = request.form.get('question', '')
        file = request.files['file']
        if file:
            # 保存上传的图片
            image_path = os.path.join(output_dir, file.filename)
            file.save(image_path)

            # 读取和预处理图片
            with open(image_path, 'rb') as f:
                image = Image.open(f).convert('RGB')
            image_tensor = transform(image).unsqueeze(0).cuda()

            # 前向推理
            with torch.no_grad():
                _, _, _, res = model(image_tensor)
                res = F.interpolate(res, size=(testsize, testsize), mode='bilinear', align_corners=False)
                res = res.sigmoid().data.cpu().numpy().squeeze()

            # 归一化
            res = (res - res.min()) / (res.max() - res.min() + 1e-8)

            # 将预测结果保存为图片
            pred_path = os.path.join(output_dir, f"pred_{file.filename}")
            cv2.imwrite(pred_path, (res * 255).astype(np.uint8))

            # 尝试获取对应的GT图像路径
            gt_path = None
            # 假设GT图像与输入图像同名但扩展名为.png，放在GT目录下
            gt_filename = os.path.splitext(file.filename)[0] + '.png'
            possible_gt_paths = [
                os.path.join('./Datasets/TestDataset/CAMO/GT/', gt_filename),
                os.path.join('./Datasets/TestDataset/COD10K/GT/', gt_filename),
                os.path.join('./Datasets/TestDataset/NC4K/GT/', gt_filename)
            ]

            for path in possible_gt_paths:
                if os.path.exists(path):
                    gt_path = path
                    break

            # 创建热力图并分析
            heatmap_path = os.path.join(output_dir, f"heatmap_{file.filename}")
            analysis = create_heatmap(image_path, res, heatmap_path, gt_path)

            # ===== 新增：调用GLM-4V-Flash分析热力图 =====
            # question = """
            #             你是一个农害分析专家，请根据热力图回答：
            #             1. 图中的虫害是什么？
            #             2. 这些区域的虫害隐秘效果如何评估？
            #             3. 如何加强对该种虫害的预防？
            #             5. 可以采用哪些技术对该种虫害进行治理？
            #             用中文分点回答，语言简洁专业。
            #             """
            api_key = "05bf335a4a9d43b499cb6247e48d4302.WPOolvRcOVPxY129"  # 替换为你的智谱API Key



            ai_analysis = call_glm4v_flash(
                image_path=heatmap_path,  # 传入热力图路径
                question=user_question,
                api_key=api_key
            )

            # 返回结果页面
            return render_template('contact_old.html',
                                   original_image=file.filename,
                                   predicted_image=f"pred_{file.filename}",
                                   heatmap_image=f"heatmap_{file.filename}",
                                   analysis=analysis,
                                   ai_analysis=ai_analysis,  # 大模型生成的文本分析
                                   now=datetime.now(),  # 添加当前时间
                                   has_gt=gt_path is not None,
                                   user_question=user_question)  # 将用户问题传回模板

    return render_template('contact_old.html',now=datetime.now())


if __name__ == '__main__':
    # app.run(debug=True)  # 开发环境
    serve(app, host='0.0.0.0', port=5000, threads=40)