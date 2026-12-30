"""
API 测试脚本
启动服务后运行: python test_server.py
"""
import unittest
import json
import base64
import io
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

app = None


def setUpModule():
    global app
    from app import create_app
    flask_app = create_app()
    app = flask_app.test_client()


class TestHealth(unittest.TestCase):
    def test_health_check(self):
        resp = app.get('/api/health')
        self.assertEqual(resp.status_code, 200)
        data = json.loads(resp.data)
        self.assertEqual(data['status'], 'ok')


class TestUpload(unittest.TestCase):
    def _make_test_image(self, fmt='PNG'):
        from PIL import Image
        img = Image.new('RGB', (100, 80), color='blue')
        buf = io.BytesIO()
        img.save(buf, format=fmt)
        buf.seek(0)
        return buf

    def test_upload_png(self):
        buf = self._make_test_image('PNG')
        resp = app.post('/api/upload', data={'file': (buf, 'test.png')})
        self.assertEqual(resp.status_code, 200)
        data = json.loads(resp.data)
        self.assertTrue(data['success'])
        self.assertEqual(data['width'], 100)
        self.assertEqual(data['height'], 80)

    def test_upload_jpg(self):
        buf = self._make_test_image('JPEG')
        resp = app.post('/api/upload', data={'file': (buf, 'test.jpg')})
        self.assertEqual(resp.status_code, 200)
        data = json.loads(resp.data)
        self.assertTrue(data['success'])

    def test_upload_reject_bad_extension(self):
        buf = self._make_test_image('PNG')
        resp = app.post('/api/upload', data={'file': (buf, 'test.exe')})
        self.assertEqual(resp.status_code, 400)

    def test_upload_reject_magic_bytes_mismatch(self):
        buf = self._make_test_image('JPEG')
        resp = app.post('/api/upload', data={'file': (buf, 'test.png')})
        self.assertEqual(resp.status_code, 400)

    def test_upload_no_file(self):
        resp = app.post('/api/upload')
        self.assertEqual(resp.status_code, 400)

    def test_upload_empty_filename(self):
        buf = self._make_test_image('PNG')
        resp = app.post('/api/upload', data={'file': (buf, '')})
        self.assertEqual(resp.status_code, 400)


class TestProcessManual(unittest.TestCase):
    def _make_base64_image(self):
        from PIL import Image
        img = Image.new('RGB', (200, 150), color='white')
        buf = io.BytesIO()
        img.save(buf, format='PNG')
        return f'data:image/png;base64,{base64.b64encode(buf.getvalue()).decode()}'

    def _make_mask(self):
        from PIL import Image
        img = Image.new('L', (200, 150), color=0)
        draw = Image.new('L', (40, 20), color=255)
        img.paste(draw, (80, 60))
        buf = io.BytesIO()
        img.save(buf, format='PNG')
        return f'data:image/png;base64,{base64.b64encode(buf.getvalue()).decode()}'

    def test_process_manual_success(self):
        resp = app.post('/api/process/manual',
            data=json.dumps({'image': self._make_base64_image(), 'mask': self._make_mask()}),
            content_type='application/json')
        self.assertEqual(resp.status_code, 200)
        data = json.loads(resp.data)
        self.assertTrue(data['success'])

    def test_process_manual_missing_data(self):
        resp = app.post('/api/process/manual',
            data=json.dumps({'image': self._make_base64_image()}),
            content_type='application/json')
        self.assertEqual(resp.status_code, 400)


