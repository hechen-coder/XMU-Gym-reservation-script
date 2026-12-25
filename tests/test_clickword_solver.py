"""项目内 clickWord 识别/加密模块的离线回归测试。"""

import json
import subprocess
import sys
from io import BytesIO
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from xdty_booking.solver import cv2_shim
from xdty_booking.solver.captcha_solver import CaptchaSolver, _get_cached_detector, _get_cached_ocr
from xdty_booking.solver.clickword import (
    ClickWordError,
    _glyph_probs,
    encrypt_point_json,
    match,
    solve_clickword_image,
)

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "captchas" / "clickword" / "live" / "20261225_110742_095938.png"
SECRET_KEY = "brn4qryc2q722iit"


def _png_bytes(size=(100, 50), color="white"):
    buffer = BytesIO()
    Image.new("RGB", size, color).save(buffer, format="PNG")
    return buffer.getvalue()


class _Detector:
    def __init__(self, boxes):
        self.boxes = boxes

    def detection(self, image_bytes):
        return self.boxes


class _Ocr:
    def __init__(self, text="封", charset=None, probability=None):
        self.text = text
        self.charset = charset if charset is not None else text
        self.probability = probability

    def classification(self, image_obj, probability=False):
        if probability:
            return {
                "charsets": self.charset,
                "probability": self.probability if self.probability is not None else [[0.99]],
            }
        return self.text


def test_encrypt_point_json_matches_captured_point_json():
    captured = ("9LcRkHAyyntjAnfrLstxkKypE3wEErxBbGxwuIURx9gHtUnI8aX46aUnL7hjN"
                "+2PA0qMS3Q1Z0PzVgDJZ5hnSA==")
    points = [{"x": 115, "y": 82}, {"x": 166, "y": 82}, {"x": 235, "y": 41}]
    assert encrypt_point_json(points, SECRET_KEY) == captured


def test_encrypt_point_json_rejects_invalid_key():
    with pytest.raises(ClickWordError):
        encrypt_point_json([{"x": 1, "y": 2}], "short")


def test_solve_clickword_image_live_sample():
    pytest.importorskip("ddddocr")
    if not SAMPLE.is_file():
        pytest.skip("缺少线上样例图")
    words = json.loads(SAMPLE.with_suffix(".json").read_text(encoding="utf-8"))["wordList"]

    detector = _get_cached_detector()
    ocr = _get_cached_ocr()
    result = solve_clickword_image(
        SAMPLE.read_bytes(), words, detector, ocr, SECRET_KEY)

    assert result["wordList"] == ["仿", "刮", "封"]
    assert result["points"] == [{"x": 270, "y": 106},
                                {"x": 136, "y": 80},
                                {"x": 82, "y": 30}]
    assert result["pointJson"]
    assert result["pointJsonPlain"] == json.dumps(
        result["points"], separators=(",", ":"), ensure_ascii=False)


def test_solve_clickword_image_cleans_word_whitespace():
    result = solve_clickword_image(
        _png_bytes(), [" 封 "], _Detector([[0, 0, 30, 30]]), _Ocr("封"), SECRET_KEY)
    assert result["wordList"] == ["封"]
    assert result["points"] == [{"x": 15, "y": 15}]


def test_solve_clickword_image_filters_degenerate_boxes():
    result = solve_clickword_image(
        _png_bytes(), ["封"],
        _Detector([[0, 0, 0, 10], [0, 0, 10, 10]]), _Ocr("封"), SECRET_KEY)
    assert result["boxes"] == [[0, 0, 10, 10]]
    assert result["points"] == [{"x": 5, "y": 5}]


def test_solve_clickword_image_rejects_no_valid_boxes():
    with pytest.raises(ClickWordError, match="未检测到有效文字框"):
        solve_clickword_image(
            _png_bytes(), ["封"], _Detector([[0, 0, 0, 10]]), _Ocr("封"), SECRET_KEY)


def test_solve_clickword_image_rejects_fewer_boxes_than_words():
    with pytest.raises(ClickWordError, match="少于目标字数"):
        solve_clickword_image(
            _png_bytes(), ["封", "封"],
            _Detector([[0, 0, 30, 30]]), _Ocr("封"), SECRET_KEY)


def test_solve_clickword_image_rejects_zero_glyph_probability():
    with pytest.raises(ClickWordError, match="字形概率为 0"):
        solve_clickword_image(
            _png_bytes(), ["仿", "封"],
            _Detector([[0, 0, 30, 30], [40, 0, 70, 30]]), _Ocr("封"), SECRET_KEY)


def test_solve_clickword_image_without_secret_key_skips_encryption():
    result = solve_clickword_image(
        _png_bytes(), ["封"], _Detector([[0, 0, 30, 30]]), _Ocr("封"), None)
    assert result["pointJson"] is None


