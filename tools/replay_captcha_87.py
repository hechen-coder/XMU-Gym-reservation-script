"""在本机模拟第 87 条空 POST，回放已保存的文字点选图片。"""

import argparse
import http.client
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

if __package__:
    from .extract_clickword import LIVE_DIR, ROOT, decode_sample
else:
    from extract_clickword import LIVE_DIR, ROOT, decode_sample


CAPTURES = ROOT / "request" / "文字验证码调用"
ENDPOINT = "/bdlp_h5_fitness_test/public/index.php/index/Captcha/get"


def read_capture(folder, kind):
    path = folder / f"[87] {kind}_xdty.xmu.edu.cn_message.txt"
    head, separator, body = path.read_text(encoding="utf-8-sig").partition("\n\n")
    if not separator:
        raise ValueError(f"{path.name} 缺少 HTTP 头与正文之间的空行")
    return head.splitlines(), body


def load_exchange(folder):
    lines, body = read_capture(folder, "request")
    method, path, _ = lines[0].split()
    headers = {}
    for line in lines[1:]:
        name, _, value = line.partition(":")
        if name.lower() in {"accept", "accept-language", "x-requested-with",
                            "user-agent", "content-length"}:
            headers[name.lower()] = value.strip()
    if (method, path, headers.get("content-length"), body) != ("POST", ENDPOINT, "0", ""):
        raise ValueError("第 87 条请求应为 Captcha/get 的空 POST")
    # 保留 Cookie 的结构，丢弃抓包中的真实会话和含订单参数的 Referer。
    headers["Cookie"] = "COOKIE_IS_APP_UI=0; login_type=4; PHPSESSID=local-demo"

    lines, body = read_capture(folder, "response")
    payload = json.loads(body)
    if lines[0].split()[1] != "200" or payload.get("status") != 1:
        raise ValueError("第 87 条抓包未成功取图")
    data = payload["data"]
    fields = ("captchaType", "originalImageBase64", "wordList", "expiresIn")
    safe = {"status": 1, "info": payload["info"], "data": {k: data[k] for k in fields}}
    return method, path, headers, json.dumps(safe, ensure_ascii=False).encode("utf-8")


class ReplayHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        if (self.path != ENDPOINT or self.headers.get("Content-Length") != "0"
                or self.headers.get("X-Requested-With") != "XMLHttpRequest"):
            self.send_error(400)
            return
        body = self.server.reply
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def replay(folder, output):
    method, path, headers, reply = load_exchange(folder)
    with HTTPServer(("127.0.0.1", 0), ReplayHandler) as server:
        server.reply = reply
        server.timeout = 5
        host, port = server.server_address
        headers["Origin"] = f"http://{host}:{port}"
        headers["Referer"] = headers["Origin"] + "/bdlp_h5_fitness_test/view/stadium/confirm.html"
        worker = threading.Thread(target=server.handle_request, daemon=True)
        worker.start()
        client = http.client.HTTPConnection(host, port, timeout=5)
        try:
            print(f"[本机回放] {method} {headers['Origin']}{path} (0 字节)")
            client.request(method, path, body=b"", headers=headers)
            response = client.getresponse()
            if response.status != 200:
                raise ValueError(f"模拟请求失败，HTTP {response.status}")
            payload = json.loads(response.read())
        finally:
            client.close()
            worker.join(timeout=5)

    sample = decode_sample(payload)
    if sample is None:
        raise ValueError("响应不是有效的 clickWord 数据")
    raw, row = sample
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(raw)
    print(f"HTTP 200 | status={payload['status']} | {payload['info']}")
    print("点选顺序：" + " → ".join(row["wordList"]))
    print(f"图片：{output} ({row['width']} × {row['height']})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=CAPTURES, help="第 87 条抓包所在目录")
    parser.add_argument("--out", type=Path, default=LIVE_DIR / "87.png",
                        help="输出 PNG 路径（默认统一到 captchas/clickword/live/87.png）")
    args = parser.parse_args()
    try:
        replay(args.source, args.out)
    except (OSError, ValueError, KeyError, http.client.HTTPException) as exc:
        parser.exit(1, f"回放失败：{exc}\n")
