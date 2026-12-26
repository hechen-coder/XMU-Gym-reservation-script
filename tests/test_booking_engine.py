from unittest.mock import Mock, patch

import pytest

from tests.clickword_fixtures import CAPTCHA_VERIFICATION, POINT_JSON, configure_clickword_api
from xdty_booking.core.booking_engine import BookingEngine
from xdty_booking.core.models import IntervalResponse, SlotItem, TimeSlotGroup
from xdty_booking.config import AppConfig
from xdty_booking.solver.clickword import ClickWordError


def _intervals_for_slot(slot):
    group = TimeSlotGroup("19:30-21:00", "19:30", "21:00", slot.date, "6", "周六", [slot])
    return IntervalResponse(status=1, info="", venue_id="14", date_list=[], time_slot_list=[group])


def _slot(status="available", selected=80):
    return SlotItem(
        column_id="67",
        date="2026-09-12",
        area_name="爱秋体育馆健身房",
        interval_id="3087",
        price=0,
        selected=selected,
        max_count=95,
        status=status,
    )


def test_booking_engine_full_flow_success():
    api = Mock()
    solver = Mock()
    configure_clickword_api(api, solver)

    slot = _slot()
    api.get_intervals.return_value = _intervals_for_slot(slot)
    api.choose_verify.return_value = {"status": 1}
    api.add_order.return_value = {"status": 1, "info": "预约成功", "data": []}

    cfg = AppConfig()
    engine = BookingEngine(api=api, captcha_solver=solver, config=cfg)
    result = engine.execute_booking(target_date="2026-09-12")

    assert result["success"] is True
    assert result["info"] == "预约成功"
    assert api.add_order.called
    assert api.choose_verify.called
    assert api.get_venue_config.called
    assert api.get_clickword_captcha.called
    assert api.check_clickword_captcha.called

    solve_args = solver.solve_clickword.call_args.args
    assert solve_args[1] == ["仿", "刮", "封"]
    assert solve_args[2] == "brn4qryc2q722iit"
    order_kwargs = api.add_order.call_args.kwargs
    assert order_kwargs["captcha_verification"] == CAPTCHA_VERIFICATION
    assert "captcha" not in order_kwargs


def test_booking_engine_skips_captcha_when_venue_config_disables_it():
    api = Mock()
    solver = Mock()
    configure_clickword_api(api, solver)
    api.get_venue_config.return_value = {
        "status": 1,
        "data": {"info": {"isCanAppoint": True, "behavior_captcha": False}},
    }
    api.get_intervals.return_value = _intervals_for_slot(_slot())
    api.choose_verify.return_value = {"status": 1}
    api.add_order.return_value = {"status": 1, "info": "预约成功"}

    result = BookingEngine(api, solver, AppConfig()).execute_booking(target_date="2026-09-12")

    assert result["success"] is True
    api.get_clickword_captcha.assert_not_called()
    solver.solve_clickword.assert_not_called()
    assert api.add_order.call_args.kwargs["captcha_verification"] == ""


def test_booking_engine_slot_not_found():
    api = Mock()
    mock_interval_resp = Mock()
    mock_interval_resp.status = 1
    mock_interval_resp.find_slot.return_value = None
    api.get_intervals.return_value = mock_interval_resp

    cfg = AppConfig()
    engine = BookingEngine(api=api, captcha_solver=Mock(), config=cfg)
    result = engine.execute_booking(target_date="2026-09-12")

    assert result["success"] is False
    assert "未找到指定时段" in result["info"]


def test_booking_engine_retry_on_captcha_error():
    api = Mock()
    solver = Mock()
    configure_clickword_api(api, solver)
    solver.solve_clickword.side_effect = [POINT_JSON, POINT_JSON]

    api.get_intervals.return_value = _intervals_for_slot(_slot())
    api.choose_verify.return_value = {"status": 1}

    # 第一次失败（验证码错误），重新点选校验后第二次成功
    api.add_order.side_effect = [
        {"status": 0, "info": "验证码错误"},
        {"status": 1, "info": "预约成功", "data": []}
    ]

    cfg = AppConfig()
    cfg.scheduler.retry_interval_ms = 10
    engine = BookingEngine(api=api, captcha_solver=solver, config=cfg)
    result = engine.execute_booking(target_date="2026-09-12")

    assert result["success"] is True
    assert api.add_order.call_count == 2
    assert api.get_clickword_captcha.call_count == 2
    assert solver.solve_clickword.call_count == 2
    assert api.add_order.call_args_list[1].kwargs["captcha_verification"] == CAPTCHA_VERIFICATION


