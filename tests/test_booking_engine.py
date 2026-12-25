from unittest.mock import Mock, patch

from tests.clickword_fixtures import CAPTCHA_VERIFICATION, POINT_JSON, configure_clickword_api
from xdty_booking.core.booking_engine import BookingEngine
from xdty_booking.core.models import IntervalResponse, SlotItem, TimeSlotGroup
from xdty_booking.config import AppConfig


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
