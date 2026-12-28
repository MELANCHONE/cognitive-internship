"""防止成员编号对齐时漏人、重复映射或丢失组外标签。"""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import config
from member_mapping import IDS, face_member_mapping
from scripts.face_experiment import inputs


class MemberMappingTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.data = Path(directory.name)
        self.enterContext(patch.object(config, "DATA_DIR", self.data))
        self.path = self.data / "member_id_map.json"
        self.mapping = dict(zip(IDS, ("003", "001", "004", "002", "005")))

    def write(self, mapping, confirmed="user"):
        self.path.write_text(json.dumps({"face_raw_to_member": mapping,
            "confirmed_by": confirmed, "canonical_ids": "fingerprint"}), encoding="utf-8")

    def test_absent_mapping_preserves_existing_datasets(self):
        self.assertEqual(face_member_mapping(), {mid: mid for mid in IDS})

    def test_unconfirmed_incomplete_and_duplicate_mappings_stop(self):
        for mapping, confirmed in (({"001": "003"}, "user"),
                                   ({**self.mapping, "005": "003"}, "user"),
                                   (self.mapping, "inferred"),
                                   ({**self.mapping, "005": 5}, "user")):
            with self.subTest(mapping=mapping, confirmed=confirmed):
                self.write(mapping, confirmed)
                with self.assertRaises(ValueError):
                    face_member_mapping()

    def test_malformed_mapping_does_not_silently_use_original_ids(self):
        self.path.write_text("not json", encoding="utf-8")
        with self.assertRaises(ValueError):
            face_member_mapping()

    def test_raw_files_stay_in_place_but_labels_are_canonical(self):
        self.write(self.mapping)
        for label in ("001", "002", "unknown"):
            folder = self.data / "raw_faces/test" / label
            folder.mkdir(parents=True)
            (folder / "sample.jpg").write_bytes(b"fixture")
        rows = list(inputs("test"))
        self.assertEqual([label for label, _ in rows], ["003", "001", "unknown"])
        self.assertEqual([path.parent.name for _, path in rows], ["001", "002", "unknown"])