def test_solve_clickword_image_empty_secret_key_is_rejected():
    with pytest.raises(ClickWordError, match="secretKey"):
        solve_clickword_image(
            _png_bytes(), ["封"], _Detector([[0, 0, 30, 30]]), _Ocr("封"), "")


def test_glyph_probs_accepts_squeezed_one_dimensional_steps():
    ocr = _Ocr(charset="仿封", probability=[0.2, 0.9])
    probs = _glyph_probs(ocr, Image.new("RGB", (20, 20)), ["仿", "封"])
    assert probs == {"仿": 0.2, "封": 0.9}


def test_match_uses_optimal_glyph_assignment_instead_of_greedy():
    words = ["甲", "乙"]
    candidates = [["X"], ["X"]]
    glyph = [
        {"甲": 0.9, "乙": 0.8},
        {"甲": 0.85, "乙": 0.0},
    ]
    pairs, _ = match(words, candidates, glyph)
    by_word = {words[wi]: bi for wi, bi, _, method in pairs if method == "glyph"}
    assert by_word == {"甲": 1, "乙": 0}


def test_captcha_solver_validates_secret_key_before_loading_models():
    solver = CaptchaSolver.__new__(CaptchaSolver)
    solver.use_mock = False
    solver.save_dir = None
    solver.model_dir = None
    solver._ocr = None
    with pytest.raises(ClickWordError, match="secretKey"):
        solver.solve_clickword(b"image", ["封"], "")


def test_captcha_solver_warmup_loads_detector_and_reuses_ocr(monkeypatch):
    solver = CaptchaSolver.__new__(CaptchaSolver)
    solver.use_mock = False
    solver.save_dir = None
    solver.model_dir = None
    solver._ocr = None
    calls = {"detector": 0, "ocr": 0}

    def fake_detector(model_dir):
        calls["detector"] += 1
        return object()

    def fake_ocr(model_dir):
        calls["ocr"] += 1
        return object()

    monkeypatch.setattr("xdty_booking.solver.captcha_solver._get_cached_detector", fake_detector)
    monkeypatch.setattr("xdty_booking.solver.captcha_solver._get_cached_ocr", fake_ocr)

    assert solver.warmup_clickword() is True
    assert solver._ocr is not None
    assert calls == {"detector": 1, "ocr": 1}


def test_captcha_solver_save_image_sanitizes_remote_words(tmp_path):
    solver = CaptchaSolver(use_mock=True, save_dir=str(tmp_path / "captchas"))
    saved = solver._save_image(b"\x89PNG\r\n\x1a\nfake", "../../a:b*c?")
    assert saved is not None
    path = Path(saved)
    assert path.parent == tmp_path / "captchas"
    assert path.is_file()
    assert "/" not in path.name and "\\" not in path.name
    assert ":" not in path.name and "*" not in path.name and "?" not in path.name


def test_cv2_shim_rgba_unhas_channel_order():
    buffer = BytesIO()
    Image.new("RGBA", (1, 1), (10, 20, 30, 40)).save(buffer, format="PNG")
    decoded = cv2_shim.imdecode(buffer.getvalue(), cv2_shim.IMREAD_UNCHANGED)
    assert decoded.tolist() == [[[30, 20, 10, 40]]]


def test_cv2_shim_resize_preserves_alpha_and_order():
    source = np.zeros((2, 2, 4), dtype=np.uint8)
    source[0, 0] = [10, 20, 30, 40]  # OpenCV BGRA
    resized = cv2_shim.resize(
        source, (4, 4), interpolation=cv2_shim.INTER_NEAREST)
    assert resized.shape == (4, 4, 4)
    assert resized[0, 0].tolist() == [10, 20, 30, 40]
    assert resized.dtype == np.uint8


def test_cv2_hook_is_lazy_and_installs_shim_on_attribute_access():
    hook = ROOT / "packaging" / "hook-cv2-mock.py"
    script = (
        "import sys\n"
        f"sys.path.insert(0, {str(ROOT)!r})\n"
        "sys.modules.pop('cv2', None)\n"
        f"exec(open({str(hook)!r}, encoding='utf-8').read())\n"
        "import cv2\n"
        "assert 'imdecode' not in vars(cv2)\n"
        "from PIL import Image\n"
        "from io import BytesIO\n"
        "buf = BytesIO(); Image.new('RGB', (2, 2), 'white').save(buf, format='PNG')\n"
        "assert cv2.imdecode(buf.getvalue(), cv2.IMREAD_COLOR).shape == (2, 2, 3)\n"
        "assert callable(cv2.resize)\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=60)
    assert result.returncode == 0, result.stderr
