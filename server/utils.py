"""通用工具函数：图片编解码、文件校验"""

import io
import base64
import numpy as np
import cv2
from PIL import Image
from config import ALLOWED_EXTENSIONS, EXT_TO_MAGIC, MAX_IMAGE_PIXELS


def image_to_base64(image, format='PNG'):
    """将PIL图片或numpy数组转换为base64字符串"""
    if isinstance(image, np.ndarray):
        if len(image.shape) == 3 and image.shape[2] == 4:
            # BGRA（OpenCV）→ RGBA（Pillow），保留 alpha 通道
            b, g, r, a = cv2.split(image)
            image = cv2.merge([r, g, b, a])
            image = Image.fromarray(image)
        elif len(image.shape) == 3 and image.shape[2] == 3:
            image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
            image = Image.fromarray(image)
        else:
            image = Image.fromarray(image)

    buffered = io.BytesIO()
    image.save(buffered, format=format)
    return base64.b64encode(buffered.getvalue()).decode('utf-8')


def base64_to_image(base64_string):
    """将base64字符串转换为numpy数组(OpenCV格式)

    输入不合法（非字符串、非法 base64、解码后不是图片）时抛 ValueError，
    调用方据此返回 400，而不是把客户端错误报成 500。
    """
    if not isinstance(base64_string, str) or not base64_string:
        raise ValueError('图片数据必须是 base64 字符串')
    if ',' in base64_string:
        base64_string = base64_string.split(',', 1)[1]
    try:
        image_data = base64.b64decode(
            ''.join(base64_string.split()), validate=True)
    except ValueError:
        raise ValueError('图片数据不是有效的 base64 编码') from None

    try:
        pil_image = Image.open(io.BytesIO(image_data))
    except Exception:
        raise ValueError('图片数据无法解析为图片') from None
    check_pixel_limit(pil_image.size)
    try:
        pil_image.load()
    except Exception:
        raise ValueError('图片数据无法解析为图片') from None
    # 统一转 RGB：灰度+透明(LA)、调色板(P) 等模式直接转数组通道数不符，
    # 会让 cvtColor 抛错（接口返回 500）
    if pil_image.mode != 'RGB':
        pil_image = pil_image.convert('RGB')

    np_image = np.array(pil_image)
    return cv2.cvtColor(np_image, cv2.COLOR_RGB2BGR)


def check_pixel_limit(size, limit=None):
    """尺寸超限抛 ValueError；在解码像素数据前调用，防解压炸弹。"""
    cap = MAX_IMAGE_PIXELS if limit is None else limit
    width, height = size
    if width * height > cap:
        raise ValueError(
            f'图片尺寸过大（{width}x{height}），上限 {cap // 1_000_000} 百万像素')


def check_image_bytes_pixels(file_bytes, limit=None):
    """只读图片头校验像素上限，不解码像素数据。"""
    try:
        with Image.open(io.BytesIO(file_bytes)) as img:
            size = img.size
    except Exception:
        raise ValueError('无法解析图片') from None
    check_pixel_limit(size, limit)


def get_image_format(file_bytes):
    """通过 Magic Bytes 检测图片真实格式，返回 'png'|'jpeg'|'webp'|None"""
    if file_bytes[:8] == b'\x89PNG\r\n\x1a\n':
        return 'png'
    if file_bytes[:3] == b'\xff\xd8\xff':
        return 'jpeg'
    if file_bytes[:4] == b'RIFF' and file_bytes[8:12] == b'WEBP':
        return 'webp'
    return None


def allowed_file(filename, file_bytes=None):
    """检查文件扩展名和 Magic Bytes 是否匹配"""
    if '.' not in filename:
        return False
    ext = filename.rsplit('.', 1)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        return False
    if file_bytes is not None:
        real_fmt = get_image_format(file_bytes)
        expected_fmt = EXT_TO_MAGIC.get(ext)
        return real_fmt == expected_fmt
    return True