class TestDetect(unittest.TestCase):
    def _make_base64_image_with_watermark_text(self):
        from PIL import Image, ImageDraw
        img = Image.new('RGB', (300, 200), color=(240, 240, 240))
        draw = ImageDraw.Draw(img)
        for i in range(5):
            y = 10 + i * 15
            draw.rectangle([200, y, 290, y + 12], fill=(200, 200, 200))
        buf = io.BytesIO()
        img.save(buf, format='PNG')
        return f'data:image/png;base64,{base64.b64encode(buf.getvalue()).decode()}'

    def test_detect_watermark(self):
        resp = app.post('/api/detect',
            data=json.dumps({'image': self._make_base64_image_with_watermark_text()}),
            content_type='application/json')
        self.assertEqual(resp.status_code, 200)
        data = json.loads(resp.data)
        self.assertTrue(data['success'])
        self.assertIsInstance(data['watermarks'], list)

    def test_detect_grayscale_alpha_image(self):
        # LA（灰度+透明）PNG 曾因通道数不符让 /api/detect 返回 500
        from PIL import Image
        img = Image.new('LA', (200, 150), color=(240, 255))
        buf = io.BytesIO()
        img.save(buf, format='PNG')
        b64 = f'data:image/png;base64,{base64.b64encode(buf.getvalue()).decode()}'
        resp = app.post('/api/detect',
            data=json.dumps({'image': b64}),
            content_type='application/json')
        self.assertEqual(resp.status_code, 200)
        data = json.loads(resp.data)
        self.assertTrue(data['success'])
        self.assertIsInstance(data['watermarks'], list)

    def test_detect_no_image(self):
        resp = app.post('/api/detect',
            data=json.dumps({}),
            content_type='application/json')
        self.assertEqual(resp.status_code, 400)


class TestInvalidInput(unittest.TestCase):
    """客户端输入不合法应返回 400，而不是 500。"""

    def _valid_image(self):
        from PIL import Image
        img = Image.new('RGB', (100, 80), color='white')
        buf = io.BytesIO()
        img.save(buf, format='PNG')
        return f'data:image/png;base64,{base64.b64encode(buf.getvalue()).decode()}'

    def _post(self, url, payload):
        return app.post(url, data=json.dumps(payload),
                        content_type='application/json')

    def test_detect_invalid_base64(self):
        resp = self._post('/api/detect', {'image': '!!!not-base64!!!'})
        self.assertEqual(resp.status_code, 400)

    def test_detect_base64_of_non_image(self):
        payload = {'image': base64.b64encode(b'not an image').decode()}
        resp = self._post('/api/detect', payload)
        self.assertEqual(resp.status_code, 400)

    def test_detect_non_string_image(self):
        resp = self._post('/api/detect', {'image': 123})
        self.assertEqual(resp.status_code, 400)

    def test_detect_non_object_json(self):
        resp = self._post('/api/detect', 'image')
        self.assertEqual(resp.status_code, 400)

    def test_manual_invalid_mask(self):
        resp = self._post('/api/process/manual',
                          {'image': self._valid_image(), 'mask': '!!!'})
        self.assertEqual(resp.status_code, 400)

    def test_background_invalid_edge_feather(self):
        resp = self._post('/api/process/background',
                          {'image': self._valid_image(), 'edge_feather': 'abc'})
        self.assertEqual(resp.status_code, 400)


class TestMalformedJson(unittest.TestCase):
    """畸形 JSON/空体/非 JSON Content-Type 应回 JSON 400，而非 Flask 的 HTML 400/415。"""

    URLS = ('/api/detect', '/api/process/manual', '/api/process/background')

    def _assert_json_400(self, resp):
        self.assertEqual(resp.status_code, 400)
        self.assertIn('application/json', resp.content_type)
        self.assertIn('error', json.loads(resp.data))

    def test_malformed_json_returns_json_400(self):
        for url in self.URLS:
            with self.subTest(url=url):
                resp = app.post(url, data='{not json',
                                content_type='application/json')
                self._assert_json_400(resp)

    def test_empty_body_returns_json_400(self):
        for url in self.URLS:
            with self.subTest(url=url):
                resp = app.post(url, data='', content_type='application/json')
                self._assert_json_400(resp)

    def test_non_json_content_type_returns_json_400(self):
        for url in self.URLS:
            with self.subTest(url=url):
                resp = app.post(url, data='{"image": "x"}',
                                content_type='text/plain')
                self._assert_json_400(resp)


