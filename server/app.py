"""
AI 去水印工具 - 后端API服务
Flask 应用入口：路由注册 + 启动配置
"""

import os
import uuid
from datetime import datetime

import numpy as np
import cv2
from flask import Flask, request, jsonify
from flask_cors import CORS

from config import UPLOAD_FOLDER, PROCESSED_FOLDER, MAX_CONTENT_LENGTH
from config import HOST, PORT, DEBUG
from utils import (allowed_file, base64_to_image, image_to_base64,
                   check_image_bytes_pixels)
from services import (
    detect_watermark_regions,
    remove_watermark_manual,
    remove_background,
)


def create_app(static_folder=None, max_content_length=None):
    # 静态文件目录优先级: 参数 > 环境变量 > 自动检测
    if static_folder is None:
        static_folder = os.environ.get('STATIC_FOLDER')
    if static_folder is None:
        _static = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'web')
        if os.path.isdir(_static):
            static_folder = _static

    app = Flask(__name__, static_folder=static_folder, static_url_path='')
    app.config['MAX_CONTENT_LENGTH'] = (
        MAX_CONTENT_LENGTH if max_content_length is None else max_content_length)
    CORS(app)

    @app.after_request
    def _security_headers(resp):
        # 上传/处理结果与前端页面同源提供：禁止 MIME 嗅探、禁止被
        # 第三方页面 iframe 嵌套（点击劫持），外链不带来源 URL。
        resp.headers.setdefault('X-Content-Type-Options', 'nosniff')
        resp.headers.setdefault('X-Frame-Options', 'SAMEORIGIN')
        resp.headers.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
        if request.path.startswith('/api/'):
            # API 响应含用户图片（base64）与处理结果，禁止浏览器/代理缓存，
            # 避免共享设备或中间缓存留存他人图片。
            resp.headers['Cache-Control'] = 'no-store'
        return resp

    @app.errorhandler(413)
    def request_too_large(_error):
        limit_mb = app.config['MAX_CONTENT_LENGTH'] / 1024 / 1024
        return jsonify({'error': f'请求体过大，上限 {limit_mb:g} MB'}), 413

    @app.before_request
    def _api_error_format():
        # API 路径统一 JSON 错误。不能只靠 errorhandler：静态文件路由
        # （/<path:filename>）会把 GET /api/detect 这类错误方法吞成 404，
        # 未知 API 路径也落到静态路由。前端静态资源不受影响。
        if not request.path.startswith('/api/'):
            return None
        allowed = set()
        for rule in app.url_map.iter_rules():
            if rule.endpoint != 'static' and rule.rule == request.path:
                allowed.update(rule.methods or ())
        if not allowed:
            return jsonify({'error': '接口不存在'}), 404
        if request.method not in allowed:
            resp = jsonify({'error': '请求方法不允许'})
            resp.status_code = 405
            resp.headers['Allow'] = ', '.join(sorted(allowed))
            return resp
        return None

    def _json_body():
        # silent=True：畸形 JSON/空体/非 JSON Content-Type 时返回 None，
        # 由调用方统一回 JSON 400；否则 Flask 默认回 HTML 400/415，
        # 与本 API 其余错误响应格式不一致。超限仍由 413 处理器接管。
        return request.get_json(silent=True)

    os.makedirs(UPLOAD_FOLDER, exist_ok=True)
    os.makedirs(PROCESSED_FOLDER, exist_ok=True)

    # ── 前端页面路由（Docker 单容器部署用）──────────────

    @app.route('/')
    def index():
        from flask import send_from_directory
        if app.static_folder:
            return send_from_directory(app.static_folder, 'index.html')
        return jsonify({'error': '前端未配置'}), 404

    # ── API 路由 ──────────────────────────────────────

    @app.route('/api/health', methods=['GET'])
    def health_check():
        return jsonify({
            'status': 'ok',
            'message': 'AI去水印服务运行正常',
            'timestamp': datetime.now().isoformat(),
            'opencv_version': cv2.__version__
        })

    @app.route('/api/upload', methods=['POST'])
    def upload_image():
        if 'file' not in request.files:
            return jsonify({'error': '没有上传文件'}), 400

        file = request.files['file']
        if file.filename == '':
            return jsonify({'error': '没有选择文件'}), 400

        file_bytes = file.read()
        if not allowed_file(file.filename, file_bytes):
            return jsonify({'error': '不支持的文件格式或文件头校验失败'}), 400

        try:
            check_image_bytes_pixels(file_bytes)
        except ValueError as e:
            return jsonify({'error': str(e)}), 400

        try:
            nparr = np.frombuffer(file_bytes, np.uint8)
            image = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

            if image is None:
                return jsonify({'error': '无法解析图片'}), 400

            file_id = str(uuid.uuid4())
            filename = f"{file_id}.png"
            filepath = os.path.join(UPLOAD_FOLDER, filename)
            cv2.imwrite(filepath, image)

            return jsonify({
                'success': True,
                'file_id': file_id,
                'filename': filename,
                'width': int(image.shape[1]),
                'height': int(image.shape[0]),
                'message': '图片上传成功'
            })
        except Exception:
            # 内部异常细节（路径/库报错）只记日志，不回给客户端
            app.logger.exception('upload failed')
            return jsonify({'error': '图片处理失败'}), 500

    @app.route('/api/process/manual', methods=['POST'])
    def process_manual():
        data = _json_body()
        if data is None:
            return jsonify({'error': '请求体必须是 JSON 对象'}), 400
        if not isinstance(data, dict) or 'image' not in data or 'mask' not in data:
            return jsonify({'error': '缺少图片或mask数据'}), 400

        try:
            image = base64_to_image(data['image'])
            result = remove_watermark_manual(image, data['mask'])
            result_base64 = image_to_base64(result)

            return jsonify({
                'success': True,
                'image': f'data:image/png;base64,{result_base64}',
                'message': '水印去除成功'
            })
        except ValueError as e:
            return jsonify({'error': str(e)}), 400
        except Exception:
            app.logger.exception('process failed')
            return jsonify({'error': '处理失败'}), 500

    @app.route('/api/detect', methods=['POST'])
    def detect_watermark():
        data = _json_body()
        if data is None:
            return jsonify({'error': '请求体必须是 JSON 对象'}), 400
        if not isinstance(data, dict) or 'image' not in data:
            return jsonify({'error': '缺少图片数据'}), 400

        try:
            image = base64_to_image(data['image'])
            watermarks = detect_watermark_regions(image)

            for i, wm in enumerate(watermarks, 1):
                wm['id'] = i

            return jsonify({
                'success': True,
                'watermarks': watermarks,
                'count': len(watermarks),
                'message': f'检测到 {len(watermarks)} 处水印区域'
            })
        except ValueError as e:
            return jsonify({'error': str(e)}), 400
        except Exception:
            app.logger.exception('detect failed')
            return jsonify({'error': '检测失败'}), 500

    @app.route('/api/process/background', methods=['POST'])
    def process_background():
        data = _json_body()
        if data is None:
            return jsonify({'error': '请求体必须是 JSON 对象'}), 400
        if not isinstance(data, dict) or 'image' not in data:
            return jsonify({'error': '缺少图片数据'}), 400

        try:
            image = base64_to_image(data['image'])
            mode = data.get('mode', 'keep')
            if mode not in ('keep', 'remove'):
                mode = 'keep'
            try:
                edge_feather = int(data.get('edge_feather', 2))
            except (TypeError, ValueError):
                return jsonify({'error': 'edge_feather 必须是整数'}), 400
            edge_feather = max(0, min(edge_feather, 8))

            result = remove_background(image, mode=mode, edge_feather=edge_feather)
            result_base64 = image_to_base64(result)

            return jsonify({
                'success': True,
                'image': f'data:image/png;base64,{result_base64}',
                'mode': mode,
                'message': '背景去除成功' if mode == 'keep' else '主体已删除'
            })
        except ValueError as e:
            return jsonify({'error': str(e)}), 400
        except Exception:
            app.logger.exception('process failed')
            return jsonify({'error': '处理失败'}), 500

    return app


if __name__ == '__main__':
    _app = create_app()
    print("=" * 50)
    print("AI 去水印后端服务")
    print("=" * 50)
    print(f"服务地址: http://{HOST}:{PORT}")
    print(f"OpenCV版本: {cv2.__version__}")
    print("API文档:")
    print("  - GET  /api/health        健康检查")
    print("  - POST /api/upload        上传图片")
    print("  - POST /api/process/manual 手动去水印")
    print("  - POST /api/detect        检测水印")
    print("=" * 50)

    _app.run(host=HOST, port=PORT, debug=DEBUG)
