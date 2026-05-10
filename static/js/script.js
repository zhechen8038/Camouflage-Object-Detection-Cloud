document.addEventListener('DOMContentLoaded', function () {
    const fileInput = document.getElementById('file');
    const fileInfo = document.getElementById('file-info');
    const fileName = document.getElementById('file-name');
    const fileSize = document.getElementById('file-size');
    const preview = document.getElementById('preview');
    const previewImage = document.getElementById('preview-image');
    const loading = document.getElementById('loading');
    const form = document.querySelector('form');
    const submitBtn = document.getElementById('submit-btn');
    const flashMessage = document.getElementById('flash-message');

    // Flash 消息自动消失
    if (flashMessage) {
        setTimeout(() => {
            flashMessage.classList.add('fade-out');
            setTimeout(() => {
                flashMessage.style.display = 'none';
            }, 500);
        }, 3000);
    }

    // 文件选择事件
    fileInput.addEventListener('change', function (event) {
        const file = event.target.files[0];

        if (file) {
            // 验证文件类型
            const allowedExtensions = /(\.jpg|\.jpeg|\.png|\.gif)$/i;
            if (!allowedExtensions.exec(file.name)) {
                showAlert('仅支持 JPEG、PNG 和 GIF 格式的图片！');
                resetFileInput();
                return;
            }

            // 验证文件大小
            const maxSize = 5 * 1024 * 1024; // 5MB
            if (file.size > maxSize) {
                showAlert('文件大小不能超过 5MB！');
                resetFileInput();
                return;
            }

            // 显示文件信息
            fileName.textContent = file.name;
            fileSize.textContent = (file.size / 1024).toFixed(2) + ' KB';
            fileInfo.style.display = 'block';

            // 预览图片
            const reader = new FileReader();
            reader.onload = function (e) {
                previewImage.src = e.target.result;
                preview.style.display = 'block';
            };
            reader.readAsDataURL(file);
        } else {
            resetFileInput();
        }
    });

    // 表单提交事件
    form.addEventListener('submit', function (event) {
        if (!fileInput.files[0]) {
            showAlert('请先选择图片！');
            event.preventDefault();
            return;
        }

        showLoading(true);

        // 模拟表单提交成功后的操作
        setTimeout(() => {
            showLoading(false);
            resetFileInput();
            showAlert('图片上传成功！', 'success');
        }, 3000); // 模拟 3 秒的延迟
    });

    // 重置文件输入和预览
    function resetFileInput() {
        fileInput.value = '';
        preview.style.display = 'none';
        fileInfo.style.display = 'none';
    }

    // 显示或隐藏加载动画
    function showLoading(isLoading) {
        if (isLoading) {
            loading.style.display = 'block';
            submitBtn.disabled = true;
        } else {
            loading.style.display = 'none';
            submitBtn.disabled = false;
        }
    }

    // 显示自定义提示消息
    function showAlert(message, type = 'danger') {
        const alertDiv = document.createElement('div');
        alertDiv.className = `alert alert-${type} alert-dismissible fade show`;
        alertDiv.innerHTML = `
            ${message}
            <button type="button" class="btn-close" data-bs-dismiss="alert" aria-label="Close"></button>
        `;
        document.body.appendChild(alertDiv);
        setTimeout(() => {
            alertDiv.classList.remove('show');
            alertDiv.classList.add('fade');
            setTimeout(() => alertDiv.remove(), 150);
        }, 3000);
    }
});