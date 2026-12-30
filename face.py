"""人脸单路公共接口。业务调用由 integration 转发，特征和图片保存在本机。"""

import hashlib
import json
import math
from pathlib import Path
from zipfile import BadZipFile

import cv2
import numpy as np

import config
import member_store as store
from contracts import (EnrollmentResult, GalleryEmptyError, InvalidImageError,
                       ModelLoadError, RecognitionError, RecognitionResult, StorageError)
from face_core import (DEFAULT_MARGIN, DEFAULT_THRESHOLD, extract_face_feature,
                       match_feature, recognize_face)
from face_core.engine import DETECTION_SCORE, MAX_SIDE, RETRY_SIDES, SFACE, YUNET, get_engine
from image_utils import read_bgr
from template_utils import validate_template_file

_SIZES = "-".join(map(str, (MAX_SIDE, *RETRY_SIDES)))
MODEL_INFO = {"model": SFACE.name, "detector": YUNET.name, "dimension": 128,
              "preprocessing": f"yunet-{_SIZES}-{DETECTION_SCORE}-sface-align112-l2-v2"}
# v1 已成功登记的图片仍在首次检测时命中，对齐、特征提取和归一化都未改变。
_V1_INFO = {**MODEL_INFO, "preprocessing": "yunet-1280-0.85-sface-align112-l2-v1"}


def _engine():
    try:
        return get_engine()
    except (OSError, ValueError, cv2.error) as exc:
        raise ModelLoadError("请检查 YuNet 和 SFace 模型路径、文件及 OpenCV 版本。") from exc


def parameters():
    path = config.DATA_DIR / "face_parameters.json"
    if not path.exists():
        return DEFAULT_THRESHOLD, DEFAULT_MARGIN
    try:
        settings = json.loads(path.read_text(encoding="utf-8"))
        pair = settings["threshold"], settings["margin"]
        if not all(type(x) in (int, float) and math.isfinite(x) and 0 <= x <= 1 for x in pair):
            raise ValueError
        return pair
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise StorageError("无法读取有效的人脸参数 data/face_parameters.json。") from exc


def _extract(path):
    result = extract_face_feature(read_bgr(path))
    if result["status"] in {"model_error", "inference_error"}:
        raise RecognitionError(result["message"])
    if not result["success"]:
        raise InvalidImageError(result["message"])
    return np.asarray(result["feature"], dtype=np.float32)


def _save(member_id, path, vector, digest):
    template = store.new_template_path(member_id, "face")
    archived = None
    saved = False
    try:
        archived = store.archive_source_image(member_id, "face", path)
        np.savez_compressed(template, embedding=vector)
        store.add_template(member_id, "face", template, archived,
                           {**MODEL_INFO, "source_sha256": digest})
        saved = True
    except InvalidImageError:
        raise
    except (ValueError, OSError) as exc:
        raise StorageError("人脸模板写入或登记失败。") from exc
    finally:
        if not saved:
            # 两条路径均由本次调用分配，绝不清理用户上传的原图。
            try:
                template.unlink(missing_ok=True)
                if archived is not None and archived.resolve() != path.resolve():
                    archived.unlink(missing_ok=True)
            except OSError as exc:
                raise StorageError("未登记的文件清理失败，请检查存储权限。") from exc


def enroll(member_id: str, image_paths: list[str | Path]) -> EnrollmentResult:
    """按图片追加登记。相同文件只保存一次，系统故障直接上报。"""
    if store.get_member(member_id) is None:
        raise ValueError("请先创建成员。")
    if not isinstance(image_paths, list) or not image_paths or not all(
            isinstance(p, (str, Path)) for p in image_paths):
        raise ValueError("请提供非空图片路径列表。")
    _engine()
    seen = {t["metadata"].get("source_sha256") for t in store.list_templates("face")}
    saved, rejected = 0, []
    raw = config.DATA_DIR / "raw_faces"
    for source in image_paths:
        path = Path(source)
        try:
            if any(path.resolve().is_relative_to((raw / split).resolve())
                   for split in ("validation", "test")):
                raise InvalidImageError("验证集和测试集不能参与登记。")
            try:
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
            except OSError as exc:
                raise InvalidImageError("无法读取源图。") from exc
            if digest in seen:
                raise InvalidImageError("重复图片，已有模板。")
            vector = _extract(path)
            _save(member_id, path, vector, digest)
            seen.add(digest)
            saved += 1
        except InvalidImageError as exc:
            rejected.append({"path": str(source), "reason": str(exc)})
    return dict(member_id=member_id, modality="face", saved_count=saved, rejected=rejected,
                message=f"新增 {saved} 个模板，跳过 {len(rejected)} 张。")


def _gallery():
    templates = store.list_templates("face")
    if not templates:
        raise GalleryEmptyError("尚无人脸模板，请先登记。")
    gallery, names = {}, {}
    for record in templates:
        path = Path(record["template_path"])
        try:
            info = {key: record["metadata"].get(key) for key in MODEL_INFO}
            if info not in (MODEL_INFO, _V1_INFO):
                raise ValueError("模型或预处理版本不一致")
            validate_template_file(path, "face")
            with np.load(path, allow_pickle=False) as data:
                vector = data["embedding"]
            if vector.shape != (128,):
                raise ValueError("特征维数不一致")
        except (ValueError, TypeError, OSError, EOFError, BadZipFile, KeyError) as exc:
            raise StorageError(f"人脸模板 {record['template_id']} 无效，请检查文件或重新登记。") from exc
        member = record["member_id"]
        names[member] = record["name"]
        gallery.setdefault(member, []).append(vector)
    return gallery, names


def identify(image_path: str | Path) -> RecognitionResult:
    """实时读取索引和人员姓名。无效输入、拒识和系统异常分别处理。"""
    _engine()
    gallery, names = _gallery()
    threshold, margin = parameters()
    result = dict(status="invalid", member_id=None, name=None, score=None,
                  metric=None, message="", visualization_path=None)
    try:
        feature = _extract(image_path)
    except InvalidImageError as exc:
        result["message"] = str(exc)
        return result
    found = match_feature(feature, gallery, threshold=threshold, margin=margin)
    if found["status"] not in {"matched", "unknown", "ambiguous"}:
        raise RecognitionError(found["message"])
    member = found["member_id"]
    result.update(status="matched" if member else "unknown", member_id=member,
                  name=names.get(member), score=found["similarity"],
                  metric="cosine_similarity", message=found["message"])
    return result
