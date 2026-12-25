"""AJ-Captcha clickWord（文字点选）识别与 pointJson 加密。

流程与 ``tools/clickword_pointjson.py`` 保持一致：

1. ddddocr 检测模型得到所有文字框（原图像素坐标）；
2. 每个框裁剪后按默认模型识别，按 ``wordList`` 顺序做文本相似度匹配；
3. 文本匹配不完整时，按旋转角度补识别；仍有未命中的字，再用字形概率配对；
4. 按 ``wordList`` 顺序取文字框中心坐标；
5. 坐标数组用 ``secretKey`` 做 AES-ECB/PKCS7 加密并 Base64，得到 ``pointJson``。

本模块只负责算法，不负责网络请求；HTTP 接口见
``XdtyApi.get_clickword_captcha`` / ``check_clickword_captcha``。
"""

import base64
import io
import json
import logging
from difflib import SequenceMatcher
from itertools import permutations
from typing import Any, Dict, List, Optional, Sequence, Tuple

from PIL import Image

logger = logging.getLogger(__name__)

ROTATIONS = (-24, -16, -8, 0, 8, 16, 24)
FALLBACK_ANGLES = (-8, 8, -16, 16, -24, 24)
PAD = 6


class ClickWordError(Exception):
    """点选验证码识别失败或结果不可信。

    ``retryable`` 为 False 时表示重新取图重试不会改变结果（例如模型缺失、
    mock 模式、密钥格式错误），调用方应立即停止重试。
    """

    def __init__(self, message: str, *, retryable: bool = True):
        super().__init__(message)
        self.retryable = retryable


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
    """按检测框裁剪并补充边距，直接返回 RGB 图。"""
    left, top, right, bottom = box
    left, top = max(0, left - PAD), max(0, top - PAD)
    right, bottom = min(image.width, right + PAD), min(image.height, bottom + PAD)
    return image.crop((left, top, right, bottom)).convert("RGB")


def crop_variants(image: Image.Image, box, angles=ROTATIONS):
    """按检测框裁剪并生成多个旋转版本；0 度始终放在末尾。"""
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


def _glyph_probs(ocr, image_obj, words: Sequence[str]) -> Dict[str, float]:
    """目标字在该裁剪图上的最大字形概率，用于文本识别失败时兜底配对。"""
    probs: Dict[str, float] = {}
    try:
        dist = ocr.classification(image_obj, probability=True)
        charset, steps = dist["charsets"], dist["probability"]
        # ddddocr 对单时间步输出使用 np.squeeze，T=1 时概率会降成一维 [C]。
        if steps and isinstance(steps[0], (int, float)):
            steps = [steps]
        indexes: Dict[str, int] = {}
        for word in words:
            if word in charset and word not in indexes:
                indexes[word] = charset.index(word)
        for word, idx in indexes.items():
            probs[word] = max((float(step[idx]) for step in steps), default=0.0)
    except Exception as exc:
        logger.debug("字形概率计算失败: %s", type(exc).__name__)
    return probs