def test_booking_engine_fails_when_clickword_verification_fails():
    api = Mock()
    solver = Mock()
    configure_clickword_api(api, solver)
    api.check_clickword_captcha.return_value = {"status": 0, "info": "验证失败"}
    api.get_intervals.return_value = _intervals_for_slot(_slot())
    api.choose_verify.return_value = {"status": 1}

    with patch("xdty_booking.core.booking_engine.time.sleep"):
        result = BookingEngine(api, solver, AppConfig()).execute_booking(target_date="2026-09-12")

    assert result["success"] is False
    assert result["reason"] == "captcha_failed"
    assert api.get_clickword_captcha.call_count == 3
    api.add_order.assert_not_called()


def test_booking_engine_with_interval_id():
    api = Mock()
    solver = Mock()
    configure_clickword_api(api, solver)

    api.get_intervals.return_value = _intervals_for_slot(_slot(selected=10))
    api.choose_verify.return_value = {"status": 1}
    api.add_order.return_value = {"status": 1, "info": "预约成功"}

    engine = BookingEngine(api=api, captcha_solver=solver, config=AppConfig())
    res = engine.execute_booking(interval_id="3087")
    assert res["success"] is True
    assert res["slot"].interval_id == "3087"


def test_booking_engine_snipe_booking_success():
    api = Mock()
    engine = BookingEngine(api=api, captcha_solver=Mock(), config=AppConfig())
    with patch.object(engine, "execute_booking") as mock_exec:
        # First attempt full, second attempt success
        mock_exec.side_effect = [
            {"success": False, "info": "已约满", "full": True},
            {"success": True, "info": "捡漏成功"}
        ]
        res = engine.snipe_booking(target_date="2026-09-12", poll_interval=0.01, max_duration_seconds=5)
        assert res["success"] is True
        assert mock_exec.call_count == 2


def test_next_poll_delay_adds_bounded_random_jitter(monkeypatch):
    import xdty_booking.core.booking_engine as booking_engine

    monkeypatch.setattr(booking_engine.random, "uniform", lambda low, high: high)
    assert booking_engine._next_poll_delay(15) == pytest.approx(18.0)
    assert booking_engine._next_poll_delay(20) == pytest.approx(24.0)
    # 抖动上限为 5 秒，30 秒基础间隔不会变成 36 秒
    assert booking_engine._next_poll_delay(30) == pytest.approx(35.0)


def _engine_for_captcha(retry_count=5):
    api = Mock()
    solver = Mock()
    configure_clickword_api(api, solver)
    api.get_intervals.return_value = _intervals_for_slot(_slot())
    api.choose_verify.return_value = {"status": 1}
    cfg = AppConfig()
    cfg.scheduler.retry_count = retry_count
    cfg.scheduler.retry_interval_ms = 10
    cfg.captcha.human_delay_min_ms = 0
    cfg.captcha.human_delay_max_ms = 0
    engine = BookingEngine(api=api, captcha_solver=solver, config=cfg)
    return api, solver, engine


def test_captcha_human_delay_is_applied():
    api, solver, engine = _engine_for_captcha()
    engine.cfg.captcha.human_delay_min_ms = 200
    engine.cfg.captcha.human_delay_max_ms = 400
    api.add_order.return_value = {"status": 1, "info": "预约成功"}

    with patch("xdty_booking.core.booking_engine.random.randint", return_value=350), \
         patch("xdty_booking.core.booking_engine.time.sleep") as sleep:
        result = engine.execute_booking(target_date="2026-09-12")

    assert result["success"] is True
    sleep.assert_any_call(0.35)


