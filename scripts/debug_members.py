"""Isolated member/integration smoke test, or read-only real-data inspection."""

import argparse
import json
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np

import config
from contracts import AlgorithmContractError
from image_utils import write_image
from integration import get_algorithm_status, validate_recognition_result
import member_store


def run_smoke() -> dict:
    steps = []

    def passed(label):
        steps.append({"step": label, "ok": True})
        print(f"[PASS] {label}")

    def expect_error(function, error_type):
        try:
            function()
        except error_type:
            return
        raise AssertionError(f"Expected {error_type.__name__}")

    # This CLI runs in its own process; replace paths only for its temporary sandbox.
    original = config.PROJECT_ROOT, config.DATA_DIR, config.DB_PATH
    try:
        with tempfile.TemporaryDirectory(prefix="member-debug-") as directory:
            config.PROJECT_ROOT = Path(directory)
            config.DATA_DIR = config.PROJECT_ROOT / "data"
            config.DB_PATH = config.DATA_DIR / "members.db"
            member_store.init_db()
            passed("Initialize isolated SQLite database")
            member_store.create_member("001", "Debug Member")
            expect_error(lambda: member_store.create_member("001", "Duplicate"), ValueError)
            expect_error(lambda: member_store.create_member("../outside", "Invalid"), ValueError)
            passed("Create member; reject duplicate and invalid identifiers")
            member_store.update_member("001", "Renamed Member")
            assert member_store.list_members("Renamed")[0]["member_id"] == "001"
            passed("Update member and search by name")
            fixture = write_image(config.PROJECT_ROOT / "fixtures" / "sample.png",
                                  np.full((32, 40, 3), 127, np.uint8))
            source = member_store.archive_source_image("001", "face", fixture)
            face = member_store.new_template_path("001", "face")
            # Synthetic format fixtures, not a real face or fingerprint recognizer.
            np.savez_compressed(face, embedding=np.full(4, 0.5, dtype=np.float32))
            face_id = member_store.add_template("001", "face", face, source, {"debug_only": True})
            finger_source = member_store.archive_source_image("001", "fingerprint", fixture)
            finger = member_store.new_template_path("001", "fingerprint")
            np.savez_compressed(finger, points=np.array([[1, 2], [3, 4]], dtype=np.float32),
                                descriptors=np.zeros((2, 32), dtype=np.uint8))
            member_store.add_template("001", "fingerprint", finger, finger_source, {"debug_only": True})
            assert member_store.get_statistics()["template_count"] == 2
            passed("Archive images; register both template formats; verify statistics")
            expect_error(lambda: member_store.add_template("001", "face", face, source, {}), ValueError)
            passed("Reject duplicate template registration")
            member_store.init_db()
            assert member_store.get_member("001")["name"] == "Renamed Member"
            assert member_store.check_integrity()["ok"]
            passed("Reopen database and verify records/files")
            invalid_result = {"status": "unknown", "member_id": None, "name": None,
                              "score": float("nan"), "metric": "cosine_similarity",
                              "message": "debug fixture", "visualization_path": None}
            expect_error(lambda: validate_recognition_result(invalid_result, "face"), AlgorithmContractError)
            passed("Reject invalid algorithm result contracts")
            face.unlink()
            assert not member_store.check_integrity()["ok"]
            passed("Detect a missing template file")
            assert member_store.delete_template(face_id)
            expect_error(lambda: member_store.delete_member("001"), ValueError)
            assert member_store.delete_member("001", cascade=True)
            assert member_store.get_statistics()["member_count"] == 0
            assert member_store.get_statistics()["template_count"] == 0
            assert finger.is_file() and source.is_file()
            passed("Remove indexes/member while retaining files")
    finally:
        config.PROJECT_ROOT, config.DATA_DIR, config.DB_PATH = original
    return {"ok": True, "mode": "temporary_sandbox", "steps": steps,
            "note": "Synthetic fixtures validate plumbing only, not recognition accuracy."}


def main() -> int:
    parser = argparse.ArgumentParser(description="成员管理调试：默认隔离自检，--inspect 只读检查实际数据。")
    parser.add_argument("--inspect", action="store_true", help="只读检查项目真实成员库，不创建或修改记录")
    parser.add_argument("--report", type=Path, help="将检查结果另存为 JSON")
    arguments = parser.parse_args()
    try:
        if arguments.inspect:
            report = member_store.check_integrity()
            report.update(mode="read_only_project_data", algorithm_sources=get_algorithm_status())
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            report = run_smoke()
            print(f"Completed {len(report['steps'])} checks. Real member data was not modified.")
    except Exception as error:
        report = {"ok": False, "error": f"{type(error).__name__}: {error}"}
        print(json.dumps(report, ensure_ascii=False, indent=2))
    if arguments.report:
        target = arguments.report.resolve()
        protected = {config.DB_PATH.resolve(), Path(__file__).resolve()}
        if target.suffix.lower() != ".json" or target in protected:
            parser.error("报告路径必须是 JSON 文件，不能覆盖数据库或脚本")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
