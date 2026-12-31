"""用真实数据验证初版；--apply 仅在验证通过后更新统一成员库并保留本机备份。"""
import argparse
from collections import Counter, defaultdict
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
from time import perf_counter
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import cv2
import numpy as np
from streamlit.testing.v1 import AppTest

import config
import face
from image_utils import read_bgr
import integration
from member_ids import IDS, NUMBERING_STANDARD
import member_store
from scripts import face_experiment

BATCH = "batch_20261228_152734_restart"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pixel_digest(path):
    image = read_bgr(path)
    return hashlib.sha256(str(image.shape).encode() + image.tobytes()).hexdigest()


def fingerprint_samples(data):
    samples = []
    for path in sorted((data / "captures" / BATCH).rglob("*.json")):
        samples.append({**json.loads(path.read_text(encoding="utf-8")), "path": path.with_suffix(".png")})
    assert len(samples) == 170 and len({r["sample_id"] for r in samples}) == 170
    assert len({digest(r["path"]) for r in samples}) == 170
    return samples


@contextmanager
def prepared_snapshot(source):
    """复制已统一编号的独立库，只调整副本路径，不重新分配成员身份。"""
    scratch = source / "uploads"
    scratch.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="release-v1-", dir=scratch) as directory:
        root = Path(directory).resolve()
        assert root.is_relative_to(scratch.resolve()) and root != scratch.resolve()
        data = root / "data"
        data.mkdir()
        db = data / "members.db"
        with closing(sqlite3.connect(source / "members.db")) as original, closing(sqlite3.connect(db)) as copied:
            original.backup(copied)
        settings = json.loads((source / "face_parameters.json").read_text(encoding="utf-8"))
        if settings.get("member_id_standard") != NUMBERING_STANDARD:
            raise ValueError("数据尚未统一到指纹编号，请先核对数据版本；验收脚本不转换身份。")
        names = json.loads((source / "member_names.json").read_text(encoding="utf-8"))
        assert set(names) == set(IDS)
        with closing(sqlite3.connect(db)) as connection, connection:
            connection.row_factory = sqlite3.Row
            rows = connection.execute("SELECT * FROM templates").fetchall()
            # 扩充人脸库后仍须逐条保留模板与统一编号的对应关系。
            face_owners = {r["template_id"]: r["member_id"] for r in rows if r["modality"] == "face"}
            assert set(face_owners.values()) == set(IDS)
            assert {r[0] for r in connection.execute("SELECT member_id FROM members")} == set(IDS)
            for mid in IDS:
                connection.execute("UPDATE members SET name=? WHERE member_id=?", (names[mid], mid))
            for row in rows:
                mid = row["member_id"]
                targets = []
                for field, folder in (("template_path", "templates"), ("source_image_path", "enrollment")):
                    original = (ROOT / row[field]).resolve()
                    assert original.is_relative_to(source.resolve()) and original.is_file()
                    target = data / folder / mid / row["modality"] / original.name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(original, target)
                    targets.append(target.relative_to(ROOT).as_posix())
                connection.execute("UPDATE templates SET member_id=?,template_path=?,source_image_path=? WHERE template_id=?",
                                   (mid, *targets, row["template_id"]))
        shutil.copy2(source / "member_names.json", data / "member_names.json")
        with patch.multiple(config, DATA_DIR=data, DB_PATH=db):
            # 只更新隔离副本的模板签名；不改变成员编号、阈值或特征文件。
            settings["gallery"] = face_experiment.signature()
            (data / "face_parameters.json").write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")
            added = 0
            samples = fingerprint_samples(source)
            for mid in IDS:
                existing = {pixel_digest(Path(r["source_image_path"]))
                            for r in member_store.list_templates("fingerprint", mid)}
                paths = [r["path"] for r in samples if r["member_id"] == mid and r["purpose"] == "enrollment"
                         and pixel_digest(r["path"]) not in existing]
                if paths:
                    result = integration.enroll("fingerprint", mid, paths)
                    assert result["saved_count"] == len(paths) and not result["rejected"]
                    added += result["saved_count"]
            assert member_store.check_integrity()["ok"]
            assert {r["template_id"]: r["member_id"]
                    for r in member_store.list_templates("face")} == face_owners
            assert member_store.get_statistics() == {
                "member_count": len(IDS), "template_count": len(face_owners) + 50,
                "face_template_count": len(face_owners), "fingerprint_template_count": 50,
            }
            yield data, added