def test_captcha_get_login_failure_stops_retry_and_preserves_info():
    api, solver, engine = _engine_for_captcha()
    api.get_clickword_captcha.return_value = {"status": 0, "info": "登录信息失效，请重新登录"}

    result = engine.execute_booking(target_date="2026-09-12")

    assert result["success"] is False
    assert result["reason"] == "captcha_failed"
    assert "登录信息失效" in result["info"]
    api.get_clickword_captcha.assert_called_once()
    solver.solve_clickword.assert_not_called()
    api.add_order.assert_not_called()


def test_captcha_type_mismatch_stops_immediately():
    api, solver, engine = _engine_for_captcha()
    api.get_clickword_captcha.return_value = {
        "status": 1,
        "data": {"captchaType": "blockPuzzle"},
    }

    result = engine.execute_booking(target_date="2026-09-12")

    assert result["reason"] == "captcha_unsupported"
    api.get_clickword_captcha.assert_called_once()
    solver.solve_clickword.assert_not_called()
    api.add_order.assert_not_called()


def test_nonretryable_solver_error_stops_immediately():
    api, solver, engine = _engine_for_captcha()
    solver.solve_clickword.side_effect = ClickWordError(
        "mock 模式不支持 clickWord 点选验证码", retryable=False)

    result = engine.execute_booking(target_date="2026-09-12")

    assert result["reason"] == "captcha_unavailable"
    api.get_clickword_captcha.assert_called_once()
    api.add_order.assert_not_called()


def test_last_order_retry_does_not_reacquire_captcha():
    api, solver, engine = _engine_for_captcha(retry_count=1)
    api.add_order.return_value = {"status": 0, "info": "验证码错误"}

    with patch("xdty_booking.core.booking_engine.time.sleep") as sleep:
        result = engine.execute_booking(target_date="2026-09-12")

    assert result["success"] is False
    api.get_clickword_captcha.assert_called_once()
    solver.solve_clickword.assert_called_once()
    api.add_order.assert_called_once()
    sleep.assert_not_called()


def test_broader_captcha_error_phrase_triggers_refresh():
    api, solver, engine = _engine_for_captcha(retry_count=2)
    solver.solve_clickword.side_effect = [POINT_JSON, POINT_JSON]
    api.add_order.side_effect = [
        {"status": 0, "info": "验证已过期"},
        {"status": 1, "info": "预约成功"},
    ]

    with patch("xdty_booking.core.booking_engine.time.sleep"):
        result = engine.execute_booking(target_date="2026-09-12")

    assert result["success"] is True
    assert api.get_clickword_captcha.call_count == 2
    assert solver.solve_clickword.call_count == 2
    assert api.add_order.call_count == 2


def test_captcha_check_non_dict_data_is_retried_then_fails():
    api, solver, engine = _engine_for_captcha()
    api.check_clickword_captcha.return_value = {"status": 1, "data": ["invalid"]}

    with patch("xdty_booking.core.booking_engine.time.sleep"):
        result = engine.execute_booking(target_date="2026-09-12")

    assert result["reason"] == "captcha_failed"
    assert api.get_clickword_captcha.call_count == 3
    api.add_order.assert_not_called()


def test_add_order_think_error_returns_sanitized_outcome_unknown():
    api, solver, engine = _engine_for_captcha()
    api.add_order.return_value = {
        "status": 0,
        "info": "预约失败#0 think\\Error /www/bdlp_h5_fitness_test/index.php",
    }

    result = engine.execute_booking(target_date="2026-09-12")

    assert result["reason"] == "outcome_unknown"
    assert "服务端处理异常" in result["info"]
    assert "think" not in result["info"]
    assert "/www/" not in result["info"]
    api.add_order.assert_called_once()


@pytest.mark.parametrize("failure", [
    {"success": False, "reason": "captcha_unsupported", "info": "不支持的验证码类型"},
    {"success": False, "reason": "captcha_unavailable", "info": "本地识别不可用"},
    {"success": False, "reason": "not_appointable", "info": "当前场馆不可预约"},
])
def test_snipe_stops_on_unrecoverable_reasons(failure):
    engine = BookingEngine(api=Mock(), captcha_solver=Mock(), config=AppConfig())
    with patch.object(engine, "execute_booking", return_value=failure) as mock_exec:
        result = engine.snipe_booking(
            target_date="2026-09-12", poll_interval=0.01, max_duration_seconds=5)

    assert result is failure
    assert mock_exec.call_count == 1