class TestAllowedFile(unittest.TestCase):
    def setUp(self):
        from utils import allowed_file
        self.allowed_file = allowed_file

    def test_good_png(self):
        self.assertTrue(self.allowed_file('photo.png', b'\x89PNG\r\n\x1a\n' + b'\x00' * 20))

    def test_good_jpg(self):
        self.assertTrue(self.allowed_file('photo.jpg', b'\xff\xd8\xff\xe0' + b'\x00' * 20))

    def test_good_webp(self):
        webp_header = b'RIFF\x00\x00\x00\x00WEBP' + b'\x00' * 20
        self.assertTrue(self.allowed_file('photo.webp', webp_header))

    def test_bad_extension(self):
        self.assertFalse(self.allowed_file('photo.exe', b'\x89PNG\r\n\x1a\n' + b'\x00' * 20))

    def test_extension_magic_mismatch(self):
        self.assertFalse(self.allowed_file('photo.jpg', b'\x89PNG\r\n\x1a\n' + b'\x00' * 20))


class TestDetectWatermarkRegions(unittest.TestCase):
    def setUp(self):
        from services import detect_watermark_regions
        self.detect = detect_watermark_regions

    def test_plain_image_no_regions(self):
        import numpy as np
        img = np.ones((200, 300, 3), dtype=np.uint8) * 200
        regions = self.detect(img)
        self.assertEqual(regions, [])

    def test_image_with_rectangles_detects_something(self):
        import numpy as np
        import cv2
        img = np.ones((300, 400, 3), dtype=np.uint8) * 230
        cv2.rectangle(img, (50, 50), (120, 100), (80, 80, 80), -1)
        res = self.detect(img)
        self.assertIsInstance(res, list)
        self.assertGreaterEqual(len(res), 1)

    def test_low_contrast_translucent_band_detected(self):
        import numpy as np
        img = np.ones((200, 300, 3), dtype=np.uint8) * 245
        for i in range(5):
            y = 10 + i * 15
            img[y:y + 12, 200:290] = (233, 233, 233)
        regions = self.detect(img)
        self.assertGreaterEqual(len(regions), 1)
        for region in regions:
            self.assertGreaterEqual(region['confidence'], 0.0)
            self.assertLessEqual(region['confidence'], 100.0)



class TestRequestSizeLimit(unittest.TestCase):
    """超大请求体应返回 413 JSON，而不是读入内存后 500。"""

    def _limited_client(self):
        from app import create_app
        return create_app(max_content_length=1024).test_client()

    def test_oversized_json_returns_413(self):
        client = self._limited_client()
        resp = client.post('/api/detect',
                           data=json.dumps({'image': 'A' * 4096}),
                           content_type='application/json')
        self.assertEqual(resp.status_code, 413)
        self.assertIn('error', json.loads(resp.data))

    def test_oversized_upload_returns_413(self):
        client = self._limited_client()
        buf = io.BytesIO(b'\x89PNG\r\n\x1a\n' + b'\x00' * 4096)
        resp = client.post('/api/upload', data={'file': (buf, 'big.png')})
        self.assertEqual(resp.status_code, 413)

    def test_normal_request_still_ok(self):
        client = self._limited_client()
        resp = client.get('/api/health')
        self.assertEqual(resp.status_code, 200)


