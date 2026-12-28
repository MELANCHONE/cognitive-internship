"""对多个成员的多张样本做余弦匹配。所有分数都按成员聚合后再比较。"""

from collections.abc import Mapping
from numbers import Real

import numpy as np

# OpenCV SFace 教程的 LFW 起点。组内采集后请用独立验证集标定。
DEFAULT_THRESHOLD = 0.363
DEFAULT_MARGIN = 0.03
DIMENSION = 128


def _unit_rows(data):
    rows = np.asarray(data)
    if rows.ndim == 1:
        rows = rows[None, :]
    if (rows.ndim != 2 or rows.shape[1] != DIMENSION or not len(rows)
            or rows.dtype.kind not in "iuf"):
        raise ValueError("需要一行或多行 128 维数值向量")
    rows = rows.astype(np.float64, copy=False)
    if not np.isfinite(rows).all():
        raise ValueError("特征包含非有限值")
    # 先缩放可避免外部传入极大或极小的非零浮点向量时范数溢出。
    scale = np.max(np.abs(rows), axis=1, keepdims=True)
    if np.any(scale == 0):
        raise ValueError("特征不能为零向量")
    rows = rows / scale
    return rows / np.linalg.norm(rows, axis=1, keepdims=True)


def _result(status, message, *, member_id=None, similarity=None, gap=None):
    return dict(success=status == "matched", status=status, message=message,
                member_id=member_id, similarity=similarity, gap=gap)


def match_feature(feature, face_database, *, threshold=DEFAULT_THRESHOLD,
                  margin=DEFAULT_MARGIN):
    """将一条特征与 {字符串成员编号: 单条特征或特征列表} 匹配。"""
    for value in (threshold, margin):
        if isinstance(value, bool) or not isinstance(value, Real) or not 0 <= value <= 1:
            return _result("invalid_config", "阈值和最小分差应为 0 至 1 之间的数。")
    try:
        query = _unit_rows(feature)
        if len(query) != 1:
            raise ValueError
    except (TypeError, ValueError, OverflowError):
        return _result("invalid_feature", "请传入单张人脸的 128 维有效特征。")

    if not isinstance(face_database, Mapping):
        return _result("invalid_database", "成员库应为编号到特征的映射。")
    if not face_database:
        return _result("empty_database", "尚未录入成员，请先录入人脸。")

    scores = []
    for member_id, samples in face_database.items():
        if not isinstance(member_id, str) or not member_id.strip() or member_id != member_id.strip():
            return _result("invalid_database", "成员编号应为非空字符串，首尾不能有空格。")
        try:
            templates = _unit_rows(samples)
        except (TypeError, ValueError, OverflowError):
            return _result("invalid_database", "成员库中存在无效特征，请检查样本。")
        best = float(np.clip(np.max(templates @ query[0]), -1, 1))
        scores.append((best, member_id))

    scores.sort(reverse=True)
    score, winner = scores[0]
    gap = score - scores[1][0] if len(scores) > 1 else None
    if score < threshold:
        return _result("unknown", "非组内成员", similarity=score, gap=gap)
    if gap is not None and (gap <= 1e-12 or gap < margin):
        return _result("ambiguous", "两名成员得分过近，请换一张清晰正脸。", similarity=score, gap=gap)
    return _result("matched", "识别成功", member_id=winner, similarity=score, gap=gap)
