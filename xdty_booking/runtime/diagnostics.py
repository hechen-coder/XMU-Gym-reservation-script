"""冻结产物离线自检：真实加载原生库、OCR 模型和本地 HTTP，不调用预约接口。"""

import io
import json
import platform
import sys
import traceback
from pathlib import Path


def run_self_test(output):
    results = {"python": sys.version, "architecture": platform.machine(), "checks": {}}

    def check(name, operation):
        try:
            results["checks"][name] = {"ok": True, "detail": operation()}
        except Exception:
            results["checks"][name] = {"ok": False, "detail": traceback.format_exc()}

    def crypto():
        from cryptography.hazmat.backends.openssl.backend import backend
        return backend.openssl_version_text()

    def ocr():
        import ddddocr
        from PIL import Image, ImageDraw
        image = Image.new("RGB", (120, 40), "white")
        ImageDraw.Draw(image).text((10, 10), "abcd", fill="black")
        stream = io.BytesIO()
        image.save(stream, format="PNG")
        model = ddddocr.DdddOcr(show_ad=False)
        value = model.classification(stream.getvalue())
        if not isinstance(value, str) or not value.strip():
            raise RuntimeError("真实模型推理未返回识别结果")
        return {"prediction": value, "inference": "real ONNX model"}

    def clickword_detection():
        from PIL import Image, ImageDraw
        from xdty_booking.solver.captcha_solver import _get_cached_detector
        image = Image.new("RGB", (310, 155), "white")
        ImageDraw.Draw(image).text((30, 50), "CLICK WORD", fill="black")
        stream = io.BytesIO()
        image.save(stream, format="PNG")
        detector = _get_cached_detector()
        boxes = detector.detection(stream.getvalue())
        if not isinstance(boxes, list):
            raise RuntimeError("clickWord 检测模型未返回文字框列表")
        return {"boxes": len(boxes), "inference": "real detection ONNX + cv2 shim"}

    def local_http():
        from xdty_booking.web.server import create_web_service
        service = create_web_service(port=0)
        try:
            service.start(timeout=5)
            return "loopback health check passed"
        finally:
            service.close()

    def licensing():
        from xdty_booking.security.auth import get_public_key
        if get_public_key() is None:
            raise RuntimeError("授权验签模块加载失败")
        return "public-key module loaded; no activation or HWID collection"

    def wechat_bot():
        import qrcode
        from xdty_booking.notify.wechat import WeChatClient
        from xdty_booking.notify.wechat_binding import WeChatBinding
        from xdty_booking.config import WeChatConfig
        # 仅验证冻结模块与实际二维码生成，不联网、不读取凭据或启动长轮询。
        client = WeChatClient()
        binding = WeChatBinding(WeChatConfig())
        if binding._thread is not None or not client.base_url.startswith("https://"):
            raise RuntimeError("微信 Bot 模块初始化异常")
        stream = io.BytesIO()
        qrcode.make("https://example.invalid/xmu-offline-self-test").save(stream, format="PNG")
        if not stream.getvalue().startswith(b"\x89PNG\r\n\x1a\n"):
            raise RuntimeError("微信 Bot 二维码 PNG 生成失败")
        return "Bot client/binding imports and real QR generation passed; no network or credentials used"

    check("cryptography", crypto)
    check("ocr", ocr)
    check("clickword_detection", clickword_detection)
    check("local_http", local_http)
    check("security_module", licensing)
    check("wechat_bot", wechat_bot)
    results["ok"] = all(result["ok"] for result in results["checks"].values())
    Path(output).write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if results["ok"] else 1
