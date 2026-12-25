import requests
from typing import Optional, Dict, Any
import logging

logger = logging.getLogger(__name__)

DEFAULT_HEADERS = {
    "user-agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/144.0.0.0 Safari/537.36 "
        "MicroMessenger/7.0.20.1781(0x6700143B) NetType/WIFI MiniProgramEnv/Windows "
        "WindowsWechat/WMPF WindowsWechat(0x63090a13) UnifiedPCWindowsWechat(0xf2541f38) "
        "XWEB/25819 miniProgram/wx81a2b2fa90759cb7"
    ),
    "x-requested-with": "XMLHttpRequest",
    "origin": "https://xdty.xmu.edu.cn",
    "accept": "*/*",
    "accept-language": "zh-CN,zh;q=0.9",
    "content-type": "application/x-www-form-urlencoded; charset=UTF-8",
    "sec-fetch-site": "same-origin",
    "sec-fetch-mode": "cors",
    "sec-fetch-dest": "empty",
}

class ApiClient:
    """
    HTTP 连接客户端：
    1. 维持统一的 requests.Session、Cookie 状态与长连接
    2. 严格对齐微信小程序 H5 WebView 的 User-Agent 与 Headers
    """
    def __init__(self, base_url: str = "https://xdty.xmu.edu.cn/bdlp_h5_fitness_test"):
        self.base_url = base_url.rstrip("/")
        self.session = requests.Session()
        # 禁用系统代理干扰，直连校园网系统，防止被本地科学上网代理（Clash/V2Ray等）拦截导致 SSL EOF 异常
        self.session.trust_env = False
        self.session.headers.update(DEFAULT_HEADERS)
        self.session.cookies.set("Path", "/")
        self.session.cookies.set("login_type", "4")
        self.session.cookies.set("COOKIE_IS_APP_UI", "0")
        try:
            import brotli  # noqa: F401
        except ImportError:
            pass
        else:
            # 抓包请求头包含 br；仅在本机确实安装 brotli 时才声明支持，
            # 避免服务端返回 br 却无法解压。
            self.session.headers["accept-encoding"] = "gzip, deflate, br"

    def set_session_token(self, phpsessid: str):
        """更新 PHPSESSID，保留服务端已设置的同值 Cookie 及其作用域。"""
        jar = self.session.cookies
        session_cookies = [cookie for cookie in jar if cookie.name == "PHPSESSID"]
        server_cookie = next(
            (cookie for cookie in session_cookies if cookie.domain and cookie.value == phpsessid),
            None,
        )
        for cookie in session_cookies:
            if cookie is not server_cookie:
                jar.clear(cookie.domain, cookie.path, cookie.name)
        if server_cookie is None and phpsessid:
            jar.set("PHPSESSID", phpsessid)

    def post(self, path: str, data: Optional[Dict[str, Any]] = None, referer: Optional[str] = None) -> requests.Response:
        url = f"{self.base_url}/{path.lstrip('/')}"
        headers = {}
        if data is None:
            # 抓包 Captcha/get 为空 POST，不带表单 content-type；
            # requests 会用 None 移除 Session 默认头，同时保留 Content-Length: 0。
            headers["content-type"] = None
        if referer:
            headers["referer"] = referer
        return self.session.post(url, data=data, headers=headers, timeout=10)

    def get(self, path: str, params: Optional[Dict[str, Any]] = None, referer: Optional[str] = None) -> requests.Response:
        url = f"{self.base_url}/{path.lstrip('/')}"
        headers = {}
        if referer:
            headers["referer"] = referer
        return self.session.get(url, params=params, headers=headers, timeout=10)
