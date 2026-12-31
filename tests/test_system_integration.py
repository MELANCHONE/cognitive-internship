"""跨分支联调：决策矩阵、真实人脸/指纹及正式 GUI；数据均隔离。"""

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
FINGERPRINT_BATCH = ROOT / "data/captures/batch_20261228_152734_restart"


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


class IsolatedGuiCase(unittest.TestCase):
    def setUp(self):
        # 保持真实项目根路径，使 GUI 能发现 face.py；数据隔离在被忽略的目录内。
        scratch = ROOT / "data/uploads"
        scratch.mkdir(parents=True, exist_ok=True)
        directory = tempfile.TemporaryDirectory(prefix="system-test-", dir=scratch)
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


@unittest.skipUnless(A.is_file() and B.is_file(), "需准备公开人脸测试图片")
class RealFaceGuiTests(IsolatedGuiCase):
    def test_create_enroll_real_face_query_and_empty_fingerprint_gallery(self):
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
        # 共享组外数据中确有名为 .jpg 的图片，GUI 应当能够暂存和解码。
        self.upload(0, B.read_bytes(), ".jpg")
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


@unittest.skipUnless(FINGERPRINT_BATCH.is_dir() and A.is_file() and B.is_file(),
                     "需准备真实指纹批次和公开人脸功能样例")
class RealFingerprintGuiTests(IsolatedGuiCase):
    def samples(self, member_id, purpose):
        paths = sorted((FINGERPRINT_BATCH / member_id / "right_index" / purpose).glob("*.png"))
        self.assertTrue(paths, f"缺少 {member_id}/{purpose} 样本")
        return paths

    def enroll_fingerprints(self, member_ids=("001",)):
        for mid in member_ids:
            member_store.create_member(mid, "功能测试成员" + mid)
            paths = self.samples(mid, "enrollment")
            result = integration.enroll("fingerprint", mid, paths)
            self.assertEqual(result["saved_count"], len(paths))
            self.assertFalse(result["rejected"])

    def test_gui_real_fingerprint_enrollment_query_clear_and_reset(self):
        self.click("成员管理")
        self.page.text_input[0].set_value("指纹功能测试成员")
        self.click("新建成员")
        self.page.radio[0].set_value("指纹").run()
        paths = self.samples("001", "enrollment")
        for path in paths:
            self.page.file_uploader[0].upload(path.name, path.read_bytes(), "image/png")
        self.page.run()
        self.click("追加登记")
        self.assertEqual(member_store.get_statistics()["fingerprint_template_count"], len(paths))
        self.click("身份识别")
        self.upload(1, self.samples("001", "evaluation")[0].read_bytes())
        self.click("开始识别")
        final = self.page.session_state["last"][3]
        self.assertEqual((final["mode"], final["status"], final["member_id"]),
                         ("fingerprint", "matched", "001"))
        self.assertIsNone(final["face_result"])
        self.assertTrue(Path(final["fingerprint_result"]["visualization_path"]).is_file())
        self.page.file_uploader[1].clear().run()
        self.assertNotIn("last", self.page.session_state)
        self.assertTrue(next(item for item in self.page.button if item.label == "开始识别").disabled)
        self.upload(1, self.samples("001", "evaluation")[0].read_bytes())
        self.click("开始识别")
        self.click("重置")
        self.assertNotIn("last", self.page.session_state)
        self.assertTrue(all(item.value is None for item in self.page.file_uploader))
        self.assertTrue(member_store.check_integrity()["ok"])
        self.assertFalse(list((config.DATA_DIR / "uploads").iterdir()))

    def test_fingerprint_invalid_image_and_corrupt_upload(self):
        self.enroll_fingerprints()
        blank = cv2.imencode(".png", np.zeros((300, 300), np.uint8))[1].tobytes()
        self.upload(1, blank)
        self.click("开始识别")
        final = self.page.session_state["last"][3]
        self.assertEqual(final["status"], "invalid")
        self.assertIsNone(final["member_id"])
        self.assertIsNone(final["face_result"])
        self.upload(1, b"not an image")
        self.assertNotIn("last", self.page.session_state)
        self.assertTrue(self.page.error)
        self.assertTrue(next(item for item in self.page.button if item.label == "开始识别").disabled)
        self.click("重置")
        self.assertFalse(self.page.error)

    def test_real_algorithms_combined_gui_decisions(self):
        # 公开人脸与真实指纹只按测试编号配对，不能作为同一真人的双模态准确率。
        self.enroll_fingerprints(("001", "002"))
        self.assertEqual(integration.enroll("face", "001", [A])["saved_count"], 1)
        self.upload(0, A.read_bytes(), "public-face.png")
        self.upload(1, self.samples("001", "evaluation")[0].read_bytes())
        self.click("开始识别")
        final = self.page.session_state["last"][3]
        self.assertEqual((final["mode"], final["status"], final["member_id"]),
                         ("combined", "matched", "001"))
        self.assertNotIn("score", final)

        self.upload(1, self.samples("002", "evaluation")[0].read_bytes())
        self.assertNotIn("last", self.page.session_state)
        self.click("开始识别")
        final = self.page.session_state["last"][3]
        self.assertEqual(final["status"], "conflict")
        self.assertIsNone(final["member_id"])
        self.assertEqual(final["face_result"]["member_id"], "001")
        self.assertEqual(final["fingerprint_result"]["member_id"], "002")

        self.upload(0, B.read_bytes(), "other.jpg")
        self.click("开始识别")
        final = self.page.session_state["last"][3]
        self.assertEqual(final["status"], "unconfirmed")
        self.assertIsNone(final["member_id"])
        self.assertEqual(final["face_result"]["status"], "unknown")
        self.assertEqual(final["fingerprint_result"]["status"], "matched")

        self.upload(1, cv2.imencode(".png", np.zeros((300, 300), np.uint8))[1].tobytes())
        self.click("开始识别")
        final = self.page.session_state["last"][3]
        self.assertEqual(final["status"], "invalid")
        self.assertIsNone(final["member_id"])
        self.assertEqual(final["fingerprint_result"]["status"], "invalid")
        self.assertTrue(member_store.check_integrity()["ok"])
        self.assertFalse(list((config.DATA_DIR / "uploads").iterdir()))


if __name__ == "__main__":
    unittest.main()
