"""项目内 clickWord 识别/加密模块的离线回归测试。"""

import json
from pathlib import Path

import pytest

from xdty_booking.solver.clickword import (
    ClickWordError,
    encrypt_point_json,
    solve_clickword_image,
)
from xdty_booking.solver.captcha_solver import _get_cached_detector, _get_cached_ocr

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "captchas" / "clickword" / "live" / "20261225_110742_095938.png"


def test_encrypt_point_json_matches_captured_point_json():
    captured = ("9LcRkHAyyntjAnfrLstxkKypE3wEErxBbGxwuIURx9gHtUnI8aX46aUnL7hjN"
                "+2PA0qMS3Q1Z0PzVgDJZ5hnSA==")
    points = [{"x": 115, "y": 82}, {"x": 166, "y": 82}, {"x": 235, "y": 41}]
    assert encrypt_point_json(points, "brn4qryc2q722iit") == captured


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
        SAMPLE.read_bytes(), words, detector, ocr, "brn4qryc2q722iit")

    assert result["wordList"] == ["仿", "刮", "封"]
    assert result["points"] == [{"x": 270, "y": 106},
                                {"x": 136, "y": 80},
                                {"x": 82, "y": 30}]
    assert result["pointJson"]
    assert result["pointJsonPlain"] == json.dumps(
        result["points"], separators=(",", ":"), ensure_ascii=False)


class _FakeDetector:
    def detection(self, image_bytes):
        return [[0, 0, 30, 30]]


class _FakeOcr:
    def classification(self, image_obj, probability=False):
        if probability:
            return {"charsets": "封", "probability": [[0.99]]}
        return "封"


def test_solve_clickword_image_refuses_partial_match():
    from io import BytesIO
    from PIL import Image

    buffer = BytesIO()
    Image.new("RGB", (100, 50), "white").save(buffer, format="PNG")
    with pytest.raises(ClickWordError, match="仅匹配到"):
        solve_clickword_image(
            buffer.getvalue(), ["仿", "刮", "封"], _FakeDetector(), _FakeOcr(),
            "brn4qryc2q722iit")
