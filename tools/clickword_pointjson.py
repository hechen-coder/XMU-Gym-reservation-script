"""识别 clickWord 点选验证码并生成 AES-ECB 加密的 pointJson。

流程：
1. ddddocr 检测模型拿到所有文字框（原图像素坐标）；
2. 每个框裁剪后在若干旋转角度下用识别模型取候选字，与 wordList 做相似度匹配；
3. 按 wordList 顺序取每个字的框中心作为点击坐标；
4. 坐标拼成 [{"x":..,"y":..}, ...]，用 secretKey 做 AES-ECB/PKCS7 加密并 Base64。

用法示例：
    # 单张
    python tools/clickword_pointjson.py captchas/clickword/live/20261225_110742_095938.png \
        --secret-key brn4qryc2q722iit --debug out/clickword_debug.png

    # 整个目录批量跑，结果导出到 ans/
    python tools/clickword_pointjson.py --batch captchas/clickword/live \
        --out-dir captchas/clickword/ans --strict

模型：优先加载项目内 models/ddddocr（先跑 tools/prepare_ddddocr_models.py 复制），
缺失时自动回退 ddddocr 包内自带的 onnx；--package-models 可强制用包内模型。
"""

import argparse
import base64
import io
import json
import sys
from difflib import SequenceMatcher
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
LIVE_DIR = ROOT / "captchas" / "clickword" / "live"
CAPTURE_DIR = ROOT / "request" / "文字验证码调用"

ROTATIONS = (-24, -16, -8, 0, 8, 16, 24)
FALLBACK_ANGLES = (-8, 8, -16, 16, -24, 24)
PAD = 6
MODEL_DIR = ROOT / "models" / "ddddocr"
BASE_MODEL_FILES = ("common_det.onnx", "common_old.onnx")
BETA_MODEL_FILE = "common.onnx"
MODEL_FILES = ("common_det.onnx", "common.onnx", "common_old.onnx")
OCR_INTRA_THREADS = 2


def load_words(image_path: Path):
    """读取同名 JSON 里的 wordList（顺序即点击顺序）。"""
    meta = image_path.with_suffix(".json")
    if not meta.is_file():
        raise SystemExit(f"缺少同名字段文件：{meta}")
    data = json.loads(meta.read_text(encoding="utf-8"))
    words = data.get("wordList")
    if not isinstance(words, list) or not words:
        raise SystemExit(f"{meta.name} 中没有有效的 wordList")
    return words


def similarity(word: str, text: str) -> float:
    """单字与识别结果相似度；包含关系（如 仿 vs 方）视为命中。"""
    if not text:
        return 0.0
    if word == text:
        return 1.0
    if word in text or text in word:
        return 0.95
    best = SequenceMatcher(None, word, text).ratio()
    # 识别模型偶尔会把单字识别成多字，逐字对齐再取一次
    for ch in text:
        best = max(best, SequenceMatcher(None, word, ch).ratio())
    return best


def crop_box(image: Image.Image, box) -> Image.Image:
    """按检测框裁剪并补充边距，直接返回 PIL.Image，避免不必要的 PNG 编解码。"""
    left, top, right, bottom = box
    left, top = max(0, left - PAD), max(0, top - PAD)
    right, bottom = min(image.width, right + PAD), min(image.height, bottom + PAD)
    return image.crop((left, top, right, bottom)).convert("RGB")


def crop_variants(image: Image.Image, box, angles=ROTATIONS):
    """按检测框裁剪，补充边距并生成多个旋转版本；0 度始终放在末尾。"""
    crop = crop_box(image, box)
    ordered = [a for a in angles if a != 0] + [0]
    variants = []
    for angle in ordered:
        rotated = crop if angle == 0 else crop.rotate(
            angle, resample=Image.BICUBIC, expand=True, fillcolor=(255, 255, 255))
        variants.append(rotated)
    return variants


def _classify_clean(ocr, image_obj) -> str:
    try:
        text = ocr.classification(image_obj)
    except Exception:
        return ""
    return "".join(ch for ch in text if not ch.isspace())


def _glyph_probs(ocr, image_obj, words):
    probs = {}
    try:
        dist = ocr.classification(image_obj, probability=True)
        charset, steps = dist["charsets"], dist["probability"]
        for word in words:
            if word in charset:
                idx = charset.index(word)
                probs[word] = max((step[idx] for step in steps), default=0.0)
    except Exception:
        pass
    return probs


