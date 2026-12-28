"""Validate the agreed NPZ structure, without performing recognition."""

from pathlib import Path
from zipfile import BadZipFile

import numpy as np


def validate_template_file(path: str | Path, modality: str) -> None:
    if modality not in {"face", "fingerprint"}:
        raise ValueError("模板类型仅支持 face 或 fingerprint。")
    try:
        with np.load(path, allow_pickle=False) as arrays:
            if modality == "face":
                if "embedding" not in arrays:
                    raise ValueError("人脸模板缺少 embedding。")
                vector = arrays["embedding"]
                if (vector.dtype != np.float32 or vector.ndim != 1 or not vector.size
                        or not np.isfinite(vector).all()):
                    raise ValueError("embedding 必须是非空、有限值的一维 float32 数组。")
                if not np.isclose(np.linalg.norm(vector), 1.0, rtol=1e-3, atol=1e-5):
                    raise ValueError("人脸特征必须先完成 L2 归一化。")
            else:
                if not {"points", "descriptors"}.issubset(arrays.files):
                    raise ValueError("指纹模板缺少 points 或 descriptors。")
                points, descriptors = arrays["points"], arrays["descriptors"]
                if (points.dtype != np.float32 or points.ndim != 2 or points.shape[1] != 2
                        or not len(points) or not np.isfinite(points).all()):
                    raise ValueError("points 必须是非空、有限值的 N×2 float32 数组。")
                if descriptors.dtype != np.uint8 or descriptors.shape != (len(points), 32):
                    raise ValueError("descriptors 必须是与特征点一一对应的 N×32 uint8 数组。")
    except (OSError, EOFError, BadZipFile, TypeError) as error:
        raise ValueError(f"无法读取 NPZ 模板：{path}") from error
