"""跨分支联调：综合判定用模拟单路，正式 GUI 用真实人脸推理。"""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import cv2
import numpy as np
from streamlit.testing.v1 import AppTest

import config
from contracts import ModelLoadError
import integration
import member_store

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "data" / "face_demo" / "samples"
A, B = SAMPLES / "astronaut.png", SAMPLES / "grace_hopper.jpg"


def single_result(modality, status="matched", member_id="001"):
    matched = status == "matched"
    return {"status": status, "member_id": member_id if matched else None,
            "name": "成员" + member_id if matched else None,
            "score": None if status == "invalid" else 0.9,
            "metric": None if status == "invalid" else
                      ("cosine_similarity" if modality == "face" else "inlier_ratio"),
            "message": "模拟单项结果，只测试调度", "visualization_path": None}


class CombinedDispatchTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.enterContext(patch.multiple(config, PROJECT_ROOT=root, DATA_DIR=root / "data",
                                         DB_PATH=root / "data" / "members.db"))
        for mid in ("001", "002"):
            member_store.create_member(mid, "成员" + mid)

    def test_no_input_and_invalid_path_types_do_not_call_algorithm(self):
        with patch("integration.identify") as query:
            for arguments in ({}, {"face_image_path": 1}, {"fingerprint_image_path": " "}):
                with self.subTest(arguments=arguments), self.assertRaises(ValueError):
                    integration.identify_inputs(**arguments)
            query.assert_not_called()

    def test_single_input_never_loads_other_algorithm(self):
        for mode in ("face", "fingerprint"):
            with self.subTest(mode=mode), patch("integration.identify", return_value=single_result(mode)) as query:
                final = integration.identify_inputs(**{mode + "_image_path": "query.png"})
                query.assert_called_once_with(mode, "query.png")
                self.assertEqual((final["mode"], final["status"], final["member_id"]), (mode, "matched", "001"))
                other = "face" if mode == "fingerprint" else "fingerprint"
                self.assertIsNone(final[other + "_result"])

    def test_all_combined_decision_branches(self):
        cases = [
            (single_result("face"), single_result("fingerprint"), "matched"),
            (single_result("face"), single_result("fingerprint", member_id="002"), "conflict"),
            (single_result("face"), single_result("fingerprint", "unknown"), "unconfirmed"),
            (single_result("face", "unknown"), single_result("fingerprint"), "unconfirmed"),
            (single_result("face", "unknown"), single_result("fingerprint", "unknown"), "unknown"),
            (single_result("face", "invalid"), single_result("fingerprint"), "invalid"),
            (single_result("face"), single_result("fingerprint", "invalid"), "invalid"),
            (ModelLoadError("face model failed"), single_result("fingerprint", "invalid"), "error"),
            (single_result("face"), RuntimeError("fingerprint not ready"), "error"),
        ]
        for face, fingerprint, expected in cases:
            def identify(mode, path):
                result = face if mode == "face" else fingerprint
                if isinstance(result, Exception):
                    raise result
                return result

            with self.subTest(status=expected), patch("integration.identify", side_effect=identify) as query:
                final = integration.identify_inputs(face_image_path="a.png", fingerprint_image_path="b.png")
                self.assertEqual(query.call_count, 2)
                self.assertEqual((final["mode"], final["status"]), ("combined", expected))
                self.assertNotIn("score", final)
                if expected != "matched":
                    self.assertIsNone(final["member_id"])
                    self.assertIsNone(final["name"])
                else:
                    self.assertEqual(final["member_id"], "001")

    def test_error_retains_successful_channel_result(self):
        with patch("integration.identify", side_effect=[single_result("face"), ModelLoadError("missing")]):
            final = integration.identify_inputs(face_image_path="a.png", fingerprint_image_path="b.png")
        self.assertEqual(final["face_result"]["member_id"], "001")
        self.assertIsNone(final["fingerprint_result"])
        self.assertIn("fingerprint", final["errors"])
        self.assertEqual(final["status"], "error")

    def test_deleted_member_cannot_be_confirmed_after_queries(self):
        with patch("integration.identify", return_value=single_result("face")), \
             patch("integration.member_store.get_member", return_value=None):
            final = integration.identify_inputs(face_image_path="a.png")
        self.assertEqual(final["status"], "error")
        self.assertIsNone(final["member_id"])


