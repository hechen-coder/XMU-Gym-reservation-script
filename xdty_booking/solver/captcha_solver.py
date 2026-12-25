import os
import re
import sys
import logging
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

_DEFAULT_LOCAL_MODEL_DIR = Path(__file__).resolve().parents[2] / "models" / "ddddocr"
_OCR_INTRA_THREADS = 2
_OCR_CACHE: Dict[str, Any] = {}
_OCR_CACHE_LOCK = threading.Lock()


# clickWord 需要检测模型 + 识别模型；本地副本必须成对齐全，否则回退包内模型。
_CLICKWORD_MODEL_FILES = ("common_det.onnx", "common_old.onnx")


def _resolve_model_dir(model_dir: Optional[str] = None) -> Optional[Path]:
    """优先返回同时包含检测/识别模型的项目本地目录；打包态或缺失时走包内模型。"""
    if model_dir:
        candidate = Path(model_dir)
    else:
        if getattr(sys, "frozen", False):
            return None
        candidate = _DEFAULT_LOCAL_MODEL_DIR
    if all((candidate / name).is_file() for name in _CLICKWORD_MODEL_FILES):
        return candidate
    return None


def _get_cached_ocr(model_dir: Optional[Path] = None):
    """按模型目录复用进程级 ddddocr 识别实例，避免重复加载 ONNX 模型。"""
    return _get_cached_model(model_dir, det=False)


def _get_cached_detector(model_dir: Optional[Path] = None):
    """按模型目录复用进程级 ddddocr 检测实例（clickWord 文字框检测）。"""
    return _get_cached_model(model_dir, det=True)


def _get_cached_model(model_dir: Optional[Path] = None, det: bool = False):
    cache_key = ("det:" if det else "ocr:") + (
        str(model_dir.resolve()) if model_dir is not None else "__package__")
    with _OCR_CACHE_LOCK:
        cached = _OCR_CACHE.get(cache_key)
        if cached is not None:
            return cached

        # ddddocr 顶层会导入 cv2；发布包没有 OpenCV，注入最小兼容实现
        # （detection 需要 imdecode / resize），避免打包 136 MB 的 OpenCV。
        import types
        cv2_module = sys.modules.get("cv2")
        if cv2_module is None:
            try:
                import cv2 as cv2_module
            except ImportError:
                cv2_module = types.ModuleType("cv2")
                sys.modules["cv2"] = cv2_module
        if cv2_module is not None and not (
                hasattr(cv2_module, "imdecode") and hasattr(cv2_module, "resize")):
            from xdty_booking.solver.cv2_shim import install as install_cv2_shim
            install_cv2_shim(cv2_module)

        import ddddocr
        try:
            import onnxruntime as ort
        except ImportError:
            ort = None

        orig_file = ddddocr.__file__
        try:
            if model_dir is not None:
                ddddocr.__file__ = str(model_dir / "__init__.py")
            if ort is not None:
                orig_session = ort.InferenceSession

                def _ocr_session(path, sess_options=None, providers=None, **kwargs):
                    opts = sess_options or ort.SessionOptions()
                    opts.intra_op_num_threads = _OCR_INTRA_THREADS
                    opts.inter_op_num_threads = 1
                    return orig_session(path, sess_options=opts, providers=providers, **kwargs)

                ort.InferenceSession = _ocr_session
                try:
                    ocr = ddddocr.DdddOcr(det=det, show_ad=False)
                finally:
                    ort.InferenceSession = orig_session
            else:
                ocr = ddddocr.DdddOcr(det=det, show_ad=False)
        finally:
            ddddocr.__file__ = orig_file

        _OCR_CACHE[cache_key] = ocr
        return ocr


