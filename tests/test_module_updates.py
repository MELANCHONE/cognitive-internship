"""补采联调的输入保护：查询图、身份错位和重复采集不能进入登记集。"""
import copy
import json
from pathlib import Path
import tempfile
import unittest

import cv2
import numpy as np

from scripts.verify_module_updates import digest, supplemental_samples


class SupplementInputTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.data = Path(directory.name).resolve()
        self.batch = "supplement-fixture"
        names = {f"{n:03d}": f"测试成员{n}" for n in range(1, 6)}
        (self.data / "member_names.json").write_text(json.dumps(names), encoding="utf-8")
        self.sidecars = []
        for number, (mid, name) in enumerate(names.items()):
            for finger_index, finger in enumerate(("right_index", "right_thumb")):
                folder = self.data / "captures" / self.batch / mid / finger / "enrollment"
                folder.mkdir(parents=True)
                for index in range(5):
                    # 小型不同像素样例仅验证数据入口，不模拟识别或质量算法。
                    value = number * 10 + finger_index * 5 + index
                    image = folder / f"{index}.png"
                    image.write_bytes(cv2.imencode(".png", np.full((24, 24), value, np.uint8))[1].tobytes())
                    metadata = {"sample_id": str(value), "member_id": mid, "name": name,
                        "purpose": "supplemental_enrollment", "quality_passed": True,
                        "quality_reasons": [], "batch_id": self.batch, "sha256": digest(image)}
                    sidecar = image.with_suffix(".json")
                    sidecar.write_text(json.dumps(metadata), encoding="utf-8")
                    self.sidecars.append(sidecar)
        self.assertEqual(len(supplemental_samples(self.data, self.batch)), 50)

    def test_query_identity_and_hash_mismatches_cannot_be_registered(self):
        path = self.sidecars[0]
        original = json.loads(path.read_text())
        for changed in ({"purpose": "evaluation"}, {"member_id": "005"},
                        {"sha256": "0" * 64}, {"quality_passed": False}):
            with self.subTest(changed=changed):
                path.write_text(json.dumps({**original, **changed}), encoding="utf-8")
                with self.assertRaises(ValueError):
                    supplemental_samples(self.data, self.batch)
                path.write_text(json.dumps(original), encoding="utf-8")

    def test_duplicate_capture_and_outside_batch_are_rejected(self):
        first, second = self.sidecars[:2]
        original = json.loads(second.read_text())
        first_metadata = json.loads(first.read_text())
        changed = copy.deepcopy(original)
        changed["sample_id"] = first_metadata["sample_id"]
        second.write_text(json.dumps(changed), encoding="utf-8")
        with self.assertRaises(ValueError):
            supplemental_samples(self.data, self.batch)
        second.write_text(json.dumps(original), encoding="utf-8")
        second.with_suffix(".png").write_bytes(first.with_suffix(".png").read_bytes())
        second.write_text(json.dumps({**original, "sha256": digest(second.with_suffix('.png'))}), encoding="utf-8")
        with self.assertRaises(ValueError):
            supplemental_samples(self.data, self.batch)
        with self.assertRaises(ValueError):
            supplemental_samples(self.data, "../")
