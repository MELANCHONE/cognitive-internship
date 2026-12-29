"""最新模块只读联调：在隔离副本比较指纹补采前后，并验证真实 GUI 与双输入。"""
import argparse
from collections import Counter, defaultdict
import copy
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import config
import face
from member_mapping import IDS, face_member_mapping
import integration
import member_store
from scripts import face_experiment
from scripts.verify_release_v1 import (combined_case, digest, fingerprint_samples,
    gui_checks, pixel_digest, prepared_snapshot, query, summarize)

SUPPLEMENT = "supplement_20261229_144916_7b3b"


def supplemental_samples(data, batch):
    """只接受该批次明确标注合格的补充登记图，拒绝查询用途、重复及标签错位。"""
    captures = (data / "captures").resolve()
    directory = (captures / batch).resolve()
    if directory.parent != captures or not directory.is_dir():
        raise ValueError("补采批次必须是 captures 下已有的直接子目录。")
    names = json.loads((data / "member_names.json").read_text(encoding="utf-8"))
    samples, ids, pixels = [], set(), set()
    for sidecar in sorted(directory.rglob("*.json")):
        item = json.loads(sidecar.read_text(encoding="utf-8"))
        image = sidecar.with_suffix(".png")
        relative = sidecar.relative_to(directory).parts
        mid = item.get("member_id")
        if (len(relative) != 4 or relative[0] not in IDS
                or relative[1] not in ("right_index", "right_thumb") or relative[2] != "enrollment"
                or mid != relative[0] or item.get("purpose") != "supplemental_enrollment"
                or item.get("quality_passed") is not True or item.get("quality_reasons") != []
                or item.get("name") != names.get(mid) or item.get("batch_id") != batch
                or not image.is_file() or item.get("sha256") != digest(image)):
            raise ValueError(f"补采样本的用途、质量记录、身份目录或摘要不一致：{sidecar.name}")
        sid = item.get("sample_id")
        pixel_hash = pixel_digest(image)
        if not isinstance(sid, str) or not sid or sid in ids or pixel_hash in pixels:
            raise ValueError("补采样本编号或像素内容重复。")
        ids.add(sid)
        pixels.add(pixel_hash)
        samples.append({**item, "path": image})
    groups = Counter((r["member_id"], r["path"].parent.parent.name) for r in samples)
    if len(samples) != 50 or groups != Counter({(mid, finger): 5 for mid in IDS
                                               for finger in ("right_index", "right_thumb")}):
        raise ValueError("本轮补采应为五人两根手指各五张，共50张。")
    return samples


def enroll_supplement(samples):
    added = 0
    for mid in IDS:
        existing = {pixel_digest(Path(r["source_image_path"]))
                    for r in member_store.list_templates("fingerprint", mid)}
        paths = [r["path"] for r in samples if r["member_id"] == mid and pixel_digest(r["path"]) not in existing]
        if paths:
            result = integration.enroll("fingerprint", mid, paths)
            if result["saved_count"] != len(paths) or result["rejected"]:
                raise AssertionError(f"补采登记未全部保存：{mid}")
            added += result["saved_count"]
    return added


def fingerprint_queries(source, samples, label):
    results = {}
    for purpose in ("development", "evaluation", "rotation_evaluation"):
        rows = []
        for item in (r for r in samples if r["purpose"] == purpose):
            rows.append({**query("fingerprint", item["path"], item["member_id"], source),
                         "sample_id": item["sample_id"]})
            if len(rows) % 10 == 0:
                print(label, purpose, len(rows), flush=True)
        results[purpose] = {"summary": summarize(rows), "results": rows}
    return results


