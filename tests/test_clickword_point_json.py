"""点选验证码坐标提取与 pointJson 加密的回归测试（离线，不访问线上接口）。"""

import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import clickword_pointjson as cw  # noqa: E402


SOLVER = ROOT / "tools" / "clickword_pointjson.py"
SAMPLE = ROOT / "captchas" / "clickword" / "live" / "20261225_110742_095938.png"


def test_solver_script_exists():
    assert SOLVER.is_file()


def test_encrypt_matches_captured_request():
    """第 89 条抓包的真实 pointJson 用同一 secretKey 解密后可逐字节复现。"""
    captured = ("9LcRkHAyyntjAnfrLstxkKypE3wEErxBbGxwuIURx9gHtUnI8aX46aUnL7hjN"
                "+2PA0qMS3Q1Z0PzVgDJZ5hnSA==")
    points = [{"x": 115, "y": 82}, {"x": 166, "y": 82}, {"x": 235, "y": 41}]
    assert cw.encrypt_point_json(points, "brn4qryc2q722iit") == captured


def test_point_json_plain_format():
    points = [{"x": 270, "y": 106}, {"x": 136, "y": 80}, {"x": 82, "y": 30}]
    plain = json.dumps(points, separators=(",", ":"), ensure_ascii=False)
    assert plain == '[{"x":270,"y":106},{"x":136,"y":80},{"x":82,"y":30}]'


def test_encrypt_requires_valid_key_length():
    with pytest.raises(SystemExit):
        cw.encrypt_point_json([{"x": 1, "y": 2}], "short")


def test_similarity_accepts_containment_and_rejects_other_glyph():
    assert cw.similarity("封", "封") == 1.0
    assert cw.similarity("仿", "仿") == 1.0
    assert cw.similarity("封", "封字") >= 0.9
    assert cw.similarity("仿", "方") < 0.9


def test_match_prefers_text_then_glyph_probability():
    words = ["仿", "刮", "封"]
    candidates = [["倍"], ["方"], ["械"], ["封"], ["刮"]]
    glyph = [
        {"仿": 1e-5, "刮": 0.0, "封": 0.0},
        {"仿": 0.0095, "刮": 0.0, "封": 0.0},
        {"仿": 0.0, "刮": 0.0, "封": 0.0},
        {"仿": 0.0, "刮": 0.0, "封": 0.94},
        {"仿": 0.0, "刮": 0.72, "封": 0.0},
    ]
    pairs, _ = cw.match(words, candidates, glyph)
    by_word = {words[wi]: (bi, method) for wi, bi, _, method in pairs}
    assert by_word == {"仿": (1, "glyph"), "刮": (4, "text"), "封": (3, "text")}


def test_live_sample_end_to_end(tmp_path):
    """真实线上图的完整流程：检测框 → 匹配 → 坐标 → 加密 → 解密校验。"""
    pytest.importorskip("ddddocr")
    pytest.importorskip("Crypto")

    image = ROOT / "captchas" / "clickword" / "live" / "20261225_110742_095938.png"
    if not image.is_file():
        pytest.skip("缺少线上样例图")

    out = tmp_path / "result.json"
    debug = tmp_path / "debug.png"
    code = cw.main([
        str(image), "--strict",
        "--json-out", str(out), "--debug", str(debug),
    ])
    assert code == 0
    result = json.loads(out.read_text(encoding="utf-8"))
    assert result["wordList"] == ["仿", "刮", "封"]
    assert result["points"] == [{"x": 270, "y": 106},
                                {"x": 136, "y": 80},
                                {"x": 82, "y": 30}]
    assert result["secretKey"] == "brn4qryc2q722iit"
    assert debug.is_file()


def test_live_sample_without_secret_key(tmp_path):
    pytest.importorskip("ddddocr")
    image = ROOT / "captchas" / "clickword" / "live" / "20261225_110742_095938.png"
    if not image.is_file():
        pytest.skip("缺少线上样例图")
    out = tmp_path / "result.json"
    cw.main([str(image), "--json-out", str(out), "--capture", str(tmp_path)])
    result = json.loads(out.read_text(encoding="utf-8"))
    assert result["pointJson"] is None
    assert result["points"]


