"""Image-only ORB fingerprint course prototype; no GUI or hardware imports."""

from __future__ import annotations

from dataclasses import dataclass
import math
import os
from pathlib import Path
from uuid import uuid4
from zipfile import BadZipFile

import cv2
import numpy as np

import config
from contracts import (EnrollmentResult, GalleryEmptyError, InvalidImageError,
                       RecognitionError, RecognitionResult, StorageError)
from image_utils import read_bgr, write_image
import member_store
from template_utils import validate_template_file


@dataclass
class Features:
    image: np.ndarray
    points: np.ndarray
    descriptors: np.ndarray


@dataclass
class Comparison:
    matches: list
    inliers: np.ndarray
    score: float | None
    accepted: bool
    reason: str


def _signature() -> dict:
    """All settings affecting coordinates/descriptors, excluding match limits."""
    settings = config.FINGERPRINT
    return {key: settings[key] for key in (
        "preprocess_version", "max_dimension", "border", "clahe_clip", "clahe_grid", "orb")}


def extract_features(image_path: str | Path) -> Features:
    """Extract matched coordinates and descriptors from one processed image."""
    settings = config.FINGERPRINT
    image = read_bgr(image_path)
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    height, width = gray.shape
    if min(height, width) < settings["min_dimension"]:
        raise InvalidImageError("指纹图片尺寸过小，请重新采集。")
    if max(height, width) > settings["max_dimension"]:
        factor = settings["max_dimension"] / max(height, width)
        gray = cv2.resize(gray, (round(width * factor), round(height * factor)), interpolation=cv2.INTER_AREA)
    border = settings["border"]
    interior = gray[border:-border, border:-border] if border else gray
    if interior.size == 0:
        raise InvalidImageError("指纹图片有效区域过小。")
    contrast = float(np.percentile(interior, 95) - np.percentile(interior, 5))
    sharpness = float(cv2.Laplacian(interior, cv2.CV_32F).var())
    if contrast < settings["min_contrast"] or sharpness < settings["min_sharpness"]:
        raise InvalidImageError("指纹对比度或清晰度不足，请重新采集。")
    grid = settings["clahe_grid"]
    enhanced = cv2.createCLAHE(clipLimit=settings["clahe_clip"], tileGridSize=(grid, grid)).apply(gray)
    mask = np.zeros_like(enhanced)
    if border:
        mask[border:-border, border:-border] = 255
    else:
        mask[:] = 255
    try:
        keypoints, descriptors = cv2.ORB_create(**settings["orb"]).detectAndCompute(enhanced, mask)
    except cv2.error as error:
        raise RecognitionError("ORB 初始化或特征提取失败，请检查指纹配置。") from error
    if descriptors is None or len(keypoints) < settings["min_features"]:
        raise InvalidImageError("有效指纹特征不足，请完整、平稳地放置手指后重新采集。")
    return Features(enhanced, np.asarray([point.pt for point in keypoints], dtype=np.float32), descriptors)


def _filtered_matches(first: np.ndarray, second: np.ndarray) -> dict:
    settings = config.FINGERPRINT
    pairs = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(first, second, k=2)
    return {pair[0].queryIdx: pair[0] for pair in pairs if len(pair) == 2
            and pair[0].distance <= settings["max_hamming"]
            and pair[0].distance < settings["ratio_test"] * pair[1].distance}


def _coverage(points: np.ndarray, shape: tuple) -> float:
    if len(points) < 3:
        return 0.0
    return float(cv2.contourArea(cv2.convexHull(points))) / (shape[0] * shape[1])


