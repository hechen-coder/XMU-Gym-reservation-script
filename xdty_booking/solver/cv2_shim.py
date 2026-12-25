"""为没有安装 OpenCV 的环境提供 ddddocr 检测模型所需的最小 cv2 接口。

发布包为了瘦身排除了 OpenCV，但 ddddocr 的 ``detection`` 仍然依赖
``cv2.imdecode`` 与 ``cv2.resize``。这里用 Pillow + numpy 补齐这两个函数，
语义对齐 OpenCV 的 BGR 图像格式，避免额外打包约 136 MB 的 OpenCV。
"""

import io

import numpy as np
from PIL import Image

IMREAD_COLOR = 1
IMREAD_GRAYSCALE = 0
IMREAD_UNCHANGED = -1
INTER_NEAREST = 0
INTER_LINEAR = 1


def imdecode(buffer, flags=IMREAD_COLOR):
    """等价于 cv2.imdecode，返回 OpenCV 习惯的 BGR/gray ndarray。"""
    try:
        data = bytes(buffer) if not isinstance(buffer, (bytes, bytearray)) else buffer
        image = Image.open(io.BytesIO(data))
        if flags == IMREAD_GRAYSCALE:
            return np.asarray(image.convert("L")).copy()
        if flags == IMREAD_UNCHANGED:
            if image.mode == "RGBA":
                # 只反转前三个通道：RGBA -> BGRA，Alpha 保持在最后。
                return np.ascontiguousarray(np.asarray(image)[:, :, [2, 1, 0, 3]])
            if image.mode == "RGB":
                return np.ascontiguousarray(np.asarray(image)[:, :, ::-1])
            if image.mode == "L":
                return np.asarray(image).copy()
        rgb = np.asarray(image.convert("RGB"))
        return np.ascontiguousarray(rgb[:, :, ::-1])
    except Exception:
        return None


def resize(image, dsize, interpolation=INTER_LINEAR, **_kwargs):
    """等价于 cv2.resize 在 dsize=(width, height) 下的常用行为。"""
    width, height = int(dsize[0]), int(dsize[1])
    if width <= 0 or height <= 0:
        raise ValueError("dsize 必须为正整数")
    arr = np.asarray(image)
    if arr.ndim not in (2, 3):
        raise ValueError("cv2_shim.resize 仅支持二维或三维图像")
    resample = Image.BILINEAR if interpolation == INTER_LINEAR else Image.NEAREST
    if arr.ndim == 2:
        resized = np.asarray(Image.fromarray(arr).resize((width, height), resample))
        return np.ascontiguousarray(resized)
    channels = arr.shape[2]
    if channels == 3:
        rgb = arr[:, :, ::-1]
        resized = np.asarray(Image.fromarray(rgb).resize((width, height), resample))
        return np.ascontiguousarray(resized[:, :, ::-1])
    if channels == 4:
        rgba = arr[:, :, [2, 1, 0, 3]]
        resized = np.asarray(Image.fromarray(rgba).resize((width, height), resample))
        return np.ascontiguousarray(resized[:, :, [2, 1, 0, 3]])
    raise ValueError("cv2_shim.resize 仅支持 1、3、4 通道图像")


def install(module):
    """把最小实现挂到已存在的 cv2 模块上。"""
    module.IMREAD_COLOR = IMREAD_COLOR
    module.IMREAD_GRAYSCALE = IMREAD_GRAYSCALE
    module.IMREAD_UNCHANGED = IMREAD_UNCHANGED
    module.INTER_NEAREST = INTER_NEAREST
    module.INTER_LINEAR = INTER_LINEAR
    module.imdecode = imdecode
    module.resize = resize
    return module
