"""输入和输出约定见 docs/face_api.md。默认结果可 JSON 序列化。"""

import cv2

from .engine import annotate, decode_image, get_engine
from .matching import DEFAULT_MARGIN, DEFAULT_THRESHOLD, match_feature


def _error(status, message):
    return dict(success=False, status=status, message=message, feature=None,
                face_count=None, faces=[])


def extract_face_feature(image, *, return_images=False):
    """从含一张人脸的图片中提取 128 维单位向量。不会保存图像或特征。"""
    try:
        bgr = decode_image(image)
    except (OSError, ValueError, TypeError, BufferError, cv2.error):
        return _error("invalid_image", "无法读取图片，请检查路径、格式或文件内容。")
    try:
        engine = get_engine()
    except FileNotFoundError as exc:
        return _error("model_error", str(exc))
    except (OSError, ValueError, cv2.error) as exc:
        return _error("model_error", f"模型加载失败，请检查 ONNX 文件和 OpenCV 版本。{type(exc).__name__}")
    try:
        rows, aligned, feature = engine.analyze(bgr)
    except (ValueError, cv2.error):
        return _error("inference_error", "模型推理失败，请检查图片与模型版本。")

    if len(rows) == 0:
        result = _error("no_face", "未检测到人脸，请正对镜头并保证光线充足。")
    elif len(rows) > 1:
        result = _error("multiple_faces", "检测到多张人脸，请只保留一人。")
    else:
        result = dict(success=True, status="extracted", message="人脸特征提取成功", feature=feature)
    result["face_count"] = len(rows)
    result["faces"] = [
        dict(bbox=row[:4].tolist(), landmarks=row[4:14].reshape(5, 2).tolist(),
             score=float(row[14])) for row in rows
    ]
    if return_images:
        result.update(annotated=annotate(bgr, rows), aligned=aligned)
    return result


def recognize_face(image, face_database, *, threshold=DEFAULT_THRESHOLD,
                   margin=DEFAULT_MARGIN, return_images=False):
    """先提取特征再遍历成员库。仅在 matched 时返回编号，不返回待测特征。"""
    result = extract_face_feature(image, return_images=return_images)
    feature = result.pop("feature")
    if result["success"]:
        result.update(match_feature(feature, face_database, threshold=threshold, margin=margin))
    else:
        result.update(member_id=None, similarity=None, gap=None)
    return result