def test_pick_model_dir_prefers_local_copy(tmp_path):
    """默认用项目内 models/ddddocr；--package-models 强制回退包内模型。"""
    local_ready = all((cw.MODEL_DIR / name).is_file() for name in cw.MODEL_FILES)
    args = cw.parse_args([str(SAMPLE)])
    assert cw.pick_model_dir(args) == (cw.MODEL_DIR if local_ready else None)

    forced = cw.parse_args([str(SAMPLE), "--package-models"])
    assert cw.pick_model_dir(forced) is None

    missing = cw.parse_args([str(SAMPLE), "--model-dir", str(tmp_path / "nope")])
    with pytest.raises(SystemExit):
        cw.pick_model_dir(missing)

    # 只需 common_det.onnx + common_old.onnx，不再包含 beta 的 common.onnx
    minimal = tmp_path / "minimal"
    minimal.mkdir()
    for name in cw.BASE_MODEL_FILES:
        (minimal / name).write_bytes(b"stub")
    assert cw.pick_model_dir(cw.parse_args([str(SAMPLE), "--model-dir", str(minimal)])) == minimal
    assert "common.onnx" not in cw.MODEL_FILES


def test_beta_option_is_removed():
    with pytest.raises(SystemExit):
        cw.parse_args([str(SAMPLE), "--beta"])


def test_build_models_restores_ddddocr_module_file():
    """加载项目本地模型后必须恢复 ddddocr.__file__，不影响后续 --package-models 调用。"""
    ddddocr = pytest.importorskip("ddddocr")
    if not all((cw.MODEL_DIR / name).is_file() for name in cw.BASE_MODEL_FILES):
        pytest.skip("缺少本地模型副本")
    orig_file = ddddocr.__file__
    cw.build_models(cw.MODEL_DIR)
    assert ddddocr.__file__ == orig_file


def test_prepare_models_copies_and_writes_manifest(tmp_path, monkeypatch):
    """准备脚本能落盘模型副本与 manifest；校验模式认可一致副本。"""
    pytest.importorskip("ddddocr")
    import prepare_ddddocr_models as pm

    monkeypatch.setattr(pm, "MODEL_FILES", ("common_old.onnx",))
    target = tmp_path / "models"
    assert pm.main(["--dir", str(target)]) == 0
    manifest = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["files"][0]["name"] == "common_old.onnx"
    assert manifest["totalBytes"] == (target / "common_old.onnx").stat().st_size
    assert pm.main(["--dir", str(target), "--check"]) == 0


def test_prepare_models_removes_redundant_beta_model(tmp_path, monkeypatch):
    pytest.importorskip("ddddocr")
    import prepare_ddddocr_models as pm

    monkeypatch.setattr(pm, "MODEL_FILES", ("common_old.onnx",))
    target = tmp_path / "models"
    target.mkdir()
    (target / "common.onnx").write_bytes(b"old beta model")
    assert pm.main(["--dir", str(target)]) == 0
    assert not (target / "common.onnx").exists()
    assert pm.main(["--dir", str(target), "--check"]) == 0


def test_batch_mode_exports_results(tmp_path):
    """批量模式：每张图一个 JSON + 标注图，附 summary.json；无同名 JSON 的图跳过。"""
    pytest.importorskip("ddddocr")
    if not SAMPLE.is_file():
        pytest.skip("缺少线上样例图")

    batch = tmp_path / "live"
    batch.mkdir()
    shutil.copy(SAMPLE, batch / SAMPLE.name)
    shutil.copy(SAMPLE.with_suffix(".json"), batch / SAMPLE.with_suffix(".json").name)
    orphan = batch / "orphan.png"
    shutil.copy(SAMPLE, orphan)
    out = tmp_path / "ans"

    code = cw.main(["--batch", str(batch), "--out-dir", str(out)])
    assert code == 0

    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert summary["total"] == 1
    assert summary["ok"] == 1
    assert summary["failed"] == 0
    assert summary["skipped"] == ["orphan.png"]

    result = json.loads((out / f"{SAMPLE.stem}.pointjson.json").read_text(encoding="utf-8"))
    assert result["points"] == [{"x": 270, "y": 106},
                                {"x": 136, "y": 80},
                                {"x": 82, "y": 30}]
    assert (out / f"{SAMPLE.stem}.debug.png").is_file()


def test_batch_mode_no_debug_flag(tmp_path):
    pytest.importorskip("ddddocr")
    if not SAMPLE.is_file():
        pytest.skip("缺少线上样例图")
    batch = tmp_path / "live"
    batch.mkdir()
    shutil.copy(SAMPLE, batch / SAMPLE.name)
    shutil.copy(SAMPLE.with_suffix(".json"), batch / SAMPLE.with_suffix(".json").name)
    out = tmp_path / "ans"
    cw.main(["--batch", str(batch), "--out-dir", str(out), "--no-debug"])
    assert not list(out.glob("*.debug.png"))
    assert (out / "summary.json").is_file()
