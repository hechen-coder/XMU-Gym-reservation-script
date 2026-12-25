"""Extract clickWord PNGs and ordered prompts from saved HTTP responses, offline."""

import argparse
import base64
import csv
import hashlib
import io
import json
from pathlib import Path

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]

# 在线抓取与回放的 PNG/JSON 统一存放在这一目录；抓包批量提取(captured)
# 与合成训练集(synthetic_*)各自单独存放，避免线上数据与训练数据混放。
LIVE_DIR = ROOT / "captchas" / "clickword" / "live"


def export_csv(dest):
    """Write an Excel-friendly copy of the JSONL labels."""
    rows = [json.loads(line) for line in (dest / "labels.jsonl").read_text(
        encoding="utf-8").splitlines()]
    count = max((len(row["wordList"]) for row in rows), default=0)
    with (dest / "labels.csv").open("w", encoding="utf-8-sig", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(["file", "source", *[f"word{i+1}" for i in range(count)],
                         "width", "height", "sha256"])
        for row in rows:
            words = row["wordList"] + [""] * (count - len(row["wordList"]))
            writer.writerow([row["file"], row["source"], *words, row["width"],
                             row["height"], row["sha256"]])


def decode_sample(payload):
    """Keep only the image and display prompts. Never persist raw response fields."""
    if not isinstance(payload, dict) or payload.get("status") != 1:
        return None
    data = payload.get("data")
    if not isinstance(data, dict) or data.get("captchaType") != "clickWord":
        return None
    words = data.get("wordList")
    if not isinstance(words, list) or not words or not all(
        isinstance(w, str) and len(w) == 1 for w in words
    ):
        raise ValueError("Invalid wordList")
    encoded = data.get("originalImageBase64")
    if not isinstance(encoded, str):
        raise ValueError("Missing image")
    raw = base64.b64decode(encoded.split(",", 1)[-1], validate=True)
    with Image.open(io.BytesIO(raw)) as im:
        if im.format != "PNG":
            raise ValueError("Expected PNG")
        width, height = im.size
        im.verify()
    digest = hashlib.sha256(raw).hexdigest()
    return raw, dict(file=digest + ".png", wordList=words, width=width,
                     height=height, sha256=digest)


def export_captures(source, dest):
    if not source.is_dir():
        raise FileNotFoundError(source)
    dest.mkdir(parents=True, exist_ok=True)
    manifest = dest / "labels.jsonl"
    rows = {}
    if manifest.exists():
        for line in manifest.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            rows[(row["sha256"], tuple(row["wordList"]))] = row
    found = rejected = 0
    for path in sorted(source.rglob("*.txt")):
        if "response" not in path.name.lower():
            continue
        body = path.read_bytes().replace(b"\r\n", b"\n").split(b"\n\n", 1)[-1]
        if b"originalImageBase64" not in body:
            continue
        try:
            sample = decode_sample(json.loads(body))
        except (ValueError, OSError, SyntaxError, Image.DecompressionBombError):
            rejected += 1
            continue
        if sample is None:
            continue
        raw, row = sample
        found += 1
        row["source"] = "capture"
        (dest / row["file"]).write_bytes(raw)
        rows[(row["sha256"], tuple(row["wordList"]))] = row
    manifest.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n"
                                for row in rows.values()), encoding="utf-8")
    export_csv(dest)
    print(f"Matched {found}, rejected {rejected}, unique PNGs {len({k[0] for k in rows})}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, nargs="?", default=ROOT / "request")
    parser.add_argument("--out", type=Path, default=ROOT / "captchas/clickword/captured")
    args = parser.parse_args()
    export_captures(args.source, args.out)
