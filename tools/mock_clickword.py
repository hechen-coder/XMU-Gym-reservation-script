"""Generate independent Chinese character exercises through a loopback-only HTTP mock."""

import argparse
import base64
import http.client
import io
import json
import math
import os
import random
import threading
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

if __package__:
    from .extract_clickword import ROOT, decode_sample, export_csv
else:
    from extract_clickword import ROOT, decode_sample, export_csv


WORDS = "".join(dict.fromkeys(
    "春夏秋冬东西南北梅兰竹菊山川湖海风雨雷电星云雪月日光天空水火木土"
    "松柏桃李杏梨柳杨荷花稻麦茶树草叶鱼鸟虫燕雁鹤蝶猫鹿虎熊鹰马羊兔狗"
    "江河溪泉浪潮帆港船桥岸沙岛石峰林田园村城楼阁门窗灯影钟声琴棋书画"
    "读写听说跑跳游泳足球羽毛网球排篮运动漫步飞行车路远近高低长短大小"
    "静深清浅蓝红青白黄绿紫黑橙金银铜铁玉竹纸笔墨香诗歌笑语朝暮晴夜晨"
    "明亮暖凉冷寒微轻新旧快慢圆方平安和乐知学问心意想念友爱欢喜梦醒光"
    "汉字数理科学实验数据分析课程作业研究校园教室图馆体育场地时间顺序"
))
FONTS = [Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / name
         for name in ("msyh.ttc", "simkai.ttf", "simhei.ttf", "simsun.ttc")]
FONTS = [str(path) for path in FONTS if path.exists()]
PALETTES = [
    ("#9ACEE6", "#FFF4D5", "#839FB2", "#577D8B", "#285366"),
    ("#F6B788", "#FFEBD5", "#C68F80", "#935C69", "#593B53"),
    ("#B1DACD", "#F7F4CD", "#8ABDAB", "#578D80", "#285857"),
    ("#B5B7E3", "#FFE2E1", "#ABA0BC", "#776F99", "#443D6A"),
]


@lru_cache(maxsize=128)
def font(path, size):
    return ImageFont.truetype(path, size)


def scene(rng):
    sky, light, *hills = rng.choice(PALETTES)
    im = ImageOps.colorize(Image.linear_gradient("L").resize((310, 155)), sky, light)
    pen = ImageDraw.Draw(im)
    x, y, radius = rng.randint(12, 298), rng.randint(12, 78), rng.randint(11, 35)
    pen.ellipse((x-radius, y-radius, x+radius, y+radius), fill=light)
    for i, fill in enumerate(hills):
        phase, scale = rng.uniform(0, 6), rng.uniform(21, 65)
        base = rng.randint(65, 90) + 26 * i
        line = [(x, int(base + 16 * math.sin(x / scale + phase)
                        + 7 * math.cos(x / 16 - phase))) for x in range(311)]
        pen.polygon(line + [(310, 155), (0, 155)], fill=fill)
        for _ in range(rng.randint(4, 22)):
            x, y = rng.choice(line)
            size = rng.randint(5, 19)
            pen.polygon([(x-4, y+2), (x+4, y+2), (x, y-size)], fill=fill)
    return im


def exercise(seed):
    rng = random.Random(seed)
    im = scene(rng)
    letters = rng.sample(WORDS, 5)
    prompts = rng.sample(letters, 3)
    # Five separate cells keep the printed characters fully visible.
    cells = rng.sample([(x, y) for x in (52, 155, 258) for y in (39, 116)], 5)
    for letter, (x, y) in zip(letters, cells):
        glyph = Image.new("RGBA", (64, 64))
        face = font(rng.choice(FONTS), rng.randint(27, 36))
        ink = rng.choice(("#222D46", "#933056", "#234D3E", "#55367F", "#873717"))
        ImageDraw.Draw(glyph).text((32, 32), letter, font=face, anchor="mm",
                                   fill=ink, stroke_width=1, stroke_fill="#FFFCED")
        glyph = glyph.rotate(rng.randint(-20, 20), resample=Image.BICUBIC)
        im.paste(glyph, (x-32+rng.randint(-17, 17), y-32+rng.randint(-6, 6)), glyph)
    buf = io.BytesIO()
    im.convert("RGBA").save(buf, format="PNG")
    return {"status": 1, "data": {"captchaType": "clickWord", "wordList": prompts,
            "originalImageBase64": base64.b64encode(buf.getvalue()).decode("ascii")}}


class LocalExercises(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_POST(self):
        if self.path != "/exercise" or self.headers.get("Content-Length") != "0":
            self.send_error(400)
            return
        body = json.dumps(exercise(self.server.next_seed)).encode("ascii")
        self.server.next_seed += 1
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def generate(count, start, dest):
    if not FONTS:
        raise RuntimeError("A Chinese font is required. Set FONTS to a local font path.")
    dest.mkdir(parents=True, exist_ok=True)
    with HTTPServer(("127.0.0.1", 0), LocalExercises) as server:
        server.next_seed = start
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        client = http.client.HTTPConnection(*server.server_address, timeout=10)
        try:
            with (dest / "labels.jsonl").open("x", encoding="utf-8") as labels:
                for i in range(start, start + count):
                    client.request("POST", "/exercise", body=b"")
                    response = client.getresponse()
                    if response.status != 200:
                        raise RuntimeError(f"Local mock error {response.status}")
                    raw, row = decode_sample(json.loads(response.read()))
                    row.update(source="synthetic", seed=i, file=f"practice_{i:06d}.png")
                    with (dest / row["file"]).open("xb") as out:
                        out.write(raw)
                    labels.write(json.dumps(row, ensure_ascii=False) + "\n")
        finally:
            client.close()
            server.shutdown()
            thread.join()
    export_csv(dest)
    print(f"Generated {count} synthetic images in {dest}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=2000)
    parser.add_argument("--start", type=int, default=1)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.count < 1 or args.start < 1:
        parser.error("count and start must both be positive")
    dest = args.out or ROOT / "captchas/clickword" / f"synthetic_{args.start:06d}"
    generate(args.count, args.start, dest)
