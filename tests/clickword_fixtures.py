"""测试用的 clickWord 接口桩，模拟第 86/87/89 条抓包的最小响应。"""

import base64

CAPTCHA_VERIFICATION = "captcha-verification-test"
POINT_JSON = "point-json-cipher-test"


def configure_clickword_api(api, solver=None, verification=CAPTCHA_VERIFICATION):
    """给 Mock 的 XdtyApi / CaptchaSolver 配好文字点选验证链路。"""
    api.get_venue_config.return_value = {
        "status": 1,
        "info": "验证成功",
        "data": {"info": {
            "isCanAppoint": True,
            "behavior_captcha": True,
            "behavior_captcha_type": "clickWord",
        }},
    }
    api.get_clickword_captcha.return_value = {
        "status": 1,
        "info": "",
        "data": {
            "captchaType": "clickWord",
            "originalImageBase64": base64.b64encode(b"\x89PNGfake-clickword").decode("ascii"),
            "secretKey": "brn4qryc2q722iit",
            "wordList": ["仿", "刮", "封"],
            "challengeToken": "challenge-token-test",
            "expiresIn": 180,
        },
    }
    api.check_clickword_captcha.return_value = {
        "status": 1,
        "info": "验证通过",
        "data": {"captchaVerification": verification, "expiresIn": 176},
    }
    if solver is not None:
        solver.solve_clickword.return_value = POINT_JSON
    return api
