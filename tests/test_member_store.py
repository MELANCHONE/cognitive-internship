from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

import config
from contracts import InvalidImageError
from image_utils import read_bgr, write_image
import member_store


class IsolatedStore(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        for name, value in {"PROJECT_ROOT": self.root, "DATA_DIR": self.root / "data",
                            "DB_PATH": self.root / "data" / "members.db"}.items():
            patcher = patch.object(config, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        member_store.init_db()

    def source_image(self):
        return write_image(
            config.DATA_DIR / "enrollment" / "001" / "face" / "source.png",
            np.zeros((8, 8, 3), np.uint8),
        )


class StoreTests(IsolatedStore):
    def test_members_persist_across_connections_and_duplicate_does_not_overwrite(self):
        member_store.create_member("001", "测试成员")
        member_store.init_db()
        with self.assertRaises(ValueError):
            member_store.create_member("001", "其他姓名")
        self.assertEqual(member_store.get_member("001")["name"], "测试成员")
        self.assertEqual(len(member_store.list_members()), 1)

    def test_invalid_identifier_and_empty_name_are_rejected(self):
        for identifier, name in [("../outside", "测试"), ("001", " "), ("", "测试")]:
            with self.subTest(identifier=identifier), self.assertRaises(ValueError):
                member_store.create_member(identifier, name)

    def test_unknown_member_cannot_allocate_template(self):
        with self.assertRaises(ValueError):
            member_store.new_template_path("001", "face")
        self.assertEqual(member_store.list_templates("face"), [])

    def test_template_round_trip_preserves_identity_paths_and_metadata(self):
        member_store.create_member("001", "测试成员")
        source = self.source_image()
        template = member_store.new_template_path("001", "face")
        np.savez_compressed(template, embedding=np.ones(4, dtype=np.float32))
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
        for identifier in ("001", "002"):
            member_store.create_member(identifier, identifier)
        source = self.source_image()
        template = member_store.new_template_path("001", "face")
        np.savez_compressed(template, embedding=np.ones(4, dtype=np.float32))
        with self.assertRaises(ValueError):
            member_store.add_template("002", "face", template, source, {})

    def test_template_outside_data_directory_is_rejected(self):
        member_store.create_member("001", "测试成员")
        source = self.source_image()
        template = self.root / "outside.npz"
        np.savez_compressed(template, embedding=np.ones(4, dtype=np.float32))
        with self.assertRaises(ValueError):
            member_store.add_template("001", "face", template, source, {})

    def test_unicode_image_paths_and_invalid_files(self):
        path = self.root / "中文目录" / "图片.png"
        image = np.full((8, 9, 3), 127, np.uint8)
        write_image(path, image)
        np.testing.assert_array_equal(read_bgr(path), image)
        path.write_bytes(b"not an image")
        with self.assertRaises(InvalidImageError):
            read_bgr(path)


class WorkbenchTests(IsolatedStore):
    def test_member_only_page_creates_members_and_rejects_duplicate(self):
        from streamlit.testing.v1 import AppTest

        page_path = Path(__file__).resolve().parents[1] / "member_debug.py"
        page = AppTest.from_file(str(page_path)).run(timeout=15)
        self.assertEqual(len(page.exception), 0)
        self.assertEqual([button.label for button in page.button], ["创建成员"])
        page.text_input[0].set_value("001")
        page.text_input[1].set_value("测试成员")
        page.button[0].click().run()
        self.assertEqual(len(page.exception), 0)
        self.assertEqual(member_store.get_member("001")["name"], "测试成员")
        page.run()
        self.assertEqual(len(page.selectbox), 1)
        page.text_input[0].set_value("001")
        page.text_input[1].set_value("其他姓名")
        page.button[0].click().run()
        self.assertEqual(len(page.exception), 0)
        self.assertEqual(len(page.error), 1)
        self.assertEqual(member_store.get_member("001")["name"], "测试成员")


if __name__ == "__main__":
    unittest.main()
