"""Synthetic texture tests verify mechanics only, never biometric accuracy."""

import copy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import cv2
import numpy as np

import config
from contracts import GalleryEmptyError, StorageError
import fingerprint as fp
from image_utils import write_image
import integration
import member_store as store


def texture(seed=10):
    rng = np.random.default_rng(seed)
    image = np.full((400, 300), 235, np.uint8)
    for _ in range(150):
        x, y = rng.integers(20, 280), rng.integers(20, 380)
        cv2.ellipse(image, (int(x), int(y)), tuple(map(int, rng.integers(3, 20, 2))),
                    int(rng.integers(180)), 0, 270, int(rng.integers(20, 150)), 2)
    return image


class FingerprintTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.patches = [patch.object(config, "PROJECT_ROOT", root),
                        patch.object(config, "DATA_DIR", root / "data"),
                        patch.object(config, "DB_PATH", root / "data" / "members.db"),
                        patch.object(config, "FINGERPRINT", copy.deepcopy(config.FINGERPRINT))]
        for item in self.patches:
            item.start()
        store.create_member("001", "测试甲")
        self.source = write_image(root / "中文图片.png", texture())
        matrix = cv2.getRotationMatrix2D((150, 200), 5, 1.0)
        matrix[:, 2] += (3, -2)
        self.query = write_image(root / "查询.png", cv2.warpAffine(texture(), matrix, (300, 400), borderValue=235))

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.temp.cleanup()

    def enroll(self):
        return integration.enroll("fingerprint", "001", [self.source])

    def test_register_transform_query_and_persist(self):
        self.assertEqual(self.enroll()["saved_count"], 1)
        result = integration.identify("fingerprint", self.query)
        self.assertEqual((result["status"], result["member_id"]), ("matched", "001"))
        self.assertIs(type(result["score"]), float)
        self.assertTrue(Path(result["visualization_path"]).is_file())
        self.assertEqual(store.check_integrity()["issues"], [])
        self.assertEqual(fp.identify(self.query)["member_id"], "001")

    def test_unrelated_texture_unknown(self):
        self.enroll()
        other = write_image(config.PROJECT_ROOT / "other.png", texture(123))
        result = integration.identify("fingerprint", other)
        self.assertEqual(result["status"], "unknown")
        self.assertIsNone(result["member_id"])

    def test_large_in_plane_rotations(self):
        self.enroll()
        for angle, mode in ((90, cv2.ROTATE_90_CLOCKWISE), (180, cv2.ROTATE_180), (-90, cv2.ROTATE_90_COUNTERCLOCKWISE)):
            with self.subTest(angle=angle):
                query = write_image(config.PROJECT_ROOT / f"rotate_{angle}.png", cv2.rotate(texture(), mode))
                result = integration.identify("fingerprint", query)
                self.assertEqual((result["status"], result["member_id"]), ("matched", "001"))
        matrix = cv2.getRotationMatrix2D((150, 200), 45, 1.0)
        query = write_image(config.PROJECT_ROOT / "rotate_45.png", cv2.warpAffine(texture(), matrix, (300, 400), borderValue=235))
        self.assertEqual(fp.identify(query)["status"], "matched")

    def test_invalid_input_and_mixed_enrollment(self):
        blank = write_image(config.PROJECT_ROOT / "blank.png", np.full((400, 300), 255, np.uint8))
        result = integration.enroll("fingerprint", "001", [blank, self.source])
        self.assertEqual((result["saved_count"], len(result["rejected"])), (1, 1))
        for source in (blank, config.PROJECT_ROOT / "missing.png"):
            result = integration.identify("fingerprint", source)
            self.assertEqual(result["status"], "invalid")
            self.assertIsNone(result["score"])

    def test_empty_gallery_is_error(self):
        with self.assertRaises(GalleryEmptyError):
            fp.identify(self.query)

    def test_ambiguous_members_rejected(self):
        self.enroll()
        store.create_member("002", "测试乙")
        fp.enroll("002", [self.source])
        self.assertEqual(fp.identify(self.source)["status"], "unknown")

    def test_live_rename_and_deleted_index(self):
        self.enroll()
        store.update_member("001", "最新姓名")
        self.assertEqual(integration.identify("fingerprint", self.query)["name"], "最新姓名")
        store.delete_template(store.list_templates("fingerprint")[0]["template_id"])
        with self.assertRaises(GalleryEmptyError):
            fp.identify(self.query)

    def test_corrupt_or_incompatible_template_is_error(self):
        self.enroll()
        template = Path(store.list_templates("fingerprint")[0]["template_path"])
        original = template.read_bytes()
        template.write_bytes(b"not npz")
        with self.assertRaises(StorageError):
            fp.identify(self.query)
        template.write_bytes(original)
        config.FINGERPRINT["preprocess_version"] = "different"
        with self.assertRaises(StorageError):
            fp.identify(self.query)

    def test_index_failure_cleans_feature_files(self):
        with patch.object(store, "add_template", side_effect=StorageError("disk error")):
            with self.assertRaises(StorageError):
                fp.enroll("001", [self.source])
        self.assertFalse(list((config.DATA_DIR / "templates").rglob("*.npz")))
        self.assertFalse(list((config.DATA_DIR / "templates").rglob("*.tmp")))
        self.assertEqual(store.list_templates("fingerprint"), [])

    def test_append_and_existing_archive(self):
        self.enroll()
        source = store.list_templates("fingerprint")[0]["source_image_path"]
        self.assertEqual(fp.enroll("001", [Path(source)])["saved_count"], 1)
        self.assertEqual(len(store.list_templates("fingerprint")), 2)
        self.assertEqual(len(list((config.DATA_DIR / "enrollment").rglob("*.png"))), 1)

    def test_zero_matches_no_division(self):
        first = fp.Features(np.zeros((100, 100), np.uint8), np.zeros((40, 2), np.float32), np.zeros((40, 32), np.uint8))
        second = fp.Features(first.image, first.points, np.full((40, 32), 255, np.uint8))
        result = fp.compare_features(first, second)
        self.assertIsNone(result.score)
        self.assertFalse(result.accepted)

    def test_few_perfect_matches_rejected(self):
        features = fp.extract_features(self.source)
        few = fp.Features(features.image, features.points[:6], features.descriptors[:6])
        result = fp.compare_features(few, few)
        self.assertFalse(result.accepted)

    def test_working_directory_independence(self):
        self.enroll()
        previous = Path.cwd()
        try:
            os.chdir(config.DATA_DIR)
            self.assertEqual(fp.identify(self.query)["member_id"], "001")
        finally:
            os.chdir(previous)

    def test_parameter_validation(self):
        for member, paths in (("002", [self.source]), ("001", []), ("001", [None])):
            with self.assertRaises(ValueError):
                fp.enroll(member, paths)


if __name__ == "__main__":
    unittest.main()
