"""Audit a labelled capture batch with fixed settings; all outputs stay in data/."""

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import csv
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import config
from contracts import InvalidImageError
import fingerprint as fp


def audit(batch: str, names: dict, review_members: set[str]) -> dict:
    """Read raw captures without changing them, their labels or match settings."""
    root = (config.DATA_DIR / "captures" / batch).resolve()
    if not root.is_relative_to((config.DATA_DIR / "captures").resolve()) or not root.is_dir():
        raise ValueError("采集批次不存在或路径无效。")
    samples = []
    features = {}
    hashes = defaultdict(list)
    for sidecar in sorted(root.rglob("*.json")):
        metadata = json.loads(sidecar.read_text(encoding="utf-8"))
        image = sidecar.with_suffix(".png")
        if not image.is_file():
            raise ValueError(f"样本缺少图片：{sidecar}")
        relative = image.relative_to(config.PROJECT_ROOT).as_posix()
        member, purpose = metadata["member_id"], metadata["purpose"]
        needs_review = member in review_members and purpose in {"evaluation", "rotation_evaluation"}
        sample = {
            "sample_id": metadata["sample_id"], "member_id": member,
            "name": names.get(member), "finger": metadata["finger"], "purpose": purpose,
            "image_path": relative, "sha256": hashlib.sha256(image.read_bytes()).hexdigest(),
            "planned_pose": metadata.get("planned_pose"),
            "actual_pose": None,
            "pose_review_required": needs_review,
            "pose_note": ("用户报告最终测试可能旋转方向错误或正放时有偏转；具体张次不明，常规与旋转测试均待核实。"
                          if needs_review else "实际姿态未由传感器测量；planned_pose 仅为提示。"),
            "eligible_for_exact_angle_statistics": False,
        }
        hashes[sample["sha256"]].append(relative)
        try:
            features[relative] = fp.extract_features(image)
            sample["quality"] = "valid"
            sample["feature_count"] = len(features[relative].points)
        except InvalidImageError as error:
            sample["quality"] = "invalid"
            sample["quality_reason"] = str(error)
        samples.append(sample)
    if len({sample["sample_id"] for sample in samples}) != len(samples):
        raise ValueError("发现重复样本编号，请检查批次目录。")
    duplicate_images = [paths for paths in hashes.values() if len(paths) > 1]
    if duplicate_images:
        raise ValueError("发现字节相同的重复采集图片，停止实验以避免登记与测试重复。")
    enrollment = [sample for sample in samples if sample["purpose"] == "enrollment"
                  and sample["quality"] == "valid"]
    if not enrollment:
        raise ValueError("本批次没有有效登记样本。")
    results = []
    queries = [sample for sample in samples if sample["purpose"] != "enrollment"]
    for index, sample in enumerate(queries, 1):
        started = time.perf_counter()
        result = {key: sample[key] for key in ("sample_id", "member_id", "finger", "purpose", "pose_review_required")}
        result.update({"status": "invalid", "predicted_member_id": None, "score": None,
                       "best_template": None, "same_finger_accepted": False})
        if sample["quality"] == "valid":
            best_by_member = {}
            best_any = None
            same_finger_accepted = False
            for template in enrollment:
                comparison = fp.compare_features(features[sample["image_path"]], features[template["image_path"]])
                item = (template, comparison)
                rank = fp._rank(comparison)
                if best_any is None or rank > fp._rank(best_any[1]):
                    best_any = item
                if comparison.accepted:
                    if template["member_id"] == sample["member_id"] and template["finger"] == sample["finger"]:
                        same_finger_accepted = True
                    previous = best_by_member.get(template["member_id"])
                    if previous is None or rank > fp._rank(previous[1]):
                        best_by_member[template["member_id"]] = item
            candidates = sorted(best_by_member.values(), key=lambda item: fp._rank(item[1]), reverse=True)
            template, comparison = candidates[0] if candidates else best_any
            ambiguous = len(candidates) > 1 and comparison.score - candidates[1][1].score <= config.FINGERPRINT["min_member_margin"]
            matched = bool(candidates) and not ambiguous
            result.update({
                "status": "matched" if matched else "unknown",
                "predicted_member_id": template["member_id"] if matched else None,
                "score": comparison.score,
                "matches": len(comparison.matches), "inliers": int(comparison.inliers.sum()),
                "best_template": template["image_path"],
                "reason": "候选成员无法明确区分" if ambiguous else comparison.reason,
                "same_finger_accepted": same_finger_accepted,
            })
        else:
            result["reason"] = sample["quality_reason"]
        result["elapsed_seconds"] = round(time.perf_counter() - started, 4)
        results.append(result)
        if index % 10 == 0 or index == len(queries):
            print(f"Audited {index}/{len(queries)} queries", flush=True)
    summaries = []
    for purpose in sorted({result["purpose"] for result in results}):
        subset = [result for result in results if result["purpose"] == purpose]
        valid = [result for result in subset if result["status"] != "invalid"]
        correct = sum(result["status"] == "matched" and result["predicted_member_id"] == result["member_id"] for result in valid)
        wrong = sum(result["status"] == "matched" and result["predicted_member_id"] != result["member_id"] for result in valid)
        unknown = sum(result["status"] == "unknown" for result in valid)
        summaries.append({"purpose": purpose, "total": len(subset), "valid": len(valid),
                          "invalid": len(subset) - len(valid), "correct": correct,
                          "wrong_identity": wrong, "unknown": unknown,
                          "correct_rate_valid_only": correct / len(valid) if valid else None})
    groups = Counter((sample["member_id"], sample["finger"], sample["purpose"]) for sample in samples)
    return {
        "created_at_utc": datetime.now(timezone.utc).isoformat(), "batch_id": batch,
        "code_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=config.PROJECT_ROOT, text=True).strip(),
        "settings": config.FINGERPRINT, "names": names,
        "method": "固定现有参数；只用 enrollment 作图库；两根手指按成员聚合；未修改原始图片或姿态标签。",
        "limitations": ["这是已知组内样本检查，未测组外误接受率。",
                        "精确角度无测量真值，不能声称角度分组准确率。",
                        "测试结果已被查看，后续若据此修改参数，最终验收须重新保留独立样本。",
                        "姿态偏差标注不影响身份真值；未通过的样本保留，不旋转补图或删除美化。"],
        "sample_count": len(samples), "enrollment_valid_count": len(enrollment),
        "groups": [{"member_id": key[0], "finger": key[1], "purpose": key[2], "count": count}
                   for key, count in sorted(groups.items())],
        "samples": samples, "results": results, "summary": summaries,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", required=True)
    parser.add_argument("--names", type=Path, required=True, help="本地成员编号到姓名的 JSON 文件")
    parser.add_argument("--review-members", nargs="*", default=[])
    args = parser.parse_args()
    report = audit(args.batch, json.loads(args.names.read_text(encoding="utf-8")), set(args.review_members))
    directory = config.DATA_DIR / "outputs" / f"audit_{args.batch}"
    directory.mkdir(parents=True, exist_ok=True)
    destination = directory / "audit.json"
    destination.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    write_reports(report, directory)
    print(json.dumps({"output": str(destination), "sample_count": report["sample_count"],
                      "enrollment_valid_count": report["enrollment_valid_count"],
                      "summary": report["summary"]}, ensure_ascii=False), flush=True)


def write_reports(report: dict, directory: Path) -> None:
    """Export readable results and review notes beside the full local JSON."""
    directory.mkdir(parents=True, exist_ok=True)
    for filename, rows in (("sample_manifest.csv", report["samples"]), ("query_results.csv", report["results"])):
        fields = list(dict.fromkeys(key for row in rows for key in row))
        with (directory / filename).open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
    labels = {"development": "调参", "evaluation": "常规最终测试", "rotation_evaluation": "旋转验证"}
    lines = ["# 本机指纹采样审查", "", f"批次：`{report['batch_id']}`。", "",
             f"共 {report['sample_count']} 张；登记图库 {report['enrollment_valid_count']} 张，按成员聚合两根手指的模板。",
             "", "本次固定原参数，未旋转、覆盖或删除采集原图，未将测试图加入图库。", "",
             "| 用途 | 总数 | 无效 | 正确匹配 | 未匹配 | 错认 | 有效图正确率 |",
             "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for row in report["summary"]:
        rate = row["correct_rate_valid_only"]
        rate_text = "不适用" if rate is None else f"{rate:.1%}"
        lines.append(f"| {labels.get(row['purpose'], row['purpose'])} | {row['total']} | {row['invalid']} | {row['correct']} | {row['unknown']} | {row['wrong_identity']} | {rate_text} |")
    lines += ["", "## 姿态记录修补", "",
              "用户报告 003、005 可能在最终测试中按错旋转方向，或应正放时出现偏转，具体张次不明。",
              f"清单中共有 {sum(row['pose_review_required'] for row in report['samples'])} 张测试图标为姿态待核实；不将计划姿态改写成实际角度。",
              "身份匹配测试仍保留这些样本，精确角度分组统计需要重新确认或重新采集角度真值。", "",
              "| 编号 | 姓名 |", "| --- | --- |"]
    lines += [f"| {member} | {name} |" for member, name in report["names"].items()]
    lines += ["", "## 需复查的查询", "", "| 样本编号 | 成员 | 手指 | 用途 | 结果 | 原因 |",
              "| --- | --- | --- | --- | --- | --- |"]
    for row in report["results"]:
        if row["status"] != "matched" or row["predicted_member_id"] != row["member_id"]:
            lines.append(f"| {row['sample_id']} | {row['member_id']} | {row['finger']} | {labels.get(row['purpose'], row['purpose'])} | {row['status']} | {row.get('reason', '')} |")
    lines += ["", "## 适用范围", ""] + [f"- {note}" for note in report["limitations"]]
    lines += ["", "详细记录见同目录 `audit.json`、`sample_manifest.csv`、`query_results.csv`。",
              "报告位于 data/；按本轮用户授权选择共享范围，保留图片、清单与用途对应关系。", ""]
    (directory / "report.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
