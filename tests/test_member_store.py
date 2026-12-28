"""成员库与集成接口回归测试，全部使用临时数据和模拟算法。

运行：python -m unittest discover -s tests -v
页面测试使用 Streamlit AppTest，不打开浏览器或调用真实识别模型。
"""

from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

import config
from contracts import (AlgorithmContractError, AlgorithmNotReadyError,
                       InvalidImageError, StorageError)
import integration
from image_utils import read_bgr, write_image
import member_store


class IsolatedStore(unittest.TestCase):
    """共用测试基类：为每个测试准备独立成员库，结束后自动还原环境。"""

    def setUp(self):
        """临时替换配置路径，避免测试成员进入项目真实 data/。"""
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        for name, value in {"PROJECT_ROOT": self.root, "DATA_DIR": self.root / "data",
                            "DB_PATH": self.root / "data" / "members.db"}.items():
            # addCleanup 即使在断言失败时也会执行，防止路径替换影响后续测试。
            patcher = patch.object(config, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        member_store.init_db()

    def source_image(self):
        """生成小型合成源图，仅用于文件归档和索引测试。"""
        return write_image(
            config.DATA_DIR / "enrollment" / "001" / "face" / "source.png",
            np.zeros((8, 8, 3), np.uint8),
        )

    def face_template(self):
        """登记一个归一化的四维合成模板，返回索引号、模板路径和源图路径。"""
        source = self.source_image()
        path = member_store.new_template_path("001", "face")
        np.savez_compressed(path, embedding=np.full(4, 0.5, dtype=np.float32))
        identifier = member_store.add_template("001", "face", path, source, {"debug_only": True})
        return identifier, path, source


class StoreTests(IsolatedStore):
    """验证成员维护、模板关联、文件约束和完整性检查。"""

    def test_members_persist_across_connections_and_duplicate_does_not_overwrite(self):
        """重复初始化保留资料，重复编号不会覆盖原姓名。"""
        member_store.create_member("001", "测试成员")
        member_store.init_db()
        with self.assertRaises(ValueError):
            member_store.create_member("001", "其他姓名")
        self.assertEqual(member_store.get_member("001")["name"], "测试成员")
        self.assertEqual(len(member_store.list_members()), 1)

    def test_invalid_identifier_and_empty_name_are_rejected(self):
        """编号不能携带目录跳转，姓名不能只包含空白。"""
        for identifier, name in [("../outside", "测试"), ("001", " "), ("", "测试")]:
            with self.subTest(identifier=identifier), self.assertRaises(ValueError):
                member_store.create_member(identifier, name)

    def test_unknown_member_cannot_allocate_template(self):
        """未创建成员前，不能为其分配模板目录。"""
        with self.assertRaises(ValueError):
            member_store.new_template_path("001", "face")
        self.assertEqual(member_store.list_templates("face"), [])

    def test_template_round_trip_preserves_identity_paths_and_metadata(self):
        """索引保存相对路径，查询恢复身份、绝对路径和字典元数据。"""
        member_store.create_member("001", "测试成员")
        source = self.source_image()
        template = member_store.new_template_path("001", "face")
        np.savez_compressed(template, embedding=np.full(4, 0.5, dtype=np.float32))
        identifier = member_store.add_template("001", "face", template, source,
                                               {"model": "test", "dimension": 4})
        result = member_store.list_templates("face")[0]
        self.assertEqual(result["template_id"], identifier)
        self.assertEqual(result["name"], "测试成员")
        self.assertEqual(result["template_path"], str(template))
        self.assertEqual(result["metadata"]["dimension"], 4)
        self.assertEqual(member_store.list_templates("fingerprint"), [])
        with member_store._connection() as connection:
            relative = connection.execute("SELECT template_path FROM templates").fetchone()[0]
        self.assertFalse(Path(relative).is_absolute())

    def test_template_for_another_member_cannot_be_mislabelled(self):
        """不能把成员 001 目录的模板错误登记给成员 002。"""
        for identifier in ("001", "002"):
            member_store.create_member(identifier, identifier)
        source = self.source_image()
        template = member_store.new_template_path("001", "face")
        np.savez_compressed(template, embedding=np.full(4, 0.5, dtype=np.float32))
        with self.assertRaises(ValueError):
            member_store.add_template("002", "face", template, source, {})

    def test_template_outside_data_directory_is_rejected(self):
        """拒绝把 data/ 目录外的特征文件加入索引。"""
        member_store.create_member("001", "测试成员")
        source = self.source_image()
        template = self.root / "outside.npz"
        np.savez_compressed(template, embedding=np.ones(4, dtype=np.float32))
        with self.assertRaises(ValueError):
            member_store.add_template("001", "face", template, source, {})

    def test_unicode_image_paths_and_invalid_files(self):
        """中文目录可正常读写，非图片内容会被拒绝。"""
        path = self.root / "中文目录" / "图片.png"
        image = np.full((8, 9, 3), 127, np.uint8)
        write_image(path, image)
        np.testing.assert_array_equal(read_bgr(path), image)
        path.write_bytes(b"not an image")
        with self.assertRaises(InvalidImageError):
            read_bgr(path)

    def test_update_search_and_template_join_use_current_name(self):
        """改名保留创建时间，搜索和模板关联查询立即使用新姓名。"""
        original = member_store.create_member("001", "旧姓名")
        self.face_template()
        updated = member_store.update_member("001", " 新姓名 ")
        self.assertEqual(updated["created_at"], original["created_at"])
        self.assertEqual(member_store.list_members("新")[0]["member_id"], "001")
        self.assertEqual(member_store.list_members("不存在"), [])
        self.assertEqual(member_store.list_templates("face", "001")[0]["name"], "新姓名")
        with self.assertRaises(ValueError):
            member_store.update_member("002", "不存在")

    def test_member_deletion_protects_indexes_and_retains_files(self):
        """默认阻止删除有模板的成员；确认级联后只删记录、保留文件。"""
        member_store.create_member("001", "测试成员")
        identifier, template, source = self.face_template()
        with self.assertRaises(ValueError):
            member_store.delete_member("001")
        self.assertEqual(member_store.get_statistics()["template_count"], 1)
        self.assertTrue(member_store.delete_member("001", cascade=True))
        self.assertFalse(member_store.delete_member("001"))
        self.assertTrue(template.is_file() and source.is_file())
        self.assertEqual(member_store.get_statistics()["template_count"], 0)

    def test_template_deletion_and_duplicate_registration(self):
        """同一路径不能重复登记，重复移除索引返回 False 而不删除文件。"""
        member_store.create_member("001", "测试成员")
        identifier, template, source = self.face_template()
        with self.assertRaises(ValueError):
            member_store.add_template("001", "face", template, source, {})
        self.assertTrue(member_store.delete_template(identifier))
        self.assertFalse(member_store.delete_template(identifier))
        self.assertTrue(template.is_file())

    def test_delete_member_keeps_legacy_history_and_clears_reference(self):
        """模拟旧库历史表，确认删除成员仅解除关联而不丢失历史记录。"""
        member_store.create_member("001", "测试成员")
        with member_store._connection() as connection:
            connection.execute("CREATE TABLE captures (id INTEGER PRIMARY KEY, member_id TEXT REFERENCES members(member_id))")
            connection.execute("INSERT INTO captures VALUES (1, '001')")
        self.assertTrue(member_store.delete_member("001"))
        with member_store._connection() as connection:
            self.assertIsNone(connection.execute("SELECT member_id FROM captures").fetchone()[0])

    def test_invalid_npz_and_inconsistent_fingerprint_arrays_are_rejected(self):
        """拒绝未归一化人脸特征和行数不一致的指纹特征。"""
        member_store.create_member("001", "测试成员")
        source = self.source_image()
        template = member_store.new_template_path("001", "face")
        np.savez_compressed(template, embedding=np.ones(4, dtype=np.float32))
        with self.assertRaises(ValueError):
            member_store.add_template("001", "face", template, source, {})
        fingerprint = member_store.new_template_path("001", "fingerprint")
        np.savez_compressed(fingerprint, points=np.ones((2, 2), np.float32), descriptors=np.zeros((1, 32), np.uint8))
        with self.assertRaises(ValueError):
            member_store.add_template("001", "fingerprint", fingerprint, source, {})
        self.assertEqual(member_store.get_statistics()["template_count"], 0)

    def test_archive_does_not_overwrite_source_and_uses_unique_names(self):
        """同一图片多次归档产生不同路径，原始文件字节保持不变。"""
        member_store.create_member("001", "测试成员")
        source = self.source_image()
        original = source.read_bytes()
        first = member_store.archive_source_image("001", "face", source)
        second = member_store.archive_source_image("001", "face", source)
        self.assertNotEqual(first, second)
        self.assertEqual(source.read_bytes(), original)
        self.assertTrue(first.is_file() and second.is_file())

    def test_integrity_check_is_read_only_and_detects_missing_files(self):
        """检查不修改数据库字节，删除临时特征文件后能定位坏索引。"""
        member_store.create_member("001", "测试成员")
        identifier, template, source = self.face_template()
        before = config.DB_PATH.read_bytes()
        self.assertTrue(member_store.check_integrity()["ok"])
        self.assertEqual(before, config.DB_PATH.read_bytes())
        template.unlink()
        report = member_store.check_integrity()
        self.assertFalse(report["ok"])
        self.assertIn(identifier, report["issues"][0])

    def test_integrity_check_does_not_create_missing_database(self):
        """数据库缺失时报告问题，而不是创建一个空库来掩盖问题。"""
        config.DB_PATH.unlink()
        self.assertFalse(member_store.check_integrity()["ok"])
        self.assertFalse(config.DB_PATH.exists())

    def test_corrupt_metadata_is_a_storage_error(self):
        """模拟元数据被手动改坏，查询和完整性检查都应明确报告。"""
        member_store.create_member("001", "测试成员")
        identifier, _, _ = self.face_template()
        with member_store._connection() as connection:
            connection.execute("UPDATE templates SET metadata = '[]' WHERE template_id = ?", (identifier,))
        with self.assertRaises(StorageError):
            member_store.list_templates("face")
        self.assertFalse(member_store.check_integrity()["ok"])


class IntegrationTests(IsolatedStore):
    """模拟算法返回值，检查跨模块约定，不测试识别准确率。"""

    def result(self, **changes):
        """构造合法 unknown 结果，再通过 changes 注入待验证字段。"""
        result = {"status": "unknown", "member_id": None, "name": None, "score": 0.2,
                  "metric": "cosine_similarity", "message": "test fixture", "visualization_path": None}
        result.update(changes)
        return result

    def test_missing_algorithm_is_not_reported_as_unknown_person(self):
        """缺少算法模块必须抛出未就绪异常，不能伪装成组外成员。"""
        error = ModuleNotFoundError("No module named face", name="face")
        with patch("integration.import_module", side_effect=error):
            with self.assertRaises(AlgorithmNotReadyError):
                integration.identify("face", "unused.png")

    def test_algorithm_placeholder_raises_not_ready(self):
        """占位函数的 NotImplementedError 会转换成统一未就绪提示。"""
        def placeholder(path):
            raise NotImplementedError

        with patch("integration.import_module", return_value=SimpleNamespace(identify=placeholder)):
            with self.assertRaises(AlgorithmNotReadyError):
                integration.identify("face", "unused.png")

    def test_invalid_result_fields_and_scores_are_rejected(self):
        """覆盖非法状态、NaN、越界、布尔分数和身份泄漏等接口错误。"""
        cases = [self.result(status=[]), self.result(score=float("nan")), self.result(score=2),
                 self.result(score=True), self.result(metric="inlier_ratio"),
                 self.result(member_id="001"), self.result(status="invalid")]
        for result in cases:
            with self.subTest(result=result), self.assertRaises(AlgorithmContractError):
                integration.validate_recognition_result(result, "face")
        valid = integration.validate_recognition_result(self.result(score=np.float32(0.2)), "face")
        self.assertIsInstance(valid["score"], float)

    def test_matched_identity_must_agree_with_current_member_record(self):
        """即使算法声称匹配成功，姓名与当前成员库不一致也必须报错。"""
        member_store.create_member("001", "正确姓名")
        algorithm = SimpleNamespace(identify=lambda path: self.result(
            status="matched", member_id="001", name="错误姓名", score=0.9))
        with patch("integration.import_module", return_value=algorithm):
            with self.assertRaises(AlgorithmContractError):
                integration.identify("face", "unused.png")

    def test_enrollment_verifies_actual_inserted_template_count(self):
        """区分真实新增索引和只返回 saved_count 的虚假成功。"""
        member_store.create_member("001", "测试成员")
        source = self.source_image()

        def enroll(member_id, paths):
            self.face_template()
            return {"member_id": member_id, "modality": "face", "saved_count": 1,
                    "rejected": [], "message": "test fixture"}

        with patch("integration.import_module", return_value=SimpleNamespace(enroll=enroll)):
            self.assertEqual(integration.enroll("face", "001", [source])["saved_count"], 1)
        false_success = SimpleNamespace(enroll=lambda member_id, paths: {
            "member_id": member_id, "modality": "face", "saved_count": 1,
            "rejected": [], "message": "false success"})
        with patch("integration.import_module", return_value=false_success):
            with self.assertRaises(AlgorithmContractError):
                integration.enroll("face", "001", [source])


class WorkbenchTests(IsolatedStore):
    """通过稳定的控件 key 操作成员管理页面，验证完整维护流程。"""

    def test_member_only_page_creates_members_and_rejects_duplicate(self):
        """在 AppTest 中完成创建、拒绝重复、改名和确认删除。"""
        from streamlit.testing.v1 import AppTest

        page_path = Path(__file__).resolve().parents[1] / "member_debug.py"
        page = AppTest.from_file(str(page_path)).run(timeout=15)
        self.assertEqual(len(page.exception), 0)
        self.assertEqual(len(page.tabs), 3)
        next(item for item in page.text_input if item.key == "new_member_id").set_value("001")
        next(item for item in page.text_input if item.key == "new_member_name").set_value("测试成员")
        next(item for item in page.button if item.key == "create_member_button").click().run()
        self.assertEqual(len(page.exception), 0)
        self.assertEqual(member_store.get_member("001")["name"], "测试成员")
        page.run()
        next(item for item in page.text_input if item.key == "new_member_id").set_value("001")
        next(item for item in page.text_input if item.key == "new_member_name").set_value("其他姓名")
        next(item for item in page.button if item.key == "create_member_button").click().run()
        self.assertEqual(len(page.exception), 0)
        self.assertEqual(len(page.error), 1)
        self.assertEqual(member_store.get_member("001")["name"], "测试成员")
        next(item for item in page.text_input if item.key == "rename_001").set_value("更新姓名")
        next(item for item in page.button if item.key == "rename_member_button").click().run()
        self.assertEqual(member_store.get_member("001")["name"], "更新姓名")
        next(item for item in page.checkbox if item.key == "confirm_member_001").check().run()
        next(item for item in page.button if item.key == "delete_member_button").click().run()
        self.assertEqual(len(page.exception), 0)
        self.assertIsNone(member_store.get_member("001"))


if __name__ == "__main__":
    unittest.main()
