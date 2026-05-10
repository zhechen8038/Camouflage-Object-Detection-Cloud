from flask import Flask, request, render_template, send_from_directory, redirect, url_for, flash, session
from flask_toastr import Toastr
import os
import torch
import torch.nn.functional as F
import numpy as np
import cv2
from torchvision import transforms
from PIL import Image
from lib.SINet_V2 import Network
from waitress import serve
from database import mysql, init_db
from MySQLdb import IntegrityError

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

@app.route('/home')
def home():
    return render_template('index.html')
@app.route('/')
def root():
    return redirect(url_for('home'))  # 默认跳转到 home 界面
# 登录路由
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
            flash('Login successful!', 'success')
            return redirect(url_for('index_old'))
        else:
            flash('Invalid username or password', 'error')

    return render_template('login.html')

# 注册路由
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
            # 检查用户名是否已存在
            cur.execute('SELECT * FROM users WHERE username = %s', (username,))
            if cur.fetchone():
                flash('用户已存在，请选择其他用户!', 'error')
            else:
                # 插入新用户
                cur.execute('INSERT INTO users (username, email, password) VALUES (%s, %s, %s)',
                            (username, email, password))
                mysql.connection.commit()
                flash('注册成功！请登录。', 'success')
                return redirect(url_for('login'))
        except IntegrityError:
            flash('用户已存在，请选择其他用户！', 'error')
        finally:
            cur.close()

    return render_template('login.html')

# 图片上传和预测路由
@app.route('/index_old', methods=['GET', 'POST'])
def index_old():
    if not session.get('logged_in'):
        return redirect(url_for('login'))

    if request.method == 'POST':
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
            res_gray = (res * 255).astype(np.uint8)
            res_path = os.path.join(output_dir, f"pred_{file.filename}")
            cv2.imwrite(res_path, res_gray)

            # 将原图和预测结果拼接为对比图
            image_resized = image.resize((testsize, testsize))
            image_np = np.array(image_resized)
            res_color = cv2.applyColorMap(res_gray, cv2.COLORMAP_JET)
            compare_image = np.hstack((image_np, res_color))
            compare_path = os.path.join(output_dir, f"compare_{file.filename}")
            cv2.imwrite(compare_path, compare_image)

            # 返回结果页面
            return render_template('index_old.html',
                                 original_image=file.filename,
                                 predicted_image=f"pred_{file.filename}",
                                 compare_image=f"compare_{file.filename}")
    return render_template('index_old.html')

# 结果图片路由
@app.route('/results/<filename>')
def results(filename):
    return send_from_directory(output_dir, filename)

# 登出路由
@app.route('/logout')
def logout():
    session.pop('logged_in', None)
    session.pop('username', None)
    flash('You have been logged out.', 'success')
    return redirect(url_for('login'))

@app.route('/about_old')
def about_old():
    return render_template('about_old.html')  # 假设您有一个 about.html 模板

@app.route('/contact_old')
def contact_old():
    return render_template('contact_old.html')  # 假设您有一个 contact.html 模板

if __name__ == '__main__':
    # app.run(debug=True)  # 开发环境
    serve(app, host='0.0.0.0', port=5000, threads=40)  # 使用 4 个线程