def recognize(image: Image.Image, ocr, boxes, words, angles=ROTATIONS, with_prob: bool = True):
    """每个框给出候选识别文本，以及每个目标字在该框上的最大字形概率。"""
    candidates, glyph_prob = [], []
    for box in boxes:
        payloads = crop_variants(image, box, angles)
        texts = []
        for payload in payloads:
            text = _classify_clean(ocr, payload)
            if text and text not in texts:
                texts.append(text)
        candidates.append(texts)

        # 概率输出不受 argmax 误判影响：直接看目标字在原图裁剪上的最大概率。
        # crop_variants 让 0 度固定在最后一个 payload，这里直接复用，避免重复裁剪。
        probs = _glyph_probs(ocr, payloads[-1], words) if with_prob else {}
        glyph_prob.append(probs)
    return candidates, glyph_prob


def match(words, candidates, glyph_prob):
    """两轮贪心：先按文本相似度精确配对，再用字形概率消化识别失败的字。"""
    text_scores = [[max((similarity(w, t) for t in texts), default=0.0) for texts in candidates]
                   for w in words]
    pairs = []
    used_boxes = set()
    pending = list(range(len(words)))
    while True:
        best = None
        for wi in pending:
            for bi in range(len(candidates)):
                if bi in used_boxes:
                    continue
                score = text_scores[wi][bi]
                if score >= 0.9 and (best is None or score > best[0]):
                    best = (score, wi, bi)
        if best is None:
            break
        score, wi, bi = best
        used_boxes.add(bi)
        pending.remove(wi)
        pairs.append((wi, bi, score, "text"))

    # 剩下的字靠“目标字字形概率”：哪个框更像这个字就点哪个
    while pending:
        best = None
        for wi in pending:
            for bi in range(len(candidates)):
                if bi in used_boxes:
                    continue
                score = glyph_prob[bi].get(words[wi], 0.0) + 0.001 * text_scores[wi][bi]
                if best is None or score > best[0]:
                    best = (score, wi, bi)
        if best is None:
            break
        score, wi, bi = best
        used_boxes.add(bi)
        pending.remove(wi)
        pairs.append((wi, bi, score, "glyph"))

    pairs.sort(key=lambda item: item[0])
    return pairs, text_scores