def match(words: Sequence[str], candidates: Sequence[Sequence[str]],
          glyph_prob: Sequence[Dict[str, float]]):
    """先按文本相似度精确配对，再用字形概率消化识别失败的字。

    文本阶段保持贪心；字形阶段在规模较小时穷举最优配对，避免两个目标字
    争抢同一个框。框数或待配字数较大时退回贪心，保证耗时可控。
    """
    text_scores = [
        [max((similarity(w, t) for t in texts), default=0.0) for texts in candidates]
        for w in words
    ]
    pairs: List[Tuple[int, int, float, str]] = []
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

    if pending:
        unused_boxes = [bi for bi in range(len(candidates)) if bi not in used_boxes]
        glyph_scores = {
            (wi, bi): glyph_prob[bi].get(words[wi], 0.0) + 0.001 * text_scores[wi][bi]
            for wi in pending for bi in unused_boxes
        }

        if len(pending) <= 6 and len(unused_boxes) <= 8 and len(unused_boxes) >= len(pending):
            best_total = None
            best_combo = None
            for combo in permutations(unused_boxes, len(pending)):
                total = sum(glyph_scores[(wi, bi)] for wi, bi in zip(pending, combo))
                if best_total is None or total > best_total:
                    best_total = total
                    best_combo = combo
            if best_combo is not None:
                for wi, bi in zip(pending, best_combo):
                    pairs.append((wi, bi, glyph_scores[(wi, bi)], "glyph"))
                pending = []
        else:
            # 框或字较多时不做排列穷举，沿用贪心降级。
            while pending:
                best = None
                for wi in pending:
                    for bi in unused_boxes:
                        score = glyph_scores[(wi, bi)]
                        if best is None or score > best[0]:
                            best = (score, wi, bi)
                if best is None:
                    break
                score, wi, bi = best
                unused_boxes.remove(bi)
                pending.remove(wi)
                pairs.append((wi, bi, score, "glyph"))

    pairs.sort(key=lambda item: item[0])
    return pairs, text_scores


def _pad_pkcs7(data: bytes) -> bytes:
    pad = 16 - len(data) % 16
    return data + bytes([pad]) * pad


