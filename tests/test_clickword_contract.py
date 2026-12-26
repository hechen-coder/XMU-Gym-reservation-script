"""按 request/文字验证码调用 抓包核对请求表单与响应字段。"""

import base64
from unittest.mock import Mock, patch
from urllib.parse import urlencode

import pytest
import requests

from xdty_booking.api.client import ApiClient
from xdty_booking.api.endpoints import XdtyApi
from xdty_booking.config import AppConfig
from xdty_booking.core.booking_engine import BookingEngine


CAPTURE_CHOOSE_BODY = (
    "stadium_id=16&selected=%5B%7B%22date%22%3A%222026-12-25%22%2C%22week%22%3A%225%22"
    "%2C%22week_msg%22%3A%22%E5%91%A8%E4%BA%94%22%2C%22area_name%22%3A%22%E7%88%B1%E7%A7%8B"
    "%E4%BD%93%E8%82%B2%E9%A6%86%E5%81%A5%E8%BA%AB%E6%88%BF%22%2C%22interval_time%22%3A%22"
    "18%3A00-19%3A30%22%2C%22interval_id%22%3A%223079%22%2C%22area_id%22%3A%2267%22%2C%22"
    "price%22%3A%220%22%7D%5D&venue_id=14&is_academy=1"
)
CAPTURE_CHECK_BODY = (
    "captchaType=clickWord&challengeToken=a6b2a7165a734418abda27832ce17bdf&pointJson="
    "9LcRkHAyyntjAnfrLstxkKypE3wEErxBbGxwuIURx9gHtUnI8aX46aUnL7hjN%2B2PA0qMS3Q1Z0PzVg"
    "DJZ5hnSA%3D%3D"
)
CAPTURE_ADD_ORDER_BODY = (
    "stadium_id=16&venue_id=14&stadium_name=%E7%BF%94%E5%AE%89%E6%A0%A1%E5%8C%BA%E5%81%A5"
    "%E8%BA%AB%E6%88%BF&project_name=%E5%81%A5%E8%BA%AB%E6%88%BF&is_academy=1&academy_name="
    "&mark=&details%5B0%5D%5Bdate%5D=2026-12-25&details%5B0%5D%5Bweek%5D=5&details%5B0%5D"
    "%5Bweek_msg%5D=%E5%91%A8%E4%BA%94&details%5B0%5D%5Barea_name%5D=%E7%88%B1%E7%A7%8B%"
    "E4%BD%93%E8%82%B2%E9%A6%86%E5%81%A5%E8%BA%AB%E6%88%BF&details%5B0%5D%5Binterval_time"
    "%5D=18%3A00-19%3A30&details%5B0%5D%5Binterval_id%5D=3079&details%5B0%5D%5Barea_id%5D=67"
    "&details%5B0%5D%5Bprice%5D=0&category_id=8&captchaVerification="
    "c360f5e1e53c2a7716b601e387508e31&is_vip=0&pay_type=1"
)


@pytest.fixture
def client():
    client = ApiClient(base_url="https://xdty.xmu.edu.cn/bdlp_h5_fitness_test")
    client.set_session_token("5f6378e3000d11f2909f0242ac110002")
    return client


def _response(data=None):
    response = Mock(status_code=200)
    response.json.return_value = {"status": 1, "info": "", "data": [] if data is None else data}
    return response


def test_choose_verify_form_matches_capture(client):
    api = XdtyApi(client, uid="1073507")
    selected = [{
        "date": "2026-12-25", "week": "5", "week_msg": "周五",
        "area_name": "爱秋体育馆健身房", "interval_time": "18:00-19:30",
        "interval_id": "3079", "area_id": "67", "price": "0",
    }]
    with patch.object(client.session, "post", return_value=_response()) as post:
        api.choose_verify(stadium_id=16, venue_id=14, selected_slots=selected, is_academy=1)
        body = post.call_args.kwargs["data"]
    assert urlencode(body) == CAPTURE_CHOOSE_BODY


def test_venue_config_form_matches_capture(client):
    api = XdtyApi(client)
    with patch.object(client.session, "post", return_value=_response()) as post:
        api.get_venue_config(stadium_id=16, venue_id=14, category_id=8)
        body = post.call_args.kwargs["data"]
    assert urlencode(body) == "stadium_id=16&venue_id=14&category_id=8"