class TestPixelLimit(unittest.TestCase):
    """超大尺寸图片应在解码前被拒（400），防解压炸弹。"""

    def _png_b64(self, size):
        from PIL import Image
        buf = io.BytesIO()
        Image.new('RGB', size, color='white').save(buf, format='PNG')
        return base64.b64encode(buf.getvalue()).decode(), buf.getvalue()

    def test_check_pixel_limit_unit(self):
        from utils import check_pixel_limit
        check_pixel_limit((100, 80), limit=10_000)
        with self.assertRaises(ValueError):
            check_pixel_limit((1000, 1000), limit=10_000)

    def test_detect_oversized_dimensions_rejected(self):
        # 7000x7000=49MP > 40MP 上限；纯色 PNG 压缩后很小
        b64, _ = self._png_b64((7000, 7000))
        resp = app.post('/api/detect', data=json.dumps({'image': b64}),
                        content_type='application/json')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('尺寸过大', json.loads(resp.data)['error'])

    def test_upload_oversized_dimensions_rejected(self):
        _, raw = self._png_b64((7000, 7000))
        resp = app.post('/api/upload', data={'file': (io.BytesIO(raw), 'big.png')})
        self.assertEqual(resp.status_code, 400)

    def test_manual_oversized_mask_rejected(self):
        from PIL import Image
        buf = io.BytesIO()
        Image.new('RGB', (100, 80), color='white').save(buf, format='PNG')
        image = base64.b64encode(buf.getvalue()).decode()
        mask, _ = self._png_b64((7000, 7000))
        resp = app.post('/api/process/manual',
                        data=json.dumps({'image': image, 'mask': mask}),
                        content_type='application/json')
        self.assertEqual(resp.status_code, 400)


class TestApiErrorFormat(unittest.TestCase):
    """未知 API 路径/错误方法应返回 JSON，而不是 Flask 默认 HTML 页。"""

    def test_unknown_api_route_returns_json_404(self):
        resp = app.get('/api/no-such-route')
        self.assertEqual(resp.status_code, 404)
        self.assertEqual(json.loads(resp.data)['error'], '接口不存在')

    def test_unknown_api_post_returns_json_404_not_405(self):
        resp = app.post('/api/no-such-route', json={})
        self.assertEqual(resp.status_code, 404)
        self.assertIn('error', json.loads(resp.data))

    def test_wrong_method_returns_json_405_with_allow(self):
        resp = app.get('/api/detect')
        self.assertEqual(resp.status_code, 405)
        self.assertIn('error', json.loads(resp.data))
        self.assertIn('POST', resp.headers.get('Allow', ''))

    def test_non_api_404_stays_html(self):
        resp = app.get('/no-such-page.html')
        self.assertEqual(resp.status_code, 404)
        self.assertIn('text/html', resp.content_type)


class TestSecurityHeaders(unittest.TestCase):
    """所有响应（含 API 错误与静态页）都应带安全响应头。"""

    def _assert_headers(self, resp):
        self.assertEqual(resp.headers.get('X-Content-Type-Options'), 'nosniff')
        self.assertEqual(resp.headers.get('X-Frame-Options'), 'SAMEORIGIN')
        self.assertEqual(resp.headers.get('Referrer-Policy'),
                         'strict-origin-when-cross-origin')

    def test_api_response_has_security_headers(self):
        self._assert_headers(app.get('/api/health'))

    def test_api_error_response_has_security_headers(self):
        self._assert_headers(app.get('/api/no-such-route'))

    def test_static_404_has_security_headers(self):
        self._assert_headers(app.get('/no-such-page.html'))


class TestApiNoStore(unittest.TestCase):
    """API 响应含用户图片，禁止缓存；静态资源不受影响。"""

    def test_api_response_no_store(self):
        resp = app.get('/api/health')
        self.assertEqual(resp.headers.get('Cache-Control'), 'no-store')

    def test_api_error_response_no_store(self):
        resp = app.get('/api/no-such-route')
        self.assertEqual(resp.headers.get('Cache-Control'), 'no-store')

    def test_static_response_not_forced_no_store(self):
        resp = app.get('/no-such-page.html')
        self.assertNotEqual(resp.headers.get('Cache-Control'), 'no-store')



