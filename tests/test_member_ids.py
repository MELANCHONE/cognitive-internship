"""统一编号后直接读目录标签，避免旧映射再次把同一成员改号。"""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import config
from member_ids import IDS, NUMBERING_STANDARD
from scripts.face_experiment import inputs


class MemberIdsTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.data = Path(directory.name)
        self.enterContext(patch.object(config, "DATA_DIR", self.data))

    def image(self, split, label, name="sample.jpg"):
        path = self.data / "raw_faces" / split / label / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"fixture")
        return path

    def test_five_ids_use_fingerprint_standard(self):
        self.assertEqual(IDS, ("001", "002", "003", "004", "005"))
        self.assertEqual(NUMBERING_STANDARD, "fingerprint")

    def test_all_splits_use_directory_ids_without_conversion(self):
        for split in ("enrollment", "validation", "test"):
            for mid in IDS:
                self.image(split, mid)
            rows = list(inputs(split))
            self.assertEqual([mid for mid, _ in rows], list(IDS))
            self.assertTrue(all(mid == path.parent.name for mid, path in rows))

    def test_unknown_label_is_preserved(self):
        path = self.image("test", "unknown")
        self.assertEqual(list(inputs("test")), [("unknown", path)])

    def test_unpadded_or_unrecognized_member_directory_is_rejected(self):
        for label in ("1", "006", "member001"):
            with self.subTest(label=label):
                path = self.image("test", label)
                with self.assertRaisesRegex(ValueError, "非标准成员目录"):
                    list(inputs("test"))
                path.unlink()
                path.parent.rmdir()

    def test_unknown_images_cannot_be_enrolled_as_members(self):
        self.image("enrollment", "unknown")
        with self.assertRaises(ValueError):
            list(inputs("enrollment"))

    def test_non_image_files_are_not_recognition_inputs(self):
        image = self.image("test", "001", "photo.PNG")
        self.image("test", "001", "notes.txt")
        self.assertEqual(list(inputs("test")), [("001", image)])


if __name__ == "__main__":
    unittest.main()