def compare_features(query: Features, template: Features) -> Comparison:
    """Mutual ratio matches followed by a non-reflecting similarity transform."""
    settings = config.FINGERPRINT
    forward = _filtered_matches(query.descriptors, template.descriptors)
    reverse = _filtered_matches(template.descriptors, query.descriptors)
    matches = sorted((match for index, match in forward.items()
                      if match.trainIdx in reverse and reverse[match.trainIdx].trainIdx == index),
                     key=lambda match: match.distance)
    count = len(matches)
    mask = np.zeros(count, dtype=bool)
    if count < 3:
        return Comparison(matches, mask, None if count == 0 else 0.0, False, "有效匹配点不足")
    source = query.points[[match.queryIdx for match in matches]]
    target = template.points[[match.trainIdx for match in matches]]
    matrix, raw_mask = cv2.estimateAffinePartial2D(
        source, target, method=cv2.RANSAC, ransacReprojThreshold=settings["ransac_threshold"],
        maxIters=3000, confidence=0.995, refineIters=10)
    if matrix is None or raw_mask is None or not np.isfinite(matrix).all():
        return Comparison(matches, mask, 0.0, False, "几何变换估计失败")
    mask = raw_mask.ravel().astype(bool)
    inliers = int(mask.sum())
    score = float(inliers / count)
    if count < settings["min_matches"] or inliers < settings["min_inliers"]:
        return Comparison(matches, mask, score, False, "有效匹配数或内点数不足")
    if score < settings["min_inlier_ratio"]:
        return Comparison(matches, mask, score, False, "几何内点比例不足")
    scale = float(math.hypot(matrix[0, 0], matrix[1, 0]))
    rotation = abs(math.degrees(math.atan2(matrix[1, 0], matrix[0, 0])))
    if not settings["min_scale"] <= scale <= settings["max_scale"] or rotation > settings["max_rotation_degrees"]:
        return Comparison(matches, mask, score, False, "几何变换超出允许范围")
    if min(_coverage(source[mask], query.image.shape), _coverage(target[mask], template.image.shape)) < settings["min_coverage"]:
        return Comparison(matches, mask, score, False, "匹配点覆盖范围不足")
    return Comparison(matches, mask, score, True, "通过匹配条件")


def enroll(member_id: str, image_paths: list[str | Path]) -> EnrollmentResult:
    if member_store.get_member(member_id) is None:
        raise ValueError("成员不存在，请先创建成员。")
    if not isinstance(image_paths, list) or not image_paths:
        raise ValueError("请提供非空图片路径列表。")
    if any(not isinstance(path, (str, Path)) for path in image_paths):
        raise ValueError("图片列表中的元素必须是路径字符串或 Path。")
    saved = 0
    rejected = []
    for image_path in image_paths:
        try:
            features = extract_features(image_path)
        except InvalidImageError as error:
            rejected.append({"path": str(image_path), "reason": str(error)})
            continue
        # Reuse an already archived source; otherwise preserve it before indexing.
        source = Path(image_path).resolve()
        directory = (config.DATA_DIR / "enrollment" / member_id / "fingerprint").resolve()
        if not source.is_relative_to(directory):
            source = member_store.archive_source_image(member_id, "fingerprint", source)
        template = member_store.new_template_path(member_id, "fingerprint")
        temporary = template.with_suffix(".tmp")
        try:
            with temporary.open("xb") as stream:
                np.savez_compressed(stream, points=features.points, descriptors=features.descriptors,
                                    image=features.image)
            os.replace(temporary, template)
            member_store.add_template(member_id, "fingerprint", template, source, {
                "preprocess_version": config.FINGERPRINT["preprocess_version"],
                "image_shape": list(features.image.shape),
                "orb_params": dict(config.FINGERPRINT["orb"]),
                "preprocess_signature": _signature(),
            })
        except Exception as error:
            # No index was committed: remove only the two new feature files.
            try:
                temporary.unlink(missing_ok=True)
                template.unlink(missing_ok=True)
            except OSError as cleanup_error:
                raise StorageError("模板登记失败且临时特征清理失败，请检查存储。") from cleanup_error
            if isinstance(error, (OSError, ValueError)):
                raise StorageError("指纹模板写入或索引登记失败。") from error
            raise
        saved += 1
    return {"member_id": member_id, "modality": "fingerprint", "saved_count": saved,
            "rejected": rejected, "message": f"成功登记 {saved} 张，拒绝 {len(rejected)} 张。"}


