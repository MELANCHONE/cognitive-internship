"""公共图片读写：使用 OpenCV 编解码，支持 Windows 中文文件路径。"""

from pathlib import Path

import cv2
import numpy as np

from contracts import InvalidImageError, StorageError


def read_bgr(path: str | Path) -> np.ndarray:
    """读取图片，返回 H×W×3 的 BGR、uint8 数组。

    文件为空、无法读取或不是有效图片时抛出 InvalidImageError。
    """
    try:
        # 先由 NumPy 读取文件字节，再交给 OpenCV 解码，兼容中文路径。
        encoded = np.fromfile(Path(path), dtype=np.uint8)
        if not encoded.size:
            raise InvalidImageError("图片文件为空。")
        image = cv2.imdecode(encoded, cv2.IMREAD_COLOR)  # 灰度等输入也统一转为三通道 BGR。
    except (OSError, cv2.error) as error:
        raise InvalidImageError(f"无法读取图片：{path}") from error
    if image is None:
        raise InvalidImageError("文件无法解码为图片。")
    return image


def write_image(path: str | Path, image: np.ndarray) -> Path:
    """保存 uint8 灰度/彩色数组，自动创建目录并返回文件绝对路径。

    数组或后缀不符合约定时抛出 InvalidImageError，编码/写盘失败时
    抛出 StorageError。调用方负责提供文件名，已有同名文件会被覆盖。
    """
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
        # 后缀决定编码格式；Path.write_bytes 负责支持中文文件名的实际写入。
        success, encoded = cv2.imencode(path.suffix, image)
        if not success:
            raise StorageError("图片编码失败。")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(encoded.tobytes())
    except (OSError, cv2.error) as error:
        raise StorageError(f"图片保存失败：{path}") from error
    return path