class TestDebugDefault(unittest.TestCase):
    """DEBUG 默认必须关闭：debugger 对外暴露可执行任意代码。"""

    def _read_debug(self, env_extra):
        import subprocess
        env = {k: v for k, v in os.environ.items() if k != 'DEBUG'}
        env.update(env_extra)
        out = subprocess.run(
            [sys.executable, '-c', 'import config; print(config.DEBUG)'],
            cwd=os.path.dirname(os.path.abspath(__file__)),
            env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        return out.stdout.strip()

    def test_debug_off_by_default(self):
        self.assertEqual(self._read_debug({}), 'False')

    def test_debug_on_only_when_explicit_true(self):
        self.assertEqual(self._read_debug({'DEBUG': 'true'}), 'True')
        self.assertEqual(self._read_debug({'DEBUG': '1'}), 'False')


class TestEnvConfigFallback(unittest.TestCase):
    """数值环境变量写错时回退默认值，不应在 import 阶段崩掉启动。"""

    def _read_config(self, env_extra):
        import subprocess
        keys = ('PORT', 'MAX_UPLOAD_MB', 'MAX_IMAGE_MEGAPIXELS',
                'GUNICORN_WORKERS', 'GUNICORN_TIMEOUT')
        env = {k: v for k, v in os.environ.items() if k not in keys}
        env.update(env_extra)
        code = ('import config; print(config.PORT, config.MAX_CONTENT_LENGTH, '
                'config.MAX_IMAGE_PIXELS, config.GUNICORN_WORKERS, '
                'config.GUNICORN_TIMEOUT)')
        out = subprocess.run(
            [sys.executable, '-c', code],
            cwd=os.path.dirname(os.path.abspath(__file__)),
            env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        return out.stdout.strip()

    def test_invalid_env_values_fall_back_to_defaults(self):
        self.assertEqual(
            self._read_config({'PORT': 'abc', 'MAX_UPLOAD_MB': '-5',
                               'MAX_IMAGE_MEGAPIXELS': 'nan',
                               'GUNICORN_WORKERS': '0',
                               'GUNICORN_TIMEOUT': 'x'}),
            '5000 20971520 40000000 4 120')

    def test_out_of_range_port_and_valid_values(self):
        self.assertEqual(self._read_config({'PORT': '99999'}).split()[0], '5000')
        self.assertEqual(
            self._read_config({'PORT': '8080', 'MAX_UPLOAD_MB': '2.5',
                               'MAX_IMAGE_MEGAPIXELS': '10'}),
            '8080 2621440 10000000 4 120')


class TestServerErrorNoLeak(unittest.TestCase):
    """500 响应不得把内部异常细节（路径/库报错）回给客户端。"""

    def _b64_image(self):
        from PIL import Image
        buf = io.BytesIO()
        Image.new('RGB', (60, 40), color='white').save(buf, format='PNG')
        return base64.b64encode(buf.getvalue()).decode()

    def test_detect_500_does_not_leak_exception(self):
        import app as app_module
        orig = app_module.detect_watermark_regions
        app_module.detect_watermark_regions = (
            lambda image: (_ for _ in ()).throw(
                RuntimeError('secret-internal-detail')))
        try:
            resp = app.post('/api/detect', json={'image': self._b64_image()})
        finally:
            app_module.detect_watermark_regions = orig
        self.assertEqual(resp.status_code, 500)
        self.assertNotIn(b'secret-internal-detail', resp.data)

    def test_background_500_does_not_leak_exception(self):
        import app as app_module
        orig = app_module.remove_background
        app_module.remove_background = (
            lambda *a, **k: (_ for _ in ()).throw(
                RuntimeError('secret-internal-detail')))
        try:
            resp = app.post('/api/process/background',
                            json={'image': self._b64_image()})
        finally:
            app_module.remove_background = orig
        self.assertEqual(resp.status_code, 500)
        self.assertNotIn(b'secret-internal-detail', resp.data)


if __name__ == '__main__':
    unittest.main(verbosity=2)