def encrypt_point_json(points, secret_key: str) -> str:
    """AES-ECB/PKCS7 + Base64，与 AJ-Captcha 前端 CryptoJS 行为一致。"""
    plain = json.dumps(points, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    key = secret_key.encode("utf-8")
    if len(key) not in (16, 24, 32):
        raise SystemExit(f"secretKey 长度应为 16/24/32 字节，当前 {len(key)}")

    cipher = None
    try:  # 首选 pycryptodome，环境里常见的轻量实现
        from Crypto.Cipher import AES as _AES
        cipher = _AES.new(key, _AES.MODE_ECB).encrypt(
            _pad_pkcs7(plain))
    except ImportError:
        try:
            from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
            encryptor = Cipher(algorithms.AES(key), modes.ECB()).encryptor()
            cipher = encryptor.update(_pad_pkcs7(plain)) + encryptor.finalize()
        except ImportError as exc:
            raise SystemExit("需要 pycryptodome 或可用的 cryptography 才能加密") from exc
    return base64.b64encode(cipher).decode("ascii")


def _pad_pkcs7(data: bytes) -> bytes:
    pad = 16 - len(data) % 16
    return data + bytes([pad]) * pad


def draw_debug(image: Image.Image, boxes, pairs, points, dest: Path):
    from PIL import ImageDraw

    canvas = image.convert("RGB").copy()
    draw = ImageDraw.Draw(canvas)
    box_by_index = {i: b for i, b in enumerate(boxes)}
    point_by_word = {wi: p for (wi, _, _, _), p in zip(pairs, points)}
    for order, (wi, bi, score, method) in enumerate(pairs, 1):
        box = box_by_index[bi]
        draw.rectangle(box, outline=(0, 200, 0), width=2)
        x, y = point_by_word[wi]["x"], point_by_word[wi]["y"]
        draw.ellipse((x - 5, y - 5, x + 5, y + 5), outline=(255, 0, 0), width=2)
        draw.text((box[0], max(0, box[1] - 12)), f"{order}", fill=(255, 0, 0))
    dest.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(dest)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("image", type=Path, nargs="?", default=None,
                        help="单张点选验证码 PNG（同名 .json 提供 wordList）")
    parser.add_argument("--batch", type=Path, default=None, metavar="DIR",
                        help="批量模式：处理该目录下所有 PNG")
    parser.add_argument("--out-dir", type=Path, default=None, metavar="DIR",
                        help="批量模式的结果目录（默认 <batch>/../ans）")
    parser.add_argument("--secret-key", default=None,
                        help="Captcha/get 返回的 secretKey；缺省时尝试从抓包读取")
    parser.add_argument("--capture", type=Path, default=CAPTURE_DIR,
                        help="抓包目录，用于缺省读取 secretKey")
    parser.add_argument("--debug", type=Path, default=None, help="输出标注图路径")
    parser.add_argument("--json-out", type=Path, default=None, help="输出结果 JSON 路径")
    parser.add_argument("--beta", action="store_true",
                        help="额外加载 beta 识别模型（对中文更稳，速度略慢）")
    parser.add_argument("--strict", action="store_true",
                        help="存在低置信度匹配时以非零码退出，避免误提交")
    parser.add_argument("--no-debug", action="store_true",
                        help="批量模式不生成标注图")
    parser.add_argument("--limit", type=int, default=None,
                        help="批量模式最多处理多少张（调试用）")
    parser.add_argument("--model-dir", type=Path, default=None,
                        help="本地模型目录；缺省用 models/ddddocr（存在时）")
    parser.add_argument("--package-models", action="store_true",
                        help="强制使用 ddddocr 包内自带的 onnx")
    args = parser.parse_args(argv)
    if args.image is None and args.batch is None:
        parser.error("请给出单张图片路径，或用 --batch 指定目录")
    if args.image is not None and args.batch is not None:
        parser.error("image 与 --batch 不能同时使用")
    return args


def secret_key_from_capture(folder: Path):
    path = folder / "[87] response_xdty.xmu.edu.cn_message.txt"
    if not path.is_file():
        return None
    raw = path.read_text(encoding="utf-8", errors="replace")
    marker = '{"status"'
    start = raw.find(marker)
    if start < 0:
        return None
    try:
        payload = json.loads(raw[start:])
    except json.JSONDecodeError:
        return None
    return (payload.get("data") or {}).get("secretKey")


def resolve(path: Path) -> Path:
    return path if path.is_absolute() else (ROOT / path)


def required_model_files(beta: bool):
    return BASE_MODEL_FILES + ((BETA_MODEL_FILE,) if beta else ())


def pick_model_dir(args):
    """优先用项目内 models/ddddocr，缺所需模型文件时回退到 ddddocr 包自带模型。"""
    if args.package_models:
        return None
    required = required_model_files(getattr(args, "beta", False))
    candidate = resolve(args.model_dir) if args.model_dir else MODEL_DIR
    if all((candidate / name).is_file() for name in required):
        return candidate
    if args.model_dir:
        raise SystemExit(f"{candidate} 缺少模型文件：{'、'.join(required)}")
    return None


def build_models(beta: bool, model_dir: Path = None):
    """检测器与识别模型的初始化较慢，批量模式复用一个实例。

    ddddocr 用 ``os.path.dirname(__file__)`` 定位内置 onnx，因此临时把模块的
    ``__file__`` 指到本地模型目录并在加载后恢复，避免影响同进程后续调用；
    同时为小图 OCR 模型限制 ONNX Runtime 线程数以降低 CPU 同步开销。
    """
    import ddddocr

    try:
        import onnxruntime as ort
    except ImportError:
        ort = None

    orig_file = ddddocr.__file__
    try:
        if model_dir is not None and Path(model_dir).is_dir():
            ddddocr.__file__ = str(Path(model_dir) / "__init__.py")
        detector = ddddocr.DdddOcr(det=True, show_ad=False)
        if ort is not None:
            orig_session = ort.InferenceSession

            def _ocr_session(path, sess_options=None, providers=None, **kwargs):
                opts = sess_options or ort.SessionOptions()
                opts.intra_op_num_threads = OCR_INTRA_THREADS
                opts.inter_op_num_threads = 1
                return orig_session(path, sess_options=opts, providers=providers, **kwargs)

            ort.InferenceSession = _ocr_session
            try:
                ocrs = [ddddocr.DdddOcr(show_ad=False)]
                if beta:
                    ocrs.append(ddddocr.DdddOcr(beta=True, show_ad=False))
            finally:
                ort.InferenceSession = orig_session
        else:
            ocrs = [ddddocr.DdddOcr(show_ad=False)]
            if beta:
                ocrs.append(ddddocr.DdddOcr(beta=True, show_ad=False))
    finally:
        ddddocr.__file__ = orig_file
    return detector, ocrs


def _collect(image, ocrs, boxes, words, angles):
    """跑一轮识别，返回每个框的候选文本与目标字字形概率。"""
    candidates = [[] for _ in boxes]
    glyph_prob = [{} for _ in boxes]
    for index, ocr in enumerate(ocrs):
        texts, probs = recognize(image, ocr, boxes, words, angles, with_prob=(index == 0))
        for i, box_texts in enumerate(texts):
            candidates[i].extend(t for t in box_texts if t not in candidates[i])
            if index == 0:
                glyph_prob[i] = probs[i]
    return candidates, glyph_prob


def solve_image(image_path: Path, models, secret_key=None, debug_path=None):
    """识别单张图片，返回结果字典；失败抛 SystemExit。"""
    detector, ocrs = models
    words = load_words(image_path)
    raw = image_path.read_bytes()
    boxes = detector.detection(raw)
    if not boxes:
        raise SystemExit("ddddocr 未检测到任何文字框")

    image = Image.open(io.BytesIO(raw))
    base_crops = [crop_box(image, box) for box in boxes]
    candidates = [[] for _ in boxes]
    glyph_prob = [{} for _ in boxes]

    def _text_status():
        pairs_now, _ = match(words, candidates, glyph_prob)
        text_pairs = [p for p in pairs_now if p[3] == "text"]
        matched_boxes = {p[1] for p in text_pairs}
        return len(text_pairs) == len(words), matched_boxes

    # 第 1 轮：0 度原图裁剪。先跑轻量的默认模型，全部命中即直接返回；
    # 若启用了 beta 且仍有未命中字，仅对未命中框补跑 beta。
    for index, ocr in enumerate(ocrs):
        if index == 0:
            target_boxes = range(len(boxes))
        else:
            done, matched_boxes = _text_status()
            if done:
                break
            target_boxes = [bi for bi in range(len(boxes)) if bi not in matched_boxes]
        for bi in target_boxes:
            text = _classify_clean(ocr, base_crops[bi])
            if text and text not in candidates[bi]:
                candidates[bi].append(text)

    done, matched_boxes = _text_status()

    # 第 2 轮：按由小到大角度增量旋转，仅处理尚未命中的框，全部命中立即早停。
    if not done:
        for angle in FALLBACK_ANGLES:
            unmatched_boxes = [bi for bi in range(len(boxes)) if bi not in matched_boxes]
            if not unmatched_boxes:
                break
            rotated_crops = {
                bi: base_crops[bi].rotate(
                    angle, resample=Image.BICUBIC, expand=True, fillcolor=(255, 255, 255))
                for bi in unmatched_boxes
            }
            for ocr in ocrs:
                for bi in unmatched_boxes:
                    if bi in matched_boxes:
                        continue
                    text = _classify_clean(ocr, rotated_crops[bi])
                    if text and text not in candidates[bi]:
                        candidates[bi].append(text)
                done, matched_boxes = _text_status()
                if done:
                    break
            if done:
                break

    # 第 3 轮：仅当全角度文本匹配后仍有未命中字时，才对剩余未命中框算字形概率。
    if not done:
        for bi in range(len(boxes)):
            if bi not in matched_boxes:
                glyph_prob[bi] = _glyph_probs(ocrs[0], base_crops[bi], words)

    pairs, _ = match(words, candidates, glyph_prob)
    points = []
    for wi, bi, _, _ in pairs:
        left, top, right, bottom = boxes[bi]
        points.append({"x": int(round((left + right) / 2)),
                       "y": int(round((top + bottom) / 2))})

    result = {
        "image": image_path.name,
        "width": image.width,
        "height": image.height,
        "wordList": words,
        "boxes": boxes,
        "recognized": candidates,
        "glyphProb": glyph_prob,
        "matched": [{"word": words[wi], "box": boxes[bi],
                     "score": round(score, 4), "method": method}
                    for wi, bi, score, method in pairs],
        "points": points,
        "pointJsonPlain": json.dumps(points, separators=(",", ":"), ensure_ascii=False),
    }

    if secret_key:
        result["secretKey"] = secret_key
        result["pointJson"] = encrypt_point_json(points, secret_key)
    else:
        result["pointJson"] = None
        result["note"] = "未提供 secretKey（--secret-key），仅输出明文坐标"

    if debug_path is not None:
        draw_debug(image, boxes, pairs, points, debug_path)
        result["debug"] = str(debug_path)

    weak = [m["word"] for m in result["matched"]
            if m["method"] == "glyph" and m["score"] <= 0]
    if weak:
        result["warnings"] = [f"字形概率为 0，点选位置可能不准：{'、'.join(weak)}"]
    return result


def dump_result(result, out_path: Path):
    out_path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    out_path.write_text(text + "\n", encoding="utf-8")


def run_single(args):
    image_path = resolve(args.image)
    if not image_path.is_file():
        raise SystemExit(f"找不到图片：{image_path}")

    secret_key = args.secret_key or secret_key_from_capture(resolve(args.capture))
    debug_path = resolve(args.debug) if args.debug else None
    model_dir = pick_model_dir(args)
    result = solve_image(image_path, build_models(args.beta, model_dir),
                         secret_key, debug_path)
    result["models"] = str(model_dir) if model_dir else "ddddocr 包内模型"

    if args.json_out:
        dump_result(result, resolve(args.json_out))
    print(json.dumps(result, ensure_ascii=False, indent=2))

    weak = result.get("warnings")
    if args.strict and weak:
        print(f"低置信度匹配：{weak[0]}", file=sys.stderr)
        return 2
    return 0


def run_batch(args):
    batch_dir = resolve(args.batch)
    if not batch_dir.is_dir():
        raise SystemExit(f"找不到目录：{batch_dir}")
    out_dir = resolve(args.out_dir) if args.out_dir else (batch_dir.parent / "ans")
    out_dir.mkdir(parents=True, exist_ok=True)

    images = sorted(batch_dir.glob("*.png"))
    if args.limit:
        images = images[:args.limit]
    if not images:
        raise SystemExit(f"{batch_dir} 中没有 PNG 图片")

    todo, skipped = [], []
    for image_path in images:
        if not image_path.with_suffix(".json").is_file():
            skipped.append(image_path.name)
        else:
            todo.append(image_path)
    if not todo:
        raise SystemExit(f"{batch_dir} 中没有带同名 JSON 的 PNG 图片")

    secret_key = args.secret_key or secret_key_from_capture(resolve(args.capture))
    model_dir = pick_model_dir(args)
    models = build_models(args.beta, model_dir)

    summary = {"imageDir": str(batch_dir), "outDir": str(out_dir),
               "models": str(model_dir) if model_dir else "ddddocr 包内模型",
               "secretKey": secret_key, "total": len(todo),
               "ok": 0, "failed": 0, "lowConfidence": 0,
               "skipped": skipped, "items": []}
    if skipped:
        print(f"[skip] 缺少同名 JSON，跳过 {len(skipped)} 张：{'、'.join(skipped)}")
    for image_path in todo:
        item = {"image": image_path.name}
        try:
            debug_path = None if args.no_debug else \
                out_dir / f"{image_path.stem}.debug.png"
            result = solve_image(image_path, models, secret_key, debug_path)
            dump_result(result, out_dir / f"{image_path.stem}.pointjson.json")
            item.update({
                "wordList": result["wordList"],
                "points": result["points"],
                "pointJson": result["pointJson"],
                "methods": [m["method"] for m in result["matched"]],
                "scores": [m["score"] for m in result["matched"]],
            })
            if result.get("warnings"):
                item["warnings"] = result["warnings"]
                summary["lowConfidence"] += 1
            summary["ok"] += 1
            print(f"[ok]   {image_path.name}  {result['points']}")
        except SystemExit as exc:
            item["error"] = str(exc)
            summary["failed"] += 1
            print(f"[fail] {image_path.name}  {exc}", file=sys.stderr)
        except Exception as exc:  # 单张失败不影响整批
            item["error"] = f"{type(exc).__name__}: {exc}"
            summary["failed"] += 1
            print(f"[fail] {image_path.name}  {item['error']}", file=sys.stderr)
        summary["items"].append(item)

    dump_result(summary, out_dir / "summary.json")
    print(f"\n共 {summary['total']} 张：成功 {summary['ok']}，失败 {summary['failed']}，"
          f"低置信度 {summary['lowConfidence']}，跳过 {len(skipped)}；结果目录 {out_dir}")
    if args.strict and (summary["failed"] or summary["lowConfidence"]):
        return 2
    return 0


def main(argv=None):
    args = parse_args(argv)
    return run_single(args) if args.image is not None else run_batch(args)


if __name__ == "__main__":
    sys.exit(main())
