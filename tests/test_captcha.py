import io
from PIL import Image, ImageDraw
import pytest
from xdty_booking.solver.captcha_solver import CaptchaSolver

def generate_test_image(text="ABCD") -> bytes:
    img = Image.new("RGB", (100, 40), color=(255, 255, 255))
    d = ImageDraw.Draw(img)
    d.text((10, 10), text, fill=(0, 0, 0))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()

def test_captcha_solver_mock():
    solver = CaptchaSolver(use_mock=True, mock_result="daxs")
    result = solver.solve(b"fake_bytes")
    assert result == "daxs"

def test_captcha_solver_fallback_empty():
    solver = CaptchaSolver(use_mock=False)
    # When ddddocr is not installed, it falls back to mock or safe empty string
    img_bytes = generate_test_image("test")
    res = solver.solve(img_bytes)
    assert isinstance(res, str)

def test_captcha_solver_save_image(tmp_path):
    save_dir = str(tmp_path / "captchas")
    solver = CaptchaSolver(use_mock=True, mock_result="test", save_dir=save_dir)
    img_bytes = generate_test_image("test")
    res = solver.solve(img_bytes)
    assert res == "test"
    files = list((tmp_path / "captchas").glob("*.png"))
    assert len(files) == 1


def test_captcha_solver_prefers_local_model_and_caches_instance(tmp_path):
    ddddocr = pytest.importorskip("ddddocr")
    orig_file = ddddocr.__file__
    s1 = CaptchaSolver(use_mock=False, save_dir=str(tmp_path / "c1"))
    s2 = CaptchaSolver(use_mock=False, save_dir=str(tmp_path / "c2"))
    assert ddddocr.__file__ == orig_file
    assert s1._ocr is not None
    assert s1._ocr is s2._ocr
    if s1.model_dir is not None:
        assert (s1.model_dir / "common_old.onnx").is_file()

