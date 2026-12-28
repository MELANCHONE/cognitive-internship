"""用真实采集批次验证公共登记/识别接口，固定参数且不修改正式成员库。"""

import argparse
from collections import Counter
import copy
import csv
import hashlib
import json
from pathlib import Path
import sys
import tempfile
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import config
import integration
import member_store


def verify_batch(batch: str) -> dict:
    original_data, original_db = config.DATA_DIR, config.DB_PATH
    batch_root = (original_data / "captures" / batch).resolve()
    if not batch_root.is_relative_to((original_data / "captures").resolve()) or not batch_root.is_dir():
        raise ValueError("采集批次不存在或路径无效。")
    samples = []
    original_files = {}
    for sidecar in sorted(batch_root.rglob("*.json")):
        item = json.loads(sidecar.read_text(encoding="utf-8"))
        image = sidecar.with_suffix(".png")
        if not image.is_file():
            raise ValueError(f"缺少样本图片：{image}")
        for path in (sidecar, image):
            original_files[path] = hashlib.sha256(path.read_bytes()).hexdigest()
        samples.append({**item, "image_path": image})
    if not samples or len({item["sample_id"] for item in samples}) != len(samples):
        raise ValueError("批次为空或样本编号重复。")
    hashes = [original_files[item["image_path"]] for item in samples]
    if len(set(hashes)) != len(hashes):
        raise ValueError("发现重复图片，停止以避免登记与查询数据重复。")
    enrollment = [item for item in samples if item["purpose"] == "enrollment"]
    queries = [item for item in samples if item["purpose"] != "enrollment"]
    if not enrollment or not queries:
        raise ValueError("必须同时有独立登记样本和查询样本。")
    before_database = original_db.read_bytes() if original_db.is_file() else None
    scratch = original_data / "uploads"
    scratch.mkdir(parents=True, exist_ok=True)
    registered, rows = [], []
    settings = copy.deepcopy(config.FINGERPRINT)
    try:
        with tempfile.TemporaryDirectory(prefix="fingerprint-api-", dir=scratch) as directory:
            temporary = Path(directory).resolve()
            assert temporary.is_relative_to(scratch.resolve()) and temporary != scratch.resolve()
            config.DATA_DIR, config.DB_PATH = temporary, temporary / "members.db"
            for member_id in sorted({item["member_id"] for item in enrollment}):
                member_store.create_member(member_id, "联调成员" + member_id)
                paths = [item["image_path"] for item in enrollment if item["member_id"] == member_id]
                result = integration.enroll("fingerprint", member_id, paths)
                registered.append({"member_id": member_id, "input_count": len(paths),
                                   "saved_count": result["saved_count"], "rejected": result["rejected"]})
                if result["saved_count"] != len(paths) or result["rejected"]:
                    raise AssertionError(f"成员 {member_id} 的登记样本未全部保存。")
            if not member_store.check_integrity()["ok"]:
                raise AssertionError("登记后的模板索引或文件检查失败。")
            for index, item in enumerate(queries, 1):
                started = perf_counter()
                result = integration.identify("fingerprint", item["image_path"])
                visualization = result["visualization_path"]
                if visualization is not None and not Path(visualization).is_file():
                    raise AssertionError("算法返回的匹配图未实际生成。")
                rows.append({
                    "sample_id": item["sample_id"], "member_id": item["member_id"],
                    "finger": item["finger"], "purpose": item["purpose"],
                    "planned_pose": item.get("planned_pose"), "actual_pose": None,
                    "status": result["status"], "predicted_member_id": result["member_id"],
                    "score": result["score"], "message": result["message"],
                    "visualization_created": visualization is not None,
                    "elapsed_seconds": round(perf_counter() - started, 4),
                })
                if index % 10 == 0 or index == len(queries):
                    print(f"Public API: {index}/{len(queries)} queries", flush=True)
            # 重开同一隔离数据库，确认索引仍可使用且完整。
            member_store.init_db()
            assert member_store.check_integrity()["ok"]
    finally:
        config.DATA_DIR, config.DB_PATH = original_data, original_db
    if before_database != (original_db.read_bytes() if original_db.is_file() else None):
        raise AssertionError("正式成员库发生变化。")
    for path, digest in original_files.items():
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise AssertionError(f"采集原图或标签发生变化：{path}")
    if settings != config.FINGERPRINT:
        raise AssertionError("测试期间算法参数发生变化。")
    summaries = []
    for purpose in sorted({row["purpose"] for row in rows}):
        group = [row for row in rows if row["purpose"] == purpose]
        valid = [row for row in group if row["status"] != "invalid"]
        correct = sum(row["status"] == "matched" and row["predicted_member_id"] == row["member_id"] for row in valid)
        summaries.append({
            "purpose": purpose, "total": len(group), "valid": len(valid), "invalid": len(group) - len(valid),
            "correct": correct, "unknown": sum(row["status"] == "unknown" for row in valid),
            "wrong_identity": sum(row["status"] == "matched" and row["predicted_member_id"] != row["member_id"] for row in valid),
            "correct_rate_valid_only": correct / len(valid) if valid else None,
        })
    return {"execution_ok": True, "batch": batch, "sample_count": len(samples),
            "purpose_counts": dict(Counter(item["purpose"] for item in samples)),
            "settings": settings, "registration": registered, "summary": summaries, "results": rows,
            "raw_inputs_unchanged": True, "formal_database_unchanged": True,
            "groupout_false_accept_rate": None,
            "limitations": ["当前批次为已知组员，不能评估组外误接受率。",
                             "planned_pose 是提示而非测量真值，不能据此声称精确角度准确率。",
                             "参数固定，未用 evaluation 或 rotation_evaluation 调参。"]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", required=True)
    arguments = parser.parse_args()
    report = verify_batch(arguments.batch)
    output = config.DATA_DIR / "outputs" / "fingerprint_integration" / arguments.batch
    output.mkdir(parents=True, exist_ok=True)
    (output / "public_api_results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    with (output / "public_api_queries.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(report["results"][0]))
        writer.writeheader()
        writer.writerows(report["results"])
    print(json.dumps({"output": str(output), "summary": report["summary"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