class CaptchaSolver:
    """
    本地离线验证码识别器，包含两条互不影响的链路：

    - ``solve``：识别统一身份认证 (CAS) 的 4 位字符图形验证码；
    - ``solve_clickword``：识别体育预约的 clickWord 文字点选验证码并生成
      加密后的 ``pointJson``。

    优先加载项目本地 models/ddddocr 模型并进程内复用（完全离线）；
    若未安装或指定 mock，则安全降级，保证不会阻塞程序运行。
    支持自动保存识别过程中的验证码图片以便回溯排查。
    """
    def __init__(
        self,
        use_mock: bool = False,
        mock_result: str = "daxs",
        save_dir: Optional[str] = "captchas",
        model_dir: Optional[str] = None,
    ):
        self.use_mock = use_mock
        self.mock_result = mock_result
        self.save_dir = save_dir
        self.model_dir = _resolve_model_dir(model_dir)
        self._ocr = None

        if self.save_dir:
            os.makedirs(self.save_dir, exist_ok=True)
        
        if not use_mock:
            try:
                self._ocr = _get_cached_ocr(self.model_dir)
                source = str(self.model_dir) if self.model_dir else "ddddocr 包内模型"
                logger.info(f"ddddocr 验证码模型初始化成功 (来源: {source})")
            except ImportError as e:
                logger.warning(f"未检测到或无法加载 ddddocr 库 ({e})，可通过 `pip install ddddocr` 安装以获得自动识别能力")
            except Exception as e:
                logger.warning(f"ddddocr 初始化失败 ({e})，将回退至备用或模拟模式")

    def _save_image(self, image_bytes: bytes, label: str) -> Optional[str]:
        """将验证码二进制数据保存至本地目录"""
        if not self.save_dir or not image_bytes:
            return None
        try:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:21]
            ext = ".png" if image_bytes.startswith(b"\x89PNG") else (".jpg" if image_bytes.startswith(b"\xff\xd8") else ".bin")
            safe_label = re.sub(r"[^0-9A-Za-z_\-\u4e00-\u9fff]+", "_", str(label)).strip("_")
            safe_label = (safe_label or "captcha")[:60]
            filename = f"{timestamp}_{safe_label}{ext}"
            filepath = os.path.join(self.save_dir, filename)
            with open(filepath, "wb") as f:
                f.write(image_bytes)
            logger.info(f"验证码过程图片已保存至: {filepath}")
            return filepath
        except Exception as e:
            logger.warning(f"验证码图片保存失败: {e}")
            return None

    def solve_clickword(self, image_bytes: bytes, word_list, secret_key: str) -> str:
        """识别文字点选验证码，返回 AES-ECB/PKCS7 加密并 Base64 后的 pointJson。

        识别或加密失败会抛出 ``ClickWordError``，由调用方重新获取验证码，
        不会返回残缺坐标去提交订单。
        """
        from xdty_booking.solver.clickword import ClickWordError, solve_clickword_image

        if self.use_mock:
            raise ClickWordError("mock 模式不支持 clickWord 点选验证码", retryable=False)
        if not isinstance(secret_key, str) or len(secret_key.encode("utf-8")) not in (16, 24, 32):
            raise ClickWordError(
                "secretKey 缺失或长度不符合 AES 要求（需 16/24/32 字节）", retryable=False)
        if not image_bytes:
            raise ClickWordError("验证码图片为空")

        try:
            detector = _get_cached_detector(self.model_dir)
        except Exception as exc:
            raise ClickWordError(
                f"ddddocr 检测模型初始化失败: {type(exc).__name__}", retryable=False) from exc
        ocr = self._ocr
        if ocr is None:
            try:
                ocr = _get_cached_ocr(self.model_dir)
            except Exception as exc:
                raise ClickWordError(
                    f"ddddocr 识别模型初始化失败: {type(exc).__name__}", retryable=False) from exc

        result = solve_clickword_image(image_bytes, word_list, detector, ocr, secret_key)
        self._save_image(image_bytes, "clickword_" + "_".join(result["wordList"]))
        logger.info(
            "clickWord 点选识别完成: %s -> %s",
            " -> ".join(result["wordList"]),
            result["points"],
        )
        return result["pointJson"]

    def warmup_clickword(self) -> bool:
        """提前加载 clickWord 检测与识别模型，避开抢票窗口冷启动。"""
        if self.use_mock:
            return False
        try:
            detector = _get_cached_detector(self.model_dir)
            if self._ocr is None:
                self._ocr = _get_cached_ocr(self.model_dir)
            if detector is None or self._ocr is None:
                return False
            logger.info("clickWord 检测/识别模型预热完成")
            return True
        except Exception as exc:
            logger.warning("clickWord 模型预热失败: %s", type(exc).__name__)
            return False

    def solve(self, image_bytes: bytes) -> str:
        """
        输入图片二进制数据，输出 4 位小写字母数字验证码并持久化过程图片
        """
        if self.use_mock:
            self._save_image(image_bytes, f"mock_{self.mock_result}")
            logger.info(f"使用 Mock 验证码: '{self.mock_result}'")
            return self.mock_result

        if self._ocr is None:
            self._save_image(image_bytes, f"nomodel_{self.mock_result}")
            logger.warning(f"识别模型未加载，返回默认占位值: '{self.mock_result}'")
            return self.mock_result

        if not image_bytes or image_bytes.startswith(b"<!DOCTYPE") or image_bytes.startswith(b"<html") or image_bytes.startswith(b"{"):
            self._save_image(image_bytes, "invalid")
            logger.error(f"传入验证码识别的数据不是图片格式 (长度 {len(image_bytes) if image_bytes else 0} 字节): {image_bytes[:80] if image_bytes else b''}")
            return self.mock_result

        try:
            res = self._ocr.classification(image_bytes)
            # 过滤特殊字符并统一为小写
            clean_res = "".join([c for c in res if c.isalnum()]).lower()
            self._save_image(image_bytes, clean_res)
            logger.info(f"验证码自动识别完成: '{clean_res}'")
            return clean_res
        except Exception as e:
            self._save_image(image_bytes, "error")
            logger.error(f"验证码识别发生异常: {e}")
            return self.mock_result
