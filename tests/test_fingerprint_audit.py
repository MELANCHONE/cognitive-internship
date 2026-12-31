"""Verify the batch audit preserves raw data and isolates registration samples."""

import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import cv2
import numpy as np

import config
from image_utils import write_image

spec = importlib.util.spec_from_file_location("audit_tool", Path(__file__).resolve().parents[1] / "scripts" / "audit_fingerprint.py")
audit_tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit_tool)


class AuditTests(unittest.TestCase):
    def test_pose_notes_and_registration_separation_preserve_inputs(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            directory = root / "data" / "captures" / "test_batch" / "003" / "right_index"
            rng = np.random.default_rng(123)
            image = rng.integers(0, 256, (200, 200), dtype=np.uint8)
            for index, (purpose, source) in enumerate((("enrollment", image), ("evaluation", cv2.rotate(image, cv2.ROTATE_180)))):
                path = write_image(directory / purpose / f"{index}.png", source)
                path.with_suffix(".json").write_text(json.dumps({
                    "sample_id": f"sample{index}", "member_id": "003", "finger": "右手食指",
                    "purpose": purpose, "planned_pose": "正放",
                }), encoding="utf-8")
            before = {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in directory.rglob("*") if path.is_file()}
            with patch.object(config, "PROJECT_ROOT", root), patch.object(config, "DATA_DIR", root / "data"), patch.object(audit_tool.subprocess, "check_output", return_value="testrevision"):
                report = audit_tool.audit("test_batch", {"003": "示例姓名"}, {"003"})
                self.assertEqual(report["sample_count"], 2)
                self.assertEqual(report["enrollment_valid_count"], 1)
                self.assertEqual(len(report["results"]), 1)
                query = next(row for row in report["samples"] if row["purpose"] == "evaluation")
                self.assertTrue(query["pose_review_required"])
                self.assertIsNone(query["actual_pose"])
                self.assertFalse(query["eligible_for_exact_angle_statistics"])
                output = root / "data" / "outputs" / "audit"
                audit_tool.write_reports(report, output)
                self.assertTrue((output / "report.md").is_file())
                self.assertTrue((output / "sample_manifest.csv").is_file())
            after = {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in directory.rglob("*") if path.is_file()}
            self.assertEqual(before, after)
