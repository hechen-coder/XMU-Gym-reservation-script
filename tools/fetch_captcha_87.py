"""使用本人第 87 条请求中的登录会话，在线循环获取文字点选图片和提示。

可选参数：
  -n/--count     循环获取次数，默认 1；传 0 表示不限次数，直到 Ctrl+C。
  -i/--interval  每次获取之间的间歇秒数（可为小数），默认 0。

python tools\fetch_captcha_87.py -n 50 -i 3
图片与提示统一保存到 captchas/clickword/live/（PNG 与同名 JSON）。
"""

import argparse
import json
import re
import sys
import time
from datetime import datetime

import requests

if __package__:
    from .extract_clickword import LIVE_DIR, ROOT, decode_sample
else:
    from extract_clickword import LIVE_DIR, ROOT, decode_sample


BASE = "https://xdty.xmu.edu.cn/bdlp_h5_fitness_test"
URL = BASE + "/public/index.php/index/Captcha/get"
REQUEST = ROOT / "request/文字验证码调用/[87] request_xdty.xmu.edu.cn_message.txt"
OUTPUT = LIVE_DIR

DEFAULT_COUNT = 1
DEFAULT_INTERVAL = 0.0


def request_headers():
    lines = REQUEST.read_text(encoding="utf-8-sig").splitlines()
    if not lines or not lines[0].startswith("POST /bdlp_h5_fitness_test/public/index.php/index/Captcha/get "):
        raise ValueError("第 87 条请求路径不匹配，未发送。")
    headers, cookies = {}, {}
    for line in lines[1:]:
        if not line:
            break
        name, _, value = line.partition(":")
        name, value = name.lower(), value.strip()
        if name == "cookie":
            for part in value.split(";"):
                key, _, val = part.strip().partition("=")
                if key in {"COOKIE_IS_APP_UI", "login_type", "PHPSESSID"}:
                    cookies[key] = val
        elif name in {"user-agent", "accept", "x-requested-with", "origin", "referer",
                      "sec-fetch-site", "sec-fetch-mode", "sec-fetch-dest", "accept-language"}:
            headers[name] = value
        elif name == "host" and value != "xdty.xmu.edu.cn":
            raise ValueError("抓包域名不匹配，未发送。")
    if not re.fullmatch(r"[a-zA-Z0-9,-]+", cookies.get("PHPSESSID", "")):
        raise ValueError("第 87 条请求缺少有效的会话字段。")
    return headers, cookies


def fetch_once():
    headers, cookies = request_headers()
    with requests.Session() as session:
        session.trust_env = False
        response = session.post(URL, headers=headers, cookies=cookies, data=b"",
                                timeout=(5, 15), allow_redirects=False)
        if response.status_code != 200:
            raise ValueError(f"服务器返回 HTTP {response.status_code}，未跟随跳转或重试。")
        try:
            payload = json.loads(response.content)
        except ValueError:
            raise ValueError("服务器未返回 JSON，请检查项目登录状态。") from None
    sample = decode_sample(payload)
    if sample is None:
        status = payload.get("status") if isinstance(payload, dict) else None
        info = payload.get("info", "") if isinstance(payload, dict) else ""
        if not isinstance(info, str) or not re.fullmatch(r"[\u4e00-\u9fff，。！、：, !]{1,60}", info):
            info = "请检查第 87 条请求的会话是否仍有效"
        raise ValueError(f"未收到文字点选图片（status={status}），{info}")
    return sample


def save_sample(raw, row):
    path = OUTPUT / datetime.now().strftime("%Y%m%d_%H%M%S_%f.png")
    row["file"] = path.name
    with path.open("xb") as image:
        image.write(raw)
    with path.with_suffix(".json").open("x", encoding="utf-8") as out:
        json.dump(row, out, ensure_ascii=False, indent=2)
    return path


def fetch_loop(count, interval):
    OUTPUT.mkdir(parents=True, exist_ok=True)
    index = successes = failures = 0
    while count == 0 or index < count:
        index += 1
        label = f"[{index}]" if count == 0 else f"[{index}/{count}]"
        try:
            raw, row = fetch_once()
        except (OSError, ValueError, requests.RequestException) as exc:
            failures += 1
            print(f"{label} 取图失败：{exc}", file=sys.stderr)
        else:
            path = save_sample(raw, row)
            successes += 1
            print(f"{label} HTTP 200 | clickWord | {row['width']} × {row['height']}")
            print("点选顺序：" + " → ".join(row["wordList"]))
            print(f"图片：{path}")
            print(f"提示：{path.with_suffix('.json')}")
        if count == 0 or index < count:
            if interval:
                time.sleep(interval)
    if count != 1 or failures:
        print(f"完成：共尝试 {index} 次，成功 {successes} 次，失败 {failures} 次。")
    return 0 if successes else 1


def non_negative_int(text):
    value = int(text)
    if value < 0:
        raise argparse.ArgumentTypeError("次数不能为负数")
    return value


def non_negative_float(text):
    value = float(text)
    if value < 0:
        raise argparse.ArgumentTypeError("间歇时间不能为负数")
    return value


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("-n", "--count", type=non_negative_int, default=DEFAULT_COUNT,
                        help="循环获取次数，0 表示不限次数（默认 1）")
    parser.add_argument("-i", "--interval", type=non_negative_float, default=DEFAULT_INTERVAL,
                        help="每次获取之间的间歇秒数，可为小数（默认 0）")
    args = parser.parse_args(argv)
    try:
        return fetch_loop(args.count, args.interval)
    except KeyboardInterrupt:
        print("\n已手动中断。", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