def test_captcha_get_request_is_empty_post(client):
    api = XdtyApi(client)
    with patch.object(client.session, "post", return_value=_response()) as post:
        api.get_clickword_captcha()
        call = post.call_args
    assert call.args[0].endswith("public/index.php/index/Captcha/get")
    assert call.kwargs["data"] is None
    assert call.kwargs["headers"]["content-type"] is None
    prepared = client.session.prepare_request(requests.Request(
        "POST", call.args[0], data=None, headers=call.kwargs["headers"]))
    assert "content-type" not in {name.lower() for name in prepared.headers}
    assert prepared.headers.get("Content-Length") == "0"


def test_captcha_check_form_matches_capture(client):
    api = XdtyApi(client)
    with patch.object(client.session, "post", return_value=_response()) as post:
        api.check_clickword_captcha(
            "a6b2a7165a734418abda27832ce17bdf",
            "9LcRkHAyyntjAnfrLstxkKypE3wEErxBbGxwuIURx9gHtUnI8aX46aUnL7hjN"
            "+2PA0qMS3Q1Z0PzVgDJZ5hnSA==",
        )
        body = post.call_args.kwargs["data"]
    assert urlencode(body) == CAPTURE_CHECK_BODY


def test_add_order_form_matches_capture_even_with_float_price(client):
    api = XdtyApi(client)
    with patch.object(client.session, "post", return_value=_response()) as post:
        api.add_order(
            stadium_id=16, venue_id=14, stadium_name="翔安校区健身房", project_name="健身房",
            area_name="爱秋体育馆健身房", date="2026-12-25", week="5", week_msg="周五",
            interval_time="18:00-19:30", interval_id="3079", area_id="67",
            captcha_verification="c360f5e1e53c2a7716b601e387508e31",
            category_id=8, price=0.0, is_academy=1, is_vip=0, pay_type=1,
        )
        body = post.call_args.kwargs["data"]
    assert urlencode(body) == CAPTURE_ADD_ORDER_BODY


def test_venue_config_response_parses_clickword_requirement():
    api = Mock()
    api.get_venue_config.return_value = {
        "status": 1,
        "info": "验证成功",
        "data": {"info": {
            "needRemark": 0, "isCanAppoint": True, "isCanAppointMsg": "", "phone": "",
            "verify_phone": False, "behavior_captcha": True,
            "behavior_captcha_type": "clickWord",
        }},
    }
    engine = BookingEngine(api=api, captcha_solver=Mock(), config=AppConfig())

    assert engine._resolve_captcha_requirement(engine.cfg.target) == (True, "clickWord", None)


def test_captcha_get_and_check_response_fields_flow_into_verification():
    api = Mock()
    api.get_clickword_captcha.return_value = {
        "status": 1,
        "info": "",
        "data": {
            "captchaType": "clickWord",
            "originalImageBase64": base64.b64encode(b"image").decode("ascii"),
            "secretKey": "brn4qryc2q722iit",
            "wordList": ["诡", "密", "噶"],
            "challengeToken": "a6b2a7165a734418abda27832ce17bdf",
            "expiresIn": 180,
        },
    }
    api.check_clickword_captcha.return_value = {
        "status": 1,
        "info": "验证通过",
        "data": {
            "captchaVerification": "c360f5e1e53c2a7716b601e387508e31",
            "expiresIn": 176,
        },
    }
    solver = Mock()
    solver.solve_clickword.return_value = "point-json-cipher"
    cfg = AppConfig()
    cfg.captcha.human_delay_min_ms = 0
    cfg.captcha.human_delay_max_ms = 0
    engine = BookingEngine(api=api, captcha_solver=solver, config=cfg)

    verification, failure = engine._obtain_clickword_verification()

    assert verification == "c360f5e1e53c2a7716b601e387508e31"
    assert failure is None
    solver.solve_clickword.assert_called_once_with(
        b"image", ["诡", "密", "噶"], "brn4qryc2q722iit")
    api.check_clickword_captcha.assert_called_once_with(
        challenge_token="a6b2a7165a734418abda27832ce17bdf",
        point_json="point-json-cipher",
        captcha_type="clickWord",
    )
