"""OpenCV image I/O, including Windows paths containing Chinese characters."""

from pathlib import Path

import cv2
import numpy as np

from contracts import InvalidImageError, StorageError


def read_bgr(path: str | Path) -> np.ndarray:
    try:
        encoded = np.fromfile(Path(path), dtype=np.uint8)
        if not encoded.size:
            raise InvalidImageError("图片文件为空。")
        image = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
    except (OSError, cv2.error) as error:
        raise InvalidImageError(f"无法读取图片：{path}") from error
    if image is None:
        raise InvalidImageError("文件无法解码为图片。")
    return image


def write_image(path: str | Path, image: np.ndarray) -> Path:
    path = Path(path).resolve()
    if not isinstance(image, np.ndarray) or image.dtype != np.uint8:
        raise InvalidImageError("图片必须是 uint8 类型的 NumPy 数组。")
    if image.size == 0 or not (
        image.ndim == 2 or (image.ndim == 3 and image.shape[2] in (1, 3, 4))
    ):
        raise InvalidImageError("图片必须是非空灰度图或有效的彩色图。")
    if path.suffix.lower() not in {".png", ".bmp", ".jpg", ".jpeg"}:
        raise InvalidImageError("仅支持保存 PNG、BMP 或 JPEG 图片。")
    try:
        success, encoded = cv2.imencode(path.suffix, image)
        if not success:
            raise StorageError("图片编码失败。")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(encoded.tobytes())
    except (OSError, cv2.error) as error:
        raise StorageError(f"图片保存失败：{path}") from error
    return path