def summarize(rows):
    valid = [r for r in rows if r["status"] != "invalid"]
    inside = [r for r in valid if r["expected_member_id"] != "unknown"]
    outside = [r for r in valid if r["expected_member_id"] == "unknown"]
    correct = sum(r["status"] == "matched" and r["member_id"] == r["expected_member_id"] for r in inside)
    return {"total": len(rows), "valid_member": len(inside), "valid_unknown": len(outside),
        "invalid": len(rows) - len(valid), "correct": correct,
        "rejected": sum(r["status"] == "unknown" for r in inside),
        "wrong": sum(r["status"] == "matched" and r["member_id"] != r["expected_member_id"] for r in inside),
        "true_rejects": sum(r["status"] == "unknown" for r in outside),
        "false_accepts": sum(r["status"] == "matched" for r in outside),
        "accuracy_valid_only": correct / len(inside) if inside else None,
        "far_valid_only": sum(r["status"] == "matched" for r in outside) / len(outside) if outside else None}


def query(modality, path, expected, source):
    start = perf_counter()
    result = integration.identify(modality, path)
    visualization = result["visualization_path"]
    if visualization:
        assert Path(visualization).is_file()
    return {"sample": path.relative_to(source).as_posix(), "expected_member_id": expected,
            "status": result["status"], "member_id": result["member_id"], "score": result["score"],
            "message": result["message"], "visualization_created": bool(visualization),
            "elapsed_ms": round((perf_counter() - start) * 1000, 2)}


def combined_case(face_path, finger, expected, source, kind):
    result = integration.identify_inputs(face_image_path=face_path, fingerprint_image_path=finger["path"])
    a, b = result["face_result"], result["fingerprint_result"]
    assert not result["errors"] and "score" not in result
    if "invalid" in (a["status"], b["status"]):
        status = "invalid"
    elif a["status"] == b["status"] == "matched":
        status = "matched" if a["member_id"] == b["member_id"] else "conflict"
    elif a["status"] == b["status"] == "unknown":
        status = "unknown"
    else:
        status = "unconfirmed"
    assert result["status"] == status
    if status != "matched":
        assert result["member_id"] is None and result["name"] is None
    return {"kind": kind, "face_sample": face_path.relative_to(source).as_posix(),
            "fingerprint_sample_id": finger["sample_id"], "expected_member_id": expected,
            "status": status, "member_id": result["member_id"],
            "face_status": a["status"], "face_member_id": a["member_id"],
            "fingerprint_status": b["status"], "fingerprint_member_id": b["member_id"]}


def gui_checks(face_inputs, fingers):
    page = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    assert not page.exception and not page.error
    mid, face_path = next((m, p) for m, p in face_inputs if p.parent.name == "001")
    own = next(r for r in fingers if r["member_id"] == mid and r["purpose"] == "evaluation")
    other = next(r for r in fingers if r["member_id"] != mid and r["purpose"] == "evaluation")
    outside = next(p for m, p in face_inputs if m == "unknown")
    checked = []

    def upload(index, content, name="query.png"):
        page.file_uploader[index].clear().upload(name, content, "image/png").run()
        assert not page.exception
        assert "last" not in page.session_state

    def click(label):
        next(b for b in page.button if b.label == label).click().run()
        assert not page.exception and not page.error

    def expect(label, status, expected_mid=None):
        click("开始识别")
        result = page.session_state["last"][3]
        assert result["status"] == status and result["member_id"] == expected_mid, (label, result)
        checked.append(label)

    upload(0, face_path.read_bytes(), face_path.name)
    expect("真实人脸单项", "matched", mid)
    click("重置")
    upload(1, own["path"].read_bytes())
    expect("真实指纹单项", "matched", mid)
    upload(0, face_path.read_bytes(), face_path.name)
    expect("真实同人双输入", "matched", mid)
    upload(1, other["path"].read_bytes())
    expect("真实不同人双输入", "conflict")
    upload(0, outside.read_bytes(), outside.name)
    expect("组外人脸与组内指纹", "unconfirmed")
    upload(1, cv2.imencode(".png", np.zeros((300, 300), np.uint8))[1].tobytes())
    expect("无效指纹双输入", "invalid")
    page.file_uploader[1].clear().run()
    assert "last" not in page.session_state
    click("重置")
    assert "last" not in page.session_state and all(f.value is None for f in page.file_uploader)
    checked.append("更换清空及重置不保留旧结果")
    click("成员管理")
    assert len(member_store.list_members()) == 5
    checked.append("统一成员档案页面正常加载")
    return checked


