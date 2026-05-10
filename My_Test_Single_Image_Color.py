import torch
import torch.nn.functional as F
import numpy as np
import cv2
import os
from torchvision import transforms
from PIL import Image, ImageDraw, ImageFont

from lib.SINet_V2 import Network  # 导入模型
from utils.heatmap import heatmap
from utils.metric import cal_fm, cal_mae, cal_sm, cal_em

# 参数设置
testsize = 352
pth_path = './Weights/Net_epoch_best.pth'
image_path = './Datasets/TestDataset/CAMO/Imgs/camourflage_01082.jpg'
gt_path = './Datasets/TestDataset/CAMO/GT/camourflage_01082.png'
output_dir = './Save_Single_Map/'

image_size = cv2.imread(image_path).shape[1::-1]
os.makedirs(output_dir, exist_ok=True)

image_name_no_ext = os.path.splitext(os.path.basename(image_path))[0]
save_path = os.path.join(output_dir, f"{image_name_no_ext}.png")
save_heat_path = os.path.join(output_dir, f"{image_name_no_ext}_heatmap.png")

# 加载模型
model = Network(channel=32, imagenet_pretrained=False).cuda()
model.load_state_dict(torch.load(pth_path,weights_only=True))
model.eval()

# 图像预处理
transform = transforms.Compose([
    transforms.Resize((testsize, testsize)),
    transforms.ToTensor(),
    transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225])
])

with open(image_path, 'rb') as f:
    image = Image.open(f).convert('RGB')
image = transform(image).unsqueeze(0).cuda()

# 推理
with torch.no_grad():
    _, _, _, res = model(image)
    res = F.interpolate(res, size=image_size[::-1], mode='bilinear', align_corners=False)
    res = res.sigmoid().cpu().numpy().squeeze()

res = (res - res.min()) / (res.max() - res.min() + 1e-8)
cv2.imwrite(save_path, res * 255)
heatmap(res, image, save_heat_path, image_size)

print(f"预测完成，结果已保存至: {save_path}")
print(f"预测完成，叠加结果已保存至: {save_heat_path}")

# 计算评估指标
def load_image(image_path, grayscale=True):
    img = cv2.imread(image_path, cv2.IMREAD_GRAYSCALE if grayscale else cv2.IMREAD_COLOR)
    return img / 255.0

pred, gt = load_image(save_path), load_image(gt_path)
sm, em, mae, fm = cal_sm().cal(pred, gt), cal_em().cal(pred, gt), cal_mae().cal(pred, gt), cal_fm().cal(pred, gt)[2]
print(f"S-measure: {sm:.4f}, F-measure: {fm:.4f}, E-measure: {em:.4f}, MAE: {mae:.4f}")

# 读取热力图
heatmap_img_pil = Image.open(save_heat_path)
draw = ImageDraw.Draw(heatmap_img_pil)

font_path = "C:/Windows/Fonts/simhei.ttf"
# 计算合适的字体大小（根据图像高度自适应）
base_font_size = max(10, image_size[1] // 25)  # 例如高度1000，字体40；高度500，字体20
font = ImageFont.truetype(font_path, base_font_size)

# 动态调整文本间距（防止溢出）
line_spacing = int(base_font_size * 1.5)  # 行间距是字体大小的1.5倍
start_x, start_y = image_size[0] - 250, max(10, image_size[1] // 20)  # 确保文本不贴边界

# 计算文本位置
text_position = [
    (start_x, start_y),  # S-measure
    (start_x, start_y + line_spacing),  # F-measure
    (start_x, start_y + 2 * line_spacing),  # E-measure
    (start_x, start_y + 3 * line_spacing),  # MAE
    (start_x, start_y + 4 * line_spacing)   # Status Text
]

# 伪装目标判断标准

if sm <= 0.75 and em <= 0.75 and fm <= 0.70 and mae >= 0.09:
    status_text = "高度伪装"
elif 0.75 < sm <= 0.80 and 0.75 < em <= 0.90 and 0.70 < fm <= 0.90 and 0.09 > mae >= 0.05:
    status_text = "中度伪装"
else:
    status_text = "普通伪装"

print(f"伪装状态: {status_text}")
#status_color = (255, 0, 0) if is_highly_camouflaged else (0, 255, 0)

# 添加文本
draw.text(text_position[0], f"S: {sm:.4f}", font=font, fill=(0, 255, 255))
draw.text(text_position[1], f"F: {fm:.4f}", font=font, fill=(0, 255, 255))
draw.text(text_position[2], f"E: {em:.4f}", font=font, fill=(0, 255, 255))
draw.text(text_position[3], f"MAE: {mae:.4f}", font=font, fill=(0, 255, 255))
draw.text(text_position[4], status_text, font=font, fill=(255, 0, 0))

# 保存更新后的热力图
heatmap_img_pil.save(save_heat_path)
print(f"已更新热力图，标注伪装情况: {save_heat_path}")