def verify(report, batch):
    source = config.DATA_DIR.resolve()
    mapping = face_member_mapping()
    settings = json.loads((source / "face_parameters.json").read_text(encoding="utf-8"))
    assert member_store.check_integrity()["ok"]
    assert settings["gallery"] == face_experiment.signature() and settings["model"] == face.MODEL_INFO
    faces = {split: list(face_experiment.inputs(split)) for split in ("enrollment", "validation", "test")}
    assert settings["validation_hashes"] == sorted(digest(p) for _, p in faces["validation"])
    assert len({digest(p) for files in faces.values() for _, p in files}) == sum(map(len, faces.values()))
    paths = [source / name for name in ("members.db", "face_parameters.json", "member_names.json", "member_id_map.json")]
    for folder in ("raw_faces", "captures", "templates", "enrollment"):
        paths.extend(p for p in (source / folder).rglob("*") if p.is_file())
    before = {p: digest(p) for p in paths}
    ui_before = digest(ROOT / "app.py")
    samples = fingerprint_samples(source)
    supplement = supplemental_samples(source, batch)
    assert not ({r["sample_id"] for r in samples} & {r["sample_id"] for r in supplement})
    assert not ({pixel_digest(r["path"]) for r in samples} & {pixel_digest(r["path"]) for r in supplement})
    report.update(created_at=datetime.now(timezone.utc).isoformat(), member_mapping=mapping,
        face_parameters={"threshold": settings["threshold"], "margin": settings["margin"]},
        fingerprint_settings=copy.deepcopy(config.FINGERPRINT), supplement_batch=batch,
        supplement_samples=len(supplement), formal_statistics=member_store.get_statistics(),
        source_versions={branch: subprocess.check_output(["git", "rev-parse", "--short", "origin/" + branch],
            cwd=ROOT, text=True).strip() for branch in ("feature/face", "feature/fingerprint", "feature/ui")})
    with prepared_snapshot(source, mapping):
        report["before_statistics"] = member_store.get_statistics()
        report["fingerprint_before"] = fingerprint_queries(source, samples, "Before supplement")
        report["supplement_templates_added"] = enroll_supplement(supplement)
        report["after_statistics"] = member_store.get_statistics()
        assert report["supplement_templates_added"] == 50
        assert report["after_statistics"]["fingerprint_template_count"] == 100
        assert member_store.check_integrity()["ok"]
        assert enroll_supplement(supplement) == 0
        report["supplement_registration_is_idempotent"] = True
        report["fingerprint_after"] = fingerprint_queries(source, samples, "After supplement")
        report["face"] = {}
        for split in ("validation", "test"):
            rows = [query("face", p, mid, source) for mid, p in faces[split]]
            report["face"][split] = {"summary": summarize(rows), "results": rows}
        gallery = {mid: [p for label, p in faces["test"] if label == mid] for mid in IDS}
        report["combined"] = {}
        for purpose in ("evaluation", "rotation_evaluation"):
            counts, rows = defaultdict(int), []
            for item in (r for r in samples if r["purpose"] == purpose):
                mid = item["member_id"]
                path = gallery[mid][counts[mid] % len(gallery[mid])]
                counts[mid] += 1
                rows.append(combined_case(path, item, mid, source, "same_person"))
                if len(rows) % 10 == 0:
                    print("Combined", purpose, len(rows), flush=True)
            report["combined"][purpose] = {"summary": {"total": len(rows),
                "correct_matches": sum(r["status"] == "matched" and r["member_id"] == r["expected_member_id"] for r in rows),
                "statuses": dict(Counter(r["status"] for r in rows)),
                "wrong_matches": sum(r["status"] == "matched" and r["member_id"] != r["expected_member_id"] for r in rows)}, "results": rows}
        rows = []
        for mid, path in faces["test"]:
            other = IDS[(IDS.index(mid) + 1) % len(IDS)] if mid != "unknown" else "001"
            item = next(r for r in samples if r["purpose"] == "evaluation" and r["member_id"] == other)
            rows.append(combined_case(path, item, None, source, "different_person" if mid != "unknown" else "unknown_face"))
        report["combined"]["negative_pairs"] = {"summary": {"total": len(rows),
            "statuses": dict(Counter(r["status"] for r in rows)),
            "false_confirmations": sum(r["status"] == "matched" for r in rows)}, "results": rows}
        report["gui_checks"] = gui_checks(faces["test"], samples)
        report["unsafe_combined_acceptances"] = sum(
            report["combined"][purpose]["summary"]["wrong_matches"]
            for purpose in ("evaluation", "rotation_evaluation")
        ) + report["combined"]["negative_pairs"]["summary"]["false_confirmations"]
    assert all(digest(path) == value for path, value in before.items())
    assert digest(ROOT / "app.py") == ui_before
    assert config.FINGERPRINT == report["fingerprint_settings"]
    report.update(formal_data_unchanged=True, ui_source_unchanged=True,
                  ui_source_sha256=ui_before, execution_ok=True)
    report["limitations"] = ["旧查询集用于更新回归，不是新盲测。",
        "人脸组外最终测试只有3张；指纹没有组外样本，不能推断总体或双模态FAR。",
        "同人配对按固定顺序循环使用人脸测试图，不是新增独立采集。",
        "补采质量通过不等于独立确认身份或指腹部位；姿态是采集提示。",
        "未改正式数据库，补采模板仅在隔离副本中使用。"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--supplement-batch", default=SUPPLEMENT)
    parser.add_argument("--report", type=Path, default=config.DATA_DIR / "outputs/integration_20261229/acceptance_results.json")
    args = parser.parse_args()
    target = args.report.resolve()
    if target.suffix.lower() != ".json" or not target.is_relative_to((config.DATA_DIR / "outputs").resolve()):
        parser.error("报告必须是 data/outputs 下的JSON文件。")
    report = {"execution_ok": False}
    try:
        verify(report, args.supplement_batch)
    except Exception as error:
        report["error"] = f"{type(error).__name__}: {error}"
        print(report["error"], flush=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Module update report:", target)
    return 0 if report["execution_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
