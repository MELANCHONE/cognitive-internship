"""隔离的真实模型与集成层测试，不修改真实成员资料或模板。"""

from base64 import b64encode
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import cv2
import numpy as np
from streamlit.testing.v1 import AppTest

import config
import face
import integration
import member_store as store
from contracts import GalleryEmptyError, ModelLoadError, StorageError
from face_core.engine import ROOT, decode_image
from image_utils import write_image
from scripts.face_experiment import check_split, summarize, record

SAMPLES = ROOT / "data" / "face_demo" / "samples"
A = SAMPLES / "astronaut.png"
B = SAMPLES / "grace_hopper.jpg"


class TestFaceStorage(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        data = self.root / "data"
        patches = patch.multiple(config, PROJECT_ROOT=self.root, DATA_DIR=data, DB_PATH=data / "members.db")
        patches.start()
        self.addCleanup(patches.stop)
        store.create_member("001", "测试一")

    def test_bad_input_and_missing_model(self):
        with self.assertRaises(ValueError):
            face.enroll("001", [])
        with self.assertRaises(ValueError):
            face.enroll("002", ["none.jpg"])
        with patch("face.get_engine", side_effect=FileNotFoundError):
            with self.assertRaises(ModelLoadError):
                face.identify("missing.png")

    def test_invalid_inputs_excluded_from_rates(self):
        path = config.DATA_DIR / "sample.png"
        rows = [record(mid, path, status, output, None, "", 0) for mid, status, output in (
            ("001", "matched", "001"), ("001", "invalid", None), ("001", "unknown", None),
            ("unknown", "invalid", None), ("unknown", "matched", "001"))]
        stats = summarize(rows)
        self.assertEqual((stats["accuracy"], stats["far"], stats["invalid"]), (0.5, 1, 2))

    def test_low_score_rejected_even_with_clear_lead(self):
        # 用合成单位向量复现组外误认的分数区间，不需要当事人的照片。
        query, other = np.eye(128)[:2]
        gallery = {mid: score * query + np.sqrt(1 - score**2) * other
                   for mid, score in (("001", 0.4275), ("002", 0.3929))}
        old = face.match_feature(query, gallery, threshold=0.363)
        self.assertEqual(old["status"], "matched")
        self.assertGreater(old["gap"], face.DEFAULT_MARGIN)
        with patch("face._engine"), patch("face._extract", return_value=query), \
                patch("face._gallery", return_value=(gallery, {"001": "测试一"})):
            result = integration.identify_inputs(face_image_path="query.jpg")
        face_result = result["face_result"]
        assert face_result is not None and face_result["score"] is not None
        for item in (result, face_result):
            self.assertEqual(item["status"], "unknown")
            self.assertIsNone(item["member_id"])
            self.assertIsNone(item["name"])
        self.assertAlmostEqual(face_result["score"], 0.4275)

    def test_repeat_across_splits(self):
        for split in ["validation", "test"]:
            folder = config.DATA_DIR / "raw_faces" / split / "unknown"
            folder.mkdir(parents=True)
            (folder / ".jpg").write_bytes(b"same")
        self.assertEqual(len(check_split("validation")), 1)
        with self.assertRaises(ValueError):
            check_split("test")

    @unittest.skipUnless(A.exists() and B.exists(), "需要本地样例图片")
    def test_persistence_and_identity(self):
        with self.assertRaises(GalleryEmptyError):
            integration.identify("face", A)
        blank = write_image(self.root / "blank.png", np.zeros((240, 320, 3), np.uint8))
        pair = write_image(self.root / "pair.png", np.hstack([decode_image(A)] * 2))
        res = integration.enroll("face", "001", [A, blank, A, pair])
        self.assertEqual((res["saved_count"], len(res["rejected"])), (1, 3))
        self.assertTrue(store.check_integrity()["ok"])
        store.init_db()
        store.update_member("001", "改名后")
        new_photo = write_image(self.root / "query.png", cv2.flip(decode_image(A), 1))
        r = integration.identify("face", new_photo)
        self.assertEqual((r["member_id"], r["name"]), ("001", "改名后"))
        for src, status in [(B, "unknown"), (blank, "invalid"), (pair, "invalid")]:
            r = integration.identify("face", src)
            self.assertEqual(r["status"], status)
            self.assertIsNone(r["member_id"])
            self.assertIsNone(r["name"])
        template = store.list_templates("face")[0]
        Path(template["template_path"]).write_bytes(b"broken")
        with self.assertRaises(StorageError):
            integration.identify("face", new_photo)
        store.delete_template(template["template_id"])
        with self.assertRaises(GalleryEmptyError):
            integration.identify("face", new_photo)

    @unittest.skipUnless(A.exists(), "需要本地样例图片")
    def test_gallery_accepts_legacy_preprocessing_only_for_same_model(self):
        integration.enroll("face", "001", [A])
        template = store.list_templates("face")[0]
        template["metadata"]["preprocessing"] = "yunet-1280-0.85-sface-align112-l2-v1"
        with patch.object(store, "list_templates", return_value=[template]):
            self.assertIn("001", face._gallery()[0])
            template["metadata"]["model"] = "unknown.onnx"
            with self.assertRaises(StorageError):
                face._gallery()

    @unittest.skipUnless(A.exists(), "需要本地样例图片")
    def test_failure_cleanup(self):
        with patch("face.store.add_template", side_effect=StorageError("写入失败")):
            with self.assertRaises(StorageError):
                face.enroll("001", [A])
        self.assertFalse(list(config.DATA_DIR.rglob("*.npz")))
        self.assertFalse(list(config.DATA_DIR.rglob("*.png")))
        self.assertTrue(A.exists())

    @unittest.skipUnless(A.exists() and B.exists(), "需要本地样例图片")
    def test_official_page(self):
        integration.enroll("face", "001", [A])
        app = AppTest.from_file(str(ROOT / "demos/face_demo.py"), default_timeout=20).run()
        self.assertFalse(app.exception)
        app.file_uploader[0].upload("新照.png", A.read_bytes(), "image/png").run()
        app.button[0].click().run()
        self.assertIn("001", app.success[0].value)
        app.file_uploader[0].clear().upload("另一人.jpg", B.read_bytes(), "image/jpeg").run()
        self.assertFalse(app.success)
        app.button[0].click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.warning[0].value, "组外成员")
        app.main.radio[0].set_value("摄像头拍照").run()
        self.assertFalse(app.warning)
        self.assertFalse(app.file_uploader)
        self.assertEqual(len(app.get("bidi_component")), 1)
        portrait = cv2.resize(decode_image(A)[30:185, 161:285], (1024, 1280))
        jpeg = cv2.imencode(".jpg", portrait)[1].tobytes()
        # AppTest 不执行浏览器脚本，模拟拍照、切换设备时组件提交的状态。
        app.session_state["cameraofficial"] = {"photo": b64encode(jpeg).decode("ascii")}
        app.run()
        app.button[0].click().run()
        self.assertFalse(app.exception)
        self.assertIn("001", app.success[0].value)
        app.session_state["cameraofficial"] = {"photo": ""}
        app.run()
        self.assertFalse(app.success)
        self.assertFalse(app.button)
        app.session_state["cameraofficial"] = {"photo": "bad-data"}
        app.run()
        self.assertFalse(app.exception)
        self.assertIn("请重拍", app.warning[0].value)
        self.assertFalse(app.button)
        self.assertFalse(list((config.DATA_DIR / "uploads").iterdir()))
