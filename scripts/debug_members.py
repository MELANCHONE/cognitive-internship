"""成员管理与接口流程的独立 Debug 入口。

默认：在临时目录自检，不修改真实成员库。
--inspect：只读检查实际数据库和已登记文件。
--report 路径.json：额外导出本次结果，便于小组记录。
"""

import argparse
import json
from pathlib import Path
import sys
import tempfile

# 直接执行 scripts/ 下的文件时，把项目根目录加入模块搜索路径。
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np

import config
from contracts import AlgorithmContractError
from image_utils import write_image
from integration import get_algorithm_status, validate_recognition_result
import member_store


def run_smoke() -> dict:
    """用合成样例验证存储和接口，返回各步骤结果，不评估识别准确率。

    本函数只供独立 Debug 进程使用：运行期间临时切换 config 路径，
    不应直接放入 Web 服务的并发请求中调用。
    """
    steps = []

    def passed(label):
        """记录已完成步骤，同时向终端输出 PASS。"""
        steps.append({"step": label, "ok": True})
        print(f"[PASS] {label}")

    def expect_error(function, error_type):
        """验证错误输入确实被拒绝；未抛出预期异常则判定自检失败。"""
        try:
            function()
        except error_type:
            return
        raise AssertionError(f"Expected {error_type.__name__}")

    # 先保存真实路径；临时目录退出后自动清理，finally 始终恢复配置。
    original = config.PROJECT_ROOT, config.DATA_DIR, config.DB_PATH
    try:
        with tempfile.TemporaryDirectory(prefix="member-debug-") as directory:
            config.PROJECT_ROOT = Path(directory)
            config.DATA_DIR = config.PROJECT_ROOT / "data"
            config.DB_PATH = config.DATA_DIR / "members.db"
            # 第一阶段：初始化、编号保护、改名及搜索。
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
            # 第二阶段：使用合成特征验证两种 NPZ 格式，不执行真实识别。
            # 四个 0.5 的向量 L2 范数为 1，符合人脸模板的归一化约定。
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
            # 故意给出 NaN，确认接口不会把非法数值当成有效分数。
            expect_error(lambda: validate_recognition_result(invalid_result, "face"), AlgorithmContractError)
            passed("Reject invalid algorithm result contracts")
            face.unlink()  # 只删除临时目录内的合成文件，模拟“索引存在但文件丢失”。
            assert not member_store.check_integrity()["ok"]
            passed("Detect a missing template file")
            # 第三阶段：移除索引、验证成员删除保护，并确认原文件得到保留。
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
    """解析参数并执行相应模式，成功退出码为 0，失败为 1。"""
    parser = argparse.ArgumentParser(description="成员管理调试：默认隔离自检，--inspect 只读检查实际数据。")
    parser.add_argument("--inspect", action="store_true", help="只读检查项目真实成员库，不创建或修改记录")
    parser.add_argument("--report", type=Path, help="将检查结果另存为 JSON")
    arguments = parser.parse_args()
    try:
        if arguments.inspect:
            # 实际库只调用只读检查；算法源文件状态单独附加，不等同模型就绪。
            report = member_store.check_integrity()
            report.update(mode="read_only_project_data", algorithm_sources=get_algorithm_status())
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            report = run_smoke()
            print(f"Completed {len(report['steps'])} checks. Real member data was not modified.")
    except Exception as error:
        # 意外失败转换为报告；预期的拒绝行为已由 expect_error 在自检中处理。
        report = {"ok": False, "error": f"{type(error).__name__}: {error}"}
        print(json.dumps(report, ensure_ascii=False, indent=2))
    if arguments.report:
        # 报告导出需要显式指定，只允许 JSON 后缀，不覆盖数据库或脚本。
        target = arguments.report.resolve()
        protected = {config.DB_PATH.resolve(), Path(__file__).resolve()}
        if target.suffix.lower() != ".json" or target in protected:
            parser.error("报告路径必须是 JSON 文件，不能覆盖数据库或脚本")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
