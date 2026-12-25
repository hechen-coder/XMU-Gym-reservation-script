"""main.py test-captcha 的登录态预检与响应校验回归测试。"""

import base64
import sys
from unittest.mock import Mock

from xdty_booking.config import AppConfig


def _patch_cli(monkeypatch, cfg_path):
    import main as cli

    api = Mock()
    solver = Mock()
    ensure = Mock(return_value=True)
    monkeypatch.setattr(cli, "load_config", lambda *a, **k: AppConfig())
    monkeypatch.setattr(cli, "ApiClient", lambda *a, **k: Mock())
    monkeypatch.setattr(cli, "XdtyApi", lambda *a, **k: api)
    monkeypatch.setattr(cli, "SessionManager", lambda *a, **k: Mock())
    monkeypatch.setattr(cli, "HarvestService", lambda *a, **k: Mock())
    monkeypatch.setattr(cli, "WeChatHarvester", lambda *a, **k: Mock())
    monkeypatch.setattr(cli, "Notifier", lambda *a, **k: Mock())
    monkeypatch.setattr(cli, "CaptchaSolver", lambda *a, **k: solver)
    monkeypatch.setattr(cli, "ensure_valid_session", ensure)
    monkeypatch.setattr(
        sys, "argv", ["main.py", "--config", str(cfg_path), "test-captcha"])
    return cli, api, solver, ensure


def test_test_captcha_checks_session_and_get_status(tmp_path, monkeypatch):
    cfg_path = tmp_path / "config.yaml"
    cfg_path.write_text("base_url: https://example.invalid\n", encoding="utf-8")
    cli, api, solver, ensure = _patch_cli(monkeypatch, cfg_path)
    api.get_clickword_captcha.return_value = {"status": 0, "info": "登录信息失效，请重新登录"}

    cli.main()

    ensure.assert_called_once()
    api.get_clickword_captcha.assert_called_once()
    solver.solve_clickword.assert_not_called()
    api.check_clickword_captcha.assert_not_called()


def test_test_captcha_success_flow(tmp_path, monkeypatch):
    cfg_path = tmp_path / "config.yaml"
    cfg_path.write_text("base_url: https://example.invalid\n", encoding="utf-8")
    cli, api, solver, ensure = _patch_cli(monkeypatch, cfg_path)
    image = base64.b64encode(b"\x89PNGfake").decode("ascii")
    api.get_clickword_captcha.return_value = {
        "status": 1,
        "data": {
            "captchaType": "clickWord",
            "originalImageBase64": image,
            "wordList": ["仿", "刮", "封"],
            "secretKey": "brn4qryc2q722iit",
            "challengeToken": "challenge-token",
        },
    }
    solver.solve_clickword.return_value = "point-json-cipher"
    api.check_clickword_captcha.return_value = {"status": 1, "info": "验证通过"}

    cli.main()

    ensure.assert_called_once()
    solver.solve_clickword.assert_called_once()
    assert solver.solve_clickword.call_args.args[0] == b"\x89PNGfake"
    assert solver.solve_clickword.call_args.args[1] == ["仿", "刮", "封"]
    api.check_clickword_captcha.assert_called_once()
    assert api.check_clickword_captcha.call_args.kwargs["challenge_token"] == "challenge-token"
    assert api.check_clickword_captcha.call_args.kwargs["point_json"] == "point-json-cipher"