@unittest.skipUnless(A.is_file() and B.is_file(), "需准备公开人脸测试图片")
class RealFaceGuiTests(unittest.TestCase):
    def setUp(self):
        # 保持真实项目根路径，使 GUI 能发现 face.py；数据隔离在被忽略的目录内。
        (ROOT / "data").mkdir(exist_ok=True)
        directory = tempfile.TemporaryDirectory(prefix="system-test-", dir=ROOT / "data")
        self.addCleanup(directory.cleanup)
        data = Path(directory.name)
        self.enterContext(patch.multiple(config, DATA_DIR=data, DB_PATH=data / "members.db"))
        self.page = AppTest.from_file(str(ROOT / "app.py"), default_timeout=25).run()
        self.assertFalse(self.page.exception)

    def click(self, label):
        next(item for item in self.page.button if item.label == label).click().run()
        self.assertFalse(self.page.exception or self.page.error)

    def upload(self, index, data, name="query.png"):
        self.page.file_uploader[index].upload(name, data, "image/png").run()
        self.assertFalse(self.page.exception)

    def test_create_enroll_real_face_query_and_missing_fingerprint(self):
        self.click("成员管理")
        self.page.text_input[0].set_value("公开样例成员")
        self.click("新建成员")
        self.upload(0, A.read_bytes(), "enroll.png")
        self.click("追加登记")
        self.assertEqual(member_store.get_statistics()["face_template_count"], 1)
        self.assertTrue(member_store.check_integrity()["ok"])
        self.assertFalse(list((config.DATA_DIR / "uploads").iterdir()))

        self.click("身份识别")
        query = cv2.imencode(".png", cv2.flip(cv2.imdecode(np.frombuffer(A.read_bytes(), np.uint8), 1), 1))[1].tobytes()
        self.upload(0, query)
        self.click("开始识别")
        final = self.page.session_state["last"][3]
        self.assertEqual((final["status"], final["member_id"], final["name"]), ("matched", "001", "公开样例成员"))
        self.assertIsNone(final["fingerprint_result"])
        member_store.update_member("001", "改名后的样例成员")
        self.click("开始识别")
        self.assertEqual(self.page.session_state["last"][3]["name"], "改名后的样例成员")

        fingerprint_image = cv2.imencode(".png", np.zeros((32, 32), np.uint8))[1].tobytes()
        self.upload(1, fingerprint_image)
        self.assertNotIn("last", self.page.session_state)
        self.click("开始识别")
        final = self.page.session_state["last"][3]
        self.assertEqual(final["status"], "error")
        self.assertIsNone(final["member_id"])
        self.assertEqual(final["face_result"]["status"], "matched")
        self.assertIn("fingerprint", final["errors"])
        self.assertFalse(list((config.DATA_DIR / "uploads").iterdir()))

        self.page.file_uploader[1].clear().run()
        self.upload(0, B.read_bytes(), "other.jpg")
        self.click("开始识别")
        self.assertEqual(self.page.session_state["last"][3]["status"], "unknown")

    def test_empty_invalid_upload_and_reset_clear_previous_state(self):
        self.assertTrue(next(item for item in self.page.button if item.label == "开始识别").disabled)
        self.upload(0, b"not an image")
        self.assertTrue(self.page.error)
        self.assertTrue(next(item for item in self.page.button if item.label == "开始识别").disabled)
        self.click("重置")
        self.assertFalse(self.page.error)
        self.assertNotIn("last", self.page.session_state)


if __name__ == "__main__":
    unittest.main()
