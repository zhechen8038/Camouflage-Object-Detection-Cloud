// 获取 flash 消息元素
const flashMessage = document.getElementById('flash-message');

// 如果 flash 消息存在，设置 3 秒后自动消失
if (flashMessage) {
    setTimeout(() => {
        flashMessage.classList.add('fade-out'); // 添加渐隐效果
        setTimeout(() => {
            flashMessage.style.display = 'none'; // 完全隐藏
        }, 500); // 等待渐隐动画完成
    }, 3000); // 3 秒后开始渐隐
}
