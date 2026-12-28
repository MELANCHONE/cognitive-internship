"""检查团队约定的 NPZ 模板格式，供登记和数据完整性检查复用。

这里只验证数组结构与数值，不执行特征提取，也不评估识别准确率。
"""

from pathlib import Path
from zipfile import BadZipFile

import numpy as np


def validate_template_file(path: str | Path, modality: str) -> None:
    """模板有效时正常返回 None；格式或文件错误时抛出 ValueError。

    人脸：一维 float32 embedding，L2 范数接近 1。
    指纹：N×2 float32 坐标，与 N×32 uint8 ORB 描述子逐行对应。
    实际模型维数和样本质量仍由算法负责人保证。
    """
    if modality not in {"face", "fingerprint"}:
        raise ValueError("模板类型仅支持 face 或 fingerprint。")
    try:
        # 模板只使用普通数组，不允许通过 pickle 加载 Python 对象。
        with np.load(path, allow_pickle=False) as arrays:
            if modality == "face":
                if "embedding" not in arrays:
                    raise ValueError("人脸模板缺少 embedding。")
                vector = arrays["embedding"]
                if (vector.dtype != np.float32 or vector.ndim != 1 or not vector.size
                        or not np.isfinite(vector).all()):
                    raise ValueError("embedding 必须是非空、有限值的一维 float32 数组。")
                # 允许归一化计算带来的微小浮点误差。
                if not np.isclose(np.linalg.norm(vector), 1.0, rtol=1e-3, atol=1e-5):
                    raise ValueError("人脸特征必须先完成 L2 归一化。")
            else:
                if not {"points", "descriptors"}.issubset(arrays.files):
                    raise ValueError("指纹模板缺少 points 或 descriptors。")
                points, descriptors = arrays["points"], arrays["descriptors"]
                if (points.dtype != np.float32 or points.ndim != 2 or points.shape[1] != 2
                        or not len(points) or not np.isfinite(points).all()):
                    raise ValueError("points 必须是非空、有限值的 N×2 float32 数组。")
                # ORB 每个特征点对应 32 字节描述子，两组数据不能错行或缺行。
                if descriptors.dtype != np.uint8 or descriptors.shape != (len(points), 32):
                    raise ValueError("descriptors 必须是与特征点一一对应的 N×32 uint8 数组。")
    except (OSError, EOFError, BadZipFile, TypeError) as error:
        raise ValueError(f"无法读取 NPZ 模板：{path}") from error
