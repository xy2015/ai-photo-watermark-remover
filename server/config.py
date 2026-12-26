"""配置常量 — 支持环境变量覆盖"""

import os

# 服务配置
HOST = os.getenv('HOST', '0.0.0.0')
PORT = int(os.getenv('PORT', '5000'))
# 调试模式默认关闭：Flask debugger 可执行任意代码，服务默认监听 0.0.0.0，
# 未显式设置 DEBUG=true 时绝不能开启（本地开发需显式打开）。
DEBUG = os.getenv('DEBUG', 'false').strip().lower() == 'true'
SECRET_KEY = os.getenv('SECRET_KEY', 'dev-secret-change-me')

# 文件路径
UPLOAD_FOLDER = os.getenv('UPLOAD_FOLDER', 'uploads')
PROCESSED_FOLDER = os.getenv('PROCESSED_FOLDER', 'processed')

# 请求体大小上限（MB），防止超大上传/JSON 占满内存；超限返回 413
MAX_CONTENT_LENGTH = int(float(os.getenv('MAX_UPLOAD_MB', '20')) * 1024 * 1024)

# 图片像素上限（百万像素）：压缩体积小但尺寸巨大的图片（解压炸弹）
# 解码后同样占满内存，须在真正解码前按图片头尺寸拒绝
MAX_IMAGE_PIXELS = int(float(os.getenv('MAX_IMAGE_MEGAPIXELS', '40')) * 1_000_000)

# 文件校验
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'webp'}

EXT_TO_MAGIC = {
    'png': 'png',
    'jpg': 'jpeg',
    'jpeg': 'jpeg',
    'webp': 'webp',
}

# Gunicorn 配置（仅生产使用）
GUNICORN_WORKERS = int(os.getenv('GUNICORN_WORKERS', '4'))
GUNICORN_TIMEOUT = int(os.getenv('GUNICORN_TIMEOUT', '120'))