def publish_snapshot(snapshot, source):
    """验证后的文件复制到正式目录；保留原文件，替换数据库前制作备份。"""
    backup = source / "outputs/git_backups" / ("release-v1-" + datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
    backup.mkdir(parents=True)
    for name in ("members.db", "face_parameters.json"):
        shutil.copy2(source / name, backup / name)
    publish_db = snapshot.parent / "publish.db"
    with closing(sqlite3.connect(snapshot / "members.db")) as old, closing(sqlite3.connect(publish_db)) as copied:
        old.backup(copied)
    with closing(sqlite3.connect(publish_db)) as connection, connection:
        rows = connection.execute("SELECT template_id,template_path,source_image_path FROM templates").fetchall()
        for template_id, template, image in rows:
            paths = []
            for relative in (template, image):
                original = (ROOT / relative).resolve()
                target = source / original.relative_to(snapshot)
                target.parent.mkdir(parents=True, exist_ok=True)
                if target.exists():
                    assert digest(target) == digest(original), "目标数据已存在且内容不同，停止覆盖。"
                else:
                    shutil.copy2(original, target)
                paths.append(target.relative_to(ROOT).as_posix())
            connection.execute("UPDATE templates SET template_path=?,source_image_path=? WHERE template_id=?",
                               (*paths, template_id))
    parameter_temp = source / "face_parameters.json.tmp"
    try:
        shutil.copy2(snapshot / "face_parameters.json", parameter_temp)
        publish_db.replace(source / "members.db")
        parameter_temp.replace(source / "face_parameters.json")
        with patch.multiple(config, DATA_DIR=source, DB_PATH=source / "members.db"):
            assert member_store.check_integrity()["ok"]
            assert face_experiment.signature() == json.loads((source / "face_parameters.json").read_text())["gallery"]
    except Exception:
        for name in ("members.db", "face_parameters.json"):
            shutil.copy2(backup / name, source / name)
        raise
    finally:
        parameter_temp.unlink(missing_ok=True)
    return str(backup.relative_to(ROOT))


def verify(apply=False):
    source = config.DATA_DIR.resolve()
    assert not (source / "member_id_map.json").exists(), "当前数据不应保留旧编号映射文件。"
    assert member_store.check_integrity()["ok"]
    settings = json.loads((source / "face_parameters.json").read_text(encoding="utf-8"))
    assert settings.get("member_id_standard") == NUMBERING_STANDARD
    assert settings["gallery"] == face_experiment.signature() and settings["model"] == face.MODEL_INFO
    face_files = {split: list(face_experiment.inputs(split)) for split in ("enrollment", "validation", "test")}
    assert settings["validation_hashes"] == sorted(digest(p) for _, p in face_files["validation"])
    paths = [p for group in face_files.values() for _, p in group]
    assert len({digest(p) for p in paths}) == len(paths), "人脸原图存在同内容重复或跨集合使用。"
    for folder in ("captures", "templates", "enrollment"):
        paths.extend(p for p in (source / folder).rglob("*") if p.is_file())
    paths += [source / name for name in ("members.db", "face_parameters.json", "member_names.json")]
    before = {p: digest(p) for p in paths}
    samples = fingerprint_samples(source)
    report = {"created_at": datetime.now(timezone.utc).isoformat(), "execution_ok": False,
              "applied": False, "member_id_standard": NUMBERING_STANDARD,
              "fixed_face_threshold": settings["threshold"], "fixed_face_margin": settings["margin"],
              "fingerprint_settings": config.FINGERPRINT, "face": {}, "fingerprint": {}, "combined": {}}
    with prepared_snapshot(source) as (snapshot, added):
        report["prepared_statistics"] = member_store.get_statistics()
        report["fingerprint_templates_added"] = added
        for split in ("validation", "test"):
            rows = [query("face", p, mid, source) for mid, p in face_files[split]]
            report["face"][split] = {"summary": summarize(rows), "results": rows}
            print("Face", split, json.dumps(summarize(rows)), flush=True)
        for purpose in ("development", "evaluation", "rotation_evaluation"):
            rows = []
            for item in (r for r in samples if r["purpose"] == purpose):
                rows.append({**query("fingerprint", item["path"], item["member_id"], source), "sample_id": item["sample_id"]})
                if len(rows) % 10 == 0:
                    print("Fingerprint", purpose, len(rows), flush=True)
            report["fingerprint"][purpose] = {"summary": summarize(rows), "results": rows}
        faces = {mid: [p for label, p in face_files["test"] if label == mid] for mid in IDS}
        for purpose in ("evaluation", "rotation_evaluation"):
            rows, counts = [], defaultdict(int)
            for item in (r for r in samples if r["purpose"] == purpose):
                mid = item["member_id"]
                path = faces[mid][counts[mid] % len(faces[mid])]
                counts[mid] += 1
                rows.append(combined_case(path, item, mid, source, "same_person"))
                if len(rows) % 10 == 0:
                    print("Combined", purpose, len(rows), flush=True)
            report["combined"][purpose] = {"summary": {"total": len(rows),
                "correct_matches": sum(r["status"] == "matched" and r["member_id"] == r["expected_member_id"] for r in rows),
                "statuses": dict(Counter(r["status"] for r in rows)),
                "wrong_matches": sum(r["status"] == "matched" and r["member_id"] != r["expected_member_id"] for r in rows)}, "results": rows}
        mismatch = []
        for mid, path in face_files["test"]:
            other = IDS[(IDS.index(mid) + 1) % len(IDS)] if mid != "unknown" else "001"
            item = next(r for r in samples if r["purpose"] == "evaluation" and r["member_id"] == other)
            mismatch.append(combined_case(path, item, None, source, "different_person" if mid != "unknown" else "unknown_face"))
        report["combined"]["negative_pairs"] = {"summary": {"total": len(mismatch),
            "statuses": dict(Counter(r["status"] for r in mismatch)),
            "false_confirmations": sum(r["status"] == "matched" for r in mismatch)}, "results": mismatch}
        report["gui_checks"] = gui_checks(face_files["test"], samples)
        assert all(digest(p) == value for p, value in before.items()), "测试修改了正式库或原始数据。"
        report["formal_inputs_unchanged_during_tests"] = True
        report["unsafe_combined_acceptances"] = sum(
            report["combined"][p]["summary"]["wrong_matches"] for p in ("evaluation", "rotation_evaluation")
        ) + report["combined"]["negative_pairs"]["summary"]["false_confirmations"]
        assert report["unsafe_combined_acceptances"] == 0, "综合测试有错误确认，不更新正式库。"
        assert member_store.check_integrity()["ok"]
        if apply:
            report["local_backup"] = publish_snapshot(snapshot, source)
            report["applied"] = True
    if apply:
        with prepared_snapshot(source) as (_, added):
            assert added == 0
        report["preparation_is_idempotent"] = True
        report["formal_statistics"] = member_store.get_statistics()
        assert all(digest(p) == value for p, value in before.items()
                   if p not in (source / "members.db", source / "face_parameters.json"))
    report["raw_data_and_original_templates_unchanged"] = True
    report["limitations"] = ["人脸组外最终测试仅3张，观测0次误接受不能推断总体FAR为0。",
        "没有组外指纹样本；不能评估指纹或双路均为组外的误接受率。",
        "同人配对直接按统一成员编号与固定顺序循环组合，部分照片复用，不是新增独立采集样本。",
        "planned_pose不是实测角度；003、005部分姿态仍需核实。",
        "人脸测试集已在原分支评估过，本轮为固定参数复测，不能视为新的盲测。"]
    report["execution_ok"] = True
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="验证通过后更新正式统一成员库；保留本机备份")
    args = parser.parse_args()
    report = verify(args.apply)
    output = config.DATA_DIR / "outputs/release_v1/acceptance_results.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Release report:", output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