def _load_template(record: dict) -> Features:
    path = Path(record["template_path"])
    metadata = record["metadata"]
    if metadata.get("preprocess_signature") != _signature():
        raise StorageError(f"模板 {record['template_id']} 的预处理版本或参数不兼容，请重新登记。")
    try:
        validate_template_file(path, "fingerprint")
        with np.load(path, allow_pickle=False) as data:
            points, descriptors, image = data["points"], data["descriptors"], data["image"]
        if (image.dtype != np.uint8 or image.ndim != 2 or not image.size
                or list(image.shape) != metadata.get("image_shape")
                or len(points) < config.FINGERPRINT["min_features"]
                or (points < 0).any() or (points[:, 0] >= image.shape[1]).any()
                or (points[:, 1] >= image.shape[0]).any()):
            raise ValueError("模板图像尺寸或特征点范围异常")
    except (OSError, ValueError, KeyError, EOFError, BadZipFile) as error:
        raise StorageError(f"指纹模板损坏或无法读取：{path}") from error
    return Features(image, points, descriptors)


def _visualize(query: Features, template: Features, comparison: Comparison) -> str:
    def keypoints(points):
        return [cv2.KeyPoint(float(x), float(y), 7) for x, y in points]
    # Draw only actual geometrically consistent correspondences, with counts.
    image = cv2.drawMatches(query.image, keypoints(query.points), template.image,
                            keypoints(template.points), comparison.matches[:100], None,
                            matchColor=(0, 200, 0), singlePointColor=(100, 100, 100),
                            matchesMask=comparison.inliers[:100].astype(int).tolist(),
                            flags=cv2.DrawMatchesFlags_NOT_DRAW_SINGLE_POINTS)
    score = "N/A" if comparison.score is None else f"{comparison.score:.3f}"
    label = f"query | template   matches={len(comparison.matches)} inliers={int(comparison.inliers.sum())} ratio={score}"
    image = cv2.copyMakeBorder(image, 36, 0, 0, 0, cv2.BORDER_CONSTANT, value=(30, 30, 30))
    cv2.putText(image, label, (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (255, 255, 255), 1, cv2.LINE_AA)
    return str(write_image(config.DATA_DIR / "outputs" / f"fingerprint_{uuid4().hex}.png", image))


def _result(status: str, message: str, score: float | None = None,
            member: dict | None = None, visualization: str | None = None) -> RecognitionResult:
    return {"status": status, "member_id": member["member_id"] if member else None,
            "name": member["name"] if member else None, "score": score,
            "metric": "inlier_ratio" if score is not None else None,
            "message": message, "visualization_path": visualization}


def identify(image_path: str | Path) -> RecognitionResult:
    records = member_store.list_templates("fingerprint")
    if not records:
        raise GalleryEmptyError("尚未登记指纹模板，请先登记成员指纹。")
    # Validate every indexed template; never turn storage failures into unknown.
    templates = [(record, _load_template(record)) for record in records]
    try:
        query = extract_features(image_path)
    except InvalidImageError as error:
        return _result("invalid", str(error))
    by_member = {}
    best_any = None
    for record, features in templates:
        comparison = compare_features(query, features)
        item = (record, features, comparison)
        # Rejected few-point matches must not outrank an eligible member.
        if best_any is None or _rank(comparison) > _rank(best_any[2]):
            best_any = item
        if comparison.accepted:
            previous = by_member.get(record["member_id"])
            if previous is None or _rank(comparison) > _rank(previous[2]):
                by_member[record["member_id"]] = item
    candidates = sorted(by_member.values(), key=lambda item: _rank(item[2]), reverse=True)
    selected = candidates[0] if candidates else best_any
    record, features, comparison = selected
    visualization = _visualize(query, features, comparison)
    if not candidates:
        return _result("unknown", f"未匹配到组内成员：{comparison.reason}。", comparison.score,
                       visualization=visualization)
    if len(candidates) > 1 and comparison.score - candidates[1][2].score <= config.FINGERPRINT["min_member_margin"]:
        return _result("unknown", "候选成员无法明确区分，请重新采集。", comparison.score,
                       visualization=visualization)
    # Read live member details; no persistent algorithm-side identity cache.
    member = member_store.get_member(record["member_id"])
    if member is None:
        raise StorageError("识别过程中成员资料发生变化，请重试。")
    return _result("matched", "识别成功", comparison.score, member, visualization)


def _rank(comparison: Comparison) -> tuple:
    return (comparison.score if comparison.score is not None else -1.0,
            int(comparison.inliers.sum()), len(comparison.matches))