def encrypt_point_json(points: Sequence[Dict[str, int]], secret_key: str) -> str:
    """AES-ECB/PKCS7 + Base64，与 AJ-Captcha 前端 CryptoJS 行为一致。"""
    if not isinstance(secret_key, str) or len(secret_key.encode("utf-8")) not in (16, 24, 32):
        raise ClickWordError(
            f"secretKey 长度应为 16/24/32 字节，当前 {len(str(secret_key).encode('utf-8'))}")
    plain = json.dumps(list(points), separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    padded = _pad_pkcs7(plain)
    key = secret_key.encode("utf-8")
    cipher = None

    # 与 tools/clickword_pointjson.py 一致，优先 pycryptodome；缺失或原生库
    # 无法加载时再退回 cryptography。加密结果两者相同。
    try:
        from Crypto.Cipher import AES as _AES
        cipher = _AES.new(key, _AES.MODE_ECB).encrypt(padded)
    except Exception:
        try:
            from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
            encryptor = Cipher(algorithms.AES(key), modes.ECB()).encryptor()
            cipher = encryptor.update(padded) + encryptor.finalize()
        except Exception as exc:
            raise ClickWordError("需要可用的 pycryptodome 或 cryptography 才能加密 pointJson") from exc

    return base64.b64encode(cipher).decode("ascii")


def _text_status(words, candidates, glyph_prob):
    pairs, _ = match(words, candidates, glyph_prob)
    text_pairs = [p for p in pairs if p[3] == "text"]
    return len(text_pairs) == len(words), {p[1] for p in text_pairs}


def solve_clickword_image(
    image_bytes: bytes,
    words: Sequence[str],
    detector,
    ocr,
    secret_key: Optional[str] = None,
    angles: Sequence[int] = FALLBACK_ANGLES,
) -> Dict[str, Any]:
    """识别一张点选图，返回坐标、匹配依据及其加密结果。

    ``detector`` / ``ocr`` 由调用方提供并复用，避免每次加载 ONNX 模型。
    识别结果不可避免会有误判，因此只有所有目标字都配对成功（且字形兜底的
    概率大于 0）时才返回；调用方应再通过 ``Captcha/check`` 服务端校验。
    """
    if not isinstance(words, (list, tuple)) or not words:
        raise ClickWordError("wordList 为空或格式不正确")
    normalized_words: List[str] = []
    for word in words:
        if not isinstance(word, str):
            raise ClickWordError("wordList 中存在非字符串项")
        word = word.strip()
        if not word:
            raise ClickWordError("wordList 中存在空白目标字")
        normalized_words.append(word)
    words = normalized_words
    if not image_bytes:
        raise ClickWordError("验证码图片为空")

    try:
        raw_boxes = detector.detection(image_bytes)
    except Exception as exc:
        raise ClickWordError(f"文字框检测失败: {type(exc).__name__}") from exc
    if not raw_boxes:
        raise ClickWordError("ddddocr 未检测到任何文字框")

    boxes: List[Tuple[int, int, int, int]] = []
    for box in raw_boxes:
        try:
            left, top, right, bottom = (int(v) for v in box)
        except (TypeError, ValueError):
            continue
        if right > left and bottom > top:
            boxes.append((left, top, right, bottom))
    if not boxes:
        raise ClickWordError("ddddocr 未检测到有效文字框")
    if len(boxes) < len(words):
        raise ClickWordError(
            f"检测到 {len(boxes)} 个文字框，少于目标字数 {len(words)}，无法完成点选")

    try:
        image = Image.open(io.BytesIO(image_bytes))
        image.load()
    except Exception as exc:
        raise ClickWordError(f"验证码图片无法解码: {type(exc).__name__}") from exc

    base_crops = [crop_box(image, box) for box in boxes]
    candidates: List[List[str]] = [[] for _ in boxes]
    glyph_prob: List[Dict[str, float]] = [{} for _ in boxes]

    # 第 1 轮：0 度原图裁剪。
    for bi in range(len(boxes)):
        text = _classify_clean(ocr, base_crops[bi])
        if text and text not in candidates[bi]:
            candidates[bi].append(text)

    done, matched_boxes = _text_status(words, candidates, glyph_prob)

    # 第 2 轮：按由小到大角度增量旋转，仅处理尚未命中的框，全部命中立即早停。
    if not done:
        for angle in angles:
            unmatched_boxes = [bi for bi in range(len(boxes)) if bi not in matched_boxes]
            if not unmatched_boxes:
                break
            rotated_crops = {
                bi: base_crops[bi].rotate(
                    angle, resample=Image.BICUBIC, expand=True, fillcolor=(255, 255, 255))
                for bi in unmatched_boxes
            }
            for bi in unmatched_boxes:
                if bi in matched_boxes:
                    continue
                text = _classify_clean(ocr, rotated_crops[bi])
                if text and text not in candidates[bi]:
                    candidates[bi].append(text)
            done, matched_boxes = _text_status(words, candidates, glyph_prob)
            if done:
                break

    # 第 3 轮：仅当全角度文本匹配后仍有未命中字时，才对剩余未命中框算字形概率。
    if not done:
        for bi in range(len(boxes)):
            if bi not in matched_boxes:
                glyph_prob[bi] = _glyph_probs(ocr, base_crops[bi], words)

    pairs, _ = match(words, candidates, glyph_prob)
    matched_indices = {wi for wi, _, _, _ in pairs}
    missing = [words[i] for i in range(len(words)) if i not in matched_indices]
    if missing or len(pairs) != len(words):
        raise ClickWordError(
            f"仅匹配到 {len(pairs)}/{len(words)} 个目标字，未匹配：{'、'.join(missing) or '存在重复项'}")

    weak = [words[wi] for wi, bi, _, method in pairs
            if method == "glyph" and glyph_prob[bi].get(words[wi], 0.0) <= 0]
    if weak:
        raise ClickWordError(f"字形概率为 0，无法确认位置：{'、'.join(weak)}")

    points = []
    for wi, bi, _, _ in pairs:
        left, top, right, bottom = boxes[bi]
        points.append({
            "x": int(round((left + right) / 2)),
            "y": int(round((top + bottom) / 2)),
        })

    result: Dict[str, Any] = {
        "wordList": list(words),
        "boxes": [list(box) for box in boxes],
        "recognized": candidates,
        "matched": [
            {"word": words[wi], "box": list(boxes[bi]),
             "score": round(score, 4), "method": method}
            for wi, bi, score, method in pairs
        ],
        "points": points,
        "pointJsonPlain": json.dumps(points, separators=(",", ":"), ensure_ascii=False),
    }
    if secret_key is not None:
        result["pointJson"] = encrypt_point_json(points, secret_key)
    else:
        result["pointJson"] = None
    return result
