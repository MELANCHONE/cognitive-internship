"""本地人脸实验。按顺序运行 enroll、validate、test。只用验证集选参数。"""
import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import config
import face
import integration
import member_store as store
from contracts import InvalidImageError, RecognitionError
from member_ids import IDS, NUMBERING_STANDARD

THRESHOLDS = (0.30, 0.35, 0.363, 0.40, 0.45, 0.50, 0.55, 0.60, 0.65, 0.70)
EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp", ".bmp")
OUT = config.DATA_DIR / "outputs" / "face"


def inputs(split):
    parent = config.DATA_DIR / "raw_faces" / split
    groups = IDS if split == "enrollment" else (*IDS, "unknown")
    if parent.is_dir():
        unexpected = sorted(p.name for p in parent.iterdir()
                            if p.is_dir() and p.name not in groups)
        if unexpected:
            raise ValueError(f"{split} 含非标准成员目录：{unexpected}；请使用三位指纹编号。")
    for label in groups:
        directory = parent / label
        if directory.is_dir():
            for path in sorted(directory.iterdir()):
                # 用完整文件名识别扩展名，以兼容名为 .jpg 的相机文件。
                if path.is_file() and path.name.lower().endswith(EXTENSIONS):
                    # 数据目录已与指纹编号一致，直接使用目录标签；unknown 保留。
                    yield label, path


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_split(split):
    known = {item["metadata"].get("source_sha256") for item in store.list_templates("face")}
    if split == "test":
        known.update(digest(p) for _, p in inputs("validation"))
    files = list(inputs(split))
    if not files:
        raise ValueError(f"{split} 目录没有可用的图片。")
    for _, path in files:
        sha = digest(path)
        if sha in known:
            raise ValueError(f"样本重复或跨集合使用，请核查 {path}")
        known.add(sha)
    return files


def write_csv(name, rows):
    if not rows:
        return
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / name).open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def write_json(path, value):
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    tmp.replace(path)


def enroll():
    store.init_db()
    files = list(inputs("enrollment"))
    if not files:
        raise ValueError("没有找到登记图片。")
    rows = []
    for mid in IDS:
        paths = [p for label, p in files if label == mid]
        if not paths:
            continue
        if store.get_member(mid) is None:
            store.create_member(mid, f"成员{mid}")
        result = integration.enroll("face", mid, paths)
        reasons = {item["path"]: item["reason"] for item in result["rejected"]}
        print(mid, result["message"])
        for path in paths:
            rows.append({"成员": "ID-" + mid, "图片": path.relative_to(config.DATA_DIR).as_posix(),
                         "登记结果": reasons.get(str(path), "已登记")})
    write_csv("enrollment.csv", rows)
    report = store.check_integrity()
    print(store.get_statistics())
    if not report["ok"]:
        raise ValueError(report["issues"])
    print("数据库与模板文件完整性检查通过。")


def signature():
    templates = sorted((r["member_id"], r["template_id"], digest(Path(r["template_path"])))
                       for r in store.list_templates("face"))
    return hashlib.sha256(json.dumps(templates).encode()).hexdigest()


def summarize(rows):
    counts = Counter(r["判定"] for r in rows)
    inside = counts["正确识别"] + counts["组内拒绝"] + counts["错认"]
    outside = counts["正确拒绝"] + counts["误接受"]
    return dict(total=len(rows), valid_member=inside, valid_unknown=outside,
                invalid=counts["无效输入"], correct=counts["正确识别"],
                rejected=counts["组内拒绝"], wrong=counts["错认"],
                false_accepts=counts["误接受"], true_rejects=counts["正确拒绝"],
                accuracy=counts["正确识别"] / inside if inside else None,
                far=counts["误接受"] / outside if outside else None,
                rejection_rate=counts["组内拒绝"] / inside if inside else None,
                wrong_rate=counts["错认"] / inside if inside else None)


def record(label, path, status, member, score, message, ms):
    if status == "invalid":
        verdict = "无效输入"
    elif label == "unknown":
        verdict = "误接受" if member else "正确拒绝"
    elif member is None:
        verdict = "组内拒绝"
    else:
        verdict = "正确识别" if member == label else "错认"
    return {"样本": path.relative_to(config.DATA_DIR).as_posix(), "实际": "ID-" + label,
            "状态": status, "预测": "ID-" + member if member else "", "相似度": score,
            "判定": verdict, "说明": message, "耗时毫秒": round(ms, 2) if ms is not None else ""}


def evaluate(files):
    rows = []
    for label, path in files:
        start = perf_counter()
        r = integration.identify("face", path)
        rows.append(record(label, path, r["status"], r["member_id"], r["score"],
                           r["message"], (perf_counter() - start) * 1000))
    return rows


def validate():
    files = check_split("validation")
    gallery, _ = face._gallery()
    prepared = []
    for label, path in files:
        try:
            vector = face._extract(path)
        except InvalidImageError:
            vector = None
        prepared.append((label, path, vector))
    curve = []
    for threshold in THRESHOLDS:
        rows = []
        for label, path, vector in prepared:
            if vector is None:
                rows.append(record(label, path, "invalid", None, None, "", None))
                continue
            m = face.match_feature(vector, gallery, threshold=threshold, margin=face.DEFAULT_MARGIN)
            rows.append(record(label, path, m["status"], m["member_id"], m["similarity"], "", None))
        stats = summarize(rows)
        if stats["accuracy"] is None or stats["far"] is None:
            raise ValueError("验证集需要组内及组外各至少一张有效照片，未写入参数。")
        curve.append(dict(threshold=threshold, **stats))
    # 两类样本数量不同，等权比较组内识别错误和组外误接受。并列优先沿用默认值。
    best = min(curve, key=lambda r: (1 - r["accuracy"] + r["far"], r["far"],
                                     abs(r["threshold"] - face.DEFAULT_THRESHOLD)))
    write_csv("thresholds.csv", curve)
    settings = dict(threshold=best["threshold"], margin=face.DEFAULT_MARGIN, source="validation",
                    member_id_standard=NUMBERING_STANDARD,
                    gallery=signature(), model=face.MODEL_INFO,
                    validation_hashes=sorted(digest(p) for _, p in files))
    write_json(config.DATA_DIR / "face_parameters.json", settings)
    rows = evaluate(files)
    if summarize(rows) != {k: v for k, v in best.items() if k != "threshold"}:
        raise RuntimeError("公共接口与验证计算结果不一致。")
    return rows


def test():
    path = config.DATA_DIR / "face_parameters.json"
    if not path.exists():
        raise ValueError("请先运行 validate，生成固定参数。")
    settings = json.loads(path.read_text(encoding="utf-8"))
    if (settings.get("gallery") != signature() or settings.get("model") != face.MODEL_INFO
            or settings.get("validation_hashes") != sorted(digest(p) for _, p in inputs("validation"))):
        raise ValueError("模板库、模型配置或验证集已变化，请先重新运行 validate。")
    return evaluate(check_split("test"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["enroll", "validate", "test"])
    stage = parser.parse_args().stage
    try:
        if stage == "enroll":
            enroll()
            return
        rows = validate() if stage == "validate" else test()
        threshold, margin = face.parameters()
        summary = dict(stage=stage, threshold=threshold, margin=margin, gallery=signature(),
                       mean_ms=round(sum(r["耗时毫秒"] for r in rows) / len(rows), 2),
                       **summarize(rows))
        write_csv(stage + ".csv", rows)
        write_json(OUT / (stage + ".json"), summary)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    except (ValueError, OSError, RecognitionError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
