"""从仓库根目录运行 python -m unittest discover -s tests -v。"""

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np

from face import extract_face_feature, match_feature, recognize_face
from face_core.engine import ROOT, decode_image, get_engine

SAMPLES = ROOT / "data/face_demo/samples"
A = SAMPLES / "astronaut.png"
B = SAMPLES / "grace_hopper.jpg"
E1, E2 = np.eye(128)[:2]


class TestMatching(unittest.TestCase):
    def test_multi_sample_and_multiple_members(self):
        db = {"001": [E2, E1, E1 * 2], "002": E2 * 60}
        result = match_feature(E1 * 33, db)
        self.assertEqual(result["member_id"], "001")
        self.assertEqual(result["status"], "matched")
        self.assertAlmostEqual(result["gap"], 1)
        self.assertEqual(match_feature(E2, {"001": E1, "002": E2})["member_id"], "002")

    def test_unknown(self):
        result = match_feature(E1, {"001": E2})
        self.assertEqual(result["status"], "unknown")
        self.assertIsNone(result["member_id"])
        self.assertEqual(result["similarity"], 0)
        self.assertIsNone(result["gap"])

    def test_margin_and_threshold(self):
        self.assertEqual(match_feature(E1, {"1": E1}, threshold=1)["status"], "matched")
        for m in (0, 0.03):
            tie = match_feature(E1, {"1": E1, "2": E1}, margin=m)
            self.assertEqual(tie["status"], "ambiguous")
            self.assertIsNone(tie["member_id"])
        close = {"1": E1, "2": E1 + 0.1 * E2}
        self.assertEqual(match_feature(E1, close)["status"], "ambiguous")
        self.assertEqual(match_feature(E1, close, margin=0.001)["status"], "matched")

    def test_invalid_parameters(self):
        for invalid in (-1, 1.01, float("nan"), True, "0.36", None):
            for key in ("threshold", "margin"):
                res = match_feature(E1, {"001": E1}, **{key: invalid})
                self.assertEqual(res["status"], "invalid_config")

    def test_malformed_features_never_match(self):
        for bad in (np.zeros(128), np.full(128, np.inf), np.full(128, np.nan),
                    [0, 1], [], None, ["a"] * 128, [E2, [2]]):
            self.assertEqual(match_feature(bad, {"1": E1})["status"], "invalid_feature")
            res = match_feature(E1, {"1": E1, "2": bad})
            self.assertEqual(res["status"], "invalid_database")
            self.assertIsNone(res["member_id"])
        self.assertEqual(match_feature([E1, E2], {"1": E1})["status"], "invalid_feature")

    def test_database_shape(self):
        self.assertEqual(match_feature(E1, {})["status"], "empty_database")
        for invalid in ([], None, {1: E1}, {" ": E2}):
            self.assertEqual(match_feature(E1, invalid)["status"], "invalid_database")


class TestEnvironment(unittest.TestCase):
    def test_detection_retries_only_for_empty_results(self):
        engine = get_engine()
        detector = Mock()
        pair = np.ones((2, 15), np.float32)
        detector.detect.side_effect = [(1, None), (1, pair)]
        with patch.object(engine, "detector", detector):
            rows, aligned, vector = engine.analyze(np.zeros((480, 640, 3), np.uint8))
        self.assertEqual([c.args[0] for c in detector.setInputSize.call_args_list],
                         [(640, 480), (320, 240)])
        np.testing.assert_array_equal(rows[:, :14], np.full((2, 14), 2))
        np.testing.assert_array_equal(rows[:, 14], [1, 1])
        self.assertIsNone(aligned)
        self.assertIsNone(vector)

    def test_bad_image(self):
        for source in (b"", b"bad jpg", None, ROOT / "missing.jpg",
                       np.ones((10, 10), np.float32), np.zeros((2, 3, 2), np.uint8)):
            result = recognize_face(source, {})
            self.assertEqual(result["status"], "invalid_image")
            self.assertIsNone(result["member_id"])

    def test_missing_models(self):
        with TemporaryDirectory() as folder, patch.dict(os.environ, FACE_MODEL_DIR=folder):
            res = extract_face_feature(np.zeros((100, 100, 3), np.uint8))
            self.assertEqual(res["status"], "model_error")
            self.assertIn("FACE_MODEL_DIR", res["message"])

    def test_real_models_with_blank_input(self):
        engine = get_engine()
        embedding = engine.recognizer.feature(np.zeros((112, 112, 3), np.uint8))
        self.assertEqual(embedding.size, 128)
        self.assertTrue(np.isfinite(embedding).all())
        for shape in [(240, 320), (480, 640, 4), (2, 2, 3)]:
            result = recognize_face(np.zeros(shape, np.uint8), {}, return_images=True)
            self.assertEqual(result["status"], "no_face")
            self.assertEqual(result["face_count"], 0)
            self.assertIsNone(result["aligned"])


@unittest.skipUnless(A.is_file() and B.is_file(), "请按接口说明准备两张可选样例图片")
class TestPhotos(unittest.TestCase):
    def test_close_up_camera_portrait(self):
        # 从公开样例模拟近距离竖拍，单次长边 1280 检测会漏掉这张大脸。
        portrait = cv2.resize(decode_image(A)[30:185, 161:285], (1024, 1280))
        enrolled = extract_face_feature(A)["feature"]
        result = recognize_face(portrait, {"001": [enrolled]}, return_images=True)
        self.assertEqual(result["status"], "matched")
        self.assertEqual(result["face_count"], 1)
        self.assertEqual(result["aligned"].shape, (112, 112, 3))
        detected = result["faces"][0]
        x, y, w, h = detected["bbox"]
        self.assertTrue(x < 512 < x + w and y < 800 < y + h)
        # 样例鼻尖约为 (220, 125)，应按裁剪、放大后的原图坐标返回。
        np.testing.assert_allclose(detected["landmarks"][2], (487, 785), atol=90)

    def test_feature_inputs(self):
        data = A.read_bytes()
        original = decode_image(A)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "样例照片.png"
            path.write_bytes(data)
            for item in (path, str(path), data, BytesIO(data), original):
                r = extract_face_feature(item, return_images=True)
                self.assertEqual(r["status"], "extracted")
                self.assertEqual(len(r["feature"]), 128)
                self.assertAlmostEqual(np.linalg.norm(r["feature"]), 1, places=5)
                self.assertEqual(len(r["faces"][0]["landmarks"]), 5)
                self.assertEqual(r["aligned"].shape, (112, 112, 3))
                self.assertEqual(r["annotated"].shape, original.shape)
            np.testing.assert_array_equal(original, decode_image(A))

    def test_recognize_and_json_roundtrip(self):
        feature = extract_face_feature(A)["feature"]
        db = json.loads(json.dumps({"001": [feature]}, allow_nan=False))
        positive = recognize_face(cv2.flip(decode_image(A), 1), db)
        self.assertEqual(positive["member_id"], "001")
        self.assertNotIn("feature", positive)
        json.dumps(positive, allow_nan=False)
        negative = recognize_face(B, db)
        self.assertEqual(negative["status"], "unknown")
        self.assertIsNone(negative["member_id"])
        db["002"] = [extract_face_feature(B)["feature"]]
        self.assertEqual(recognize_face(B, db)["member_id"], "002")

    def test_multiple_faces(self):
        both = np.hstack((decode_image(A), cv2.resize(decode_image(B), (512, 512))))
        result = extract_face_feature(both)
        self.assertEqual(result["status"], "multiple_faces")
        self.assertEqual(result["face_count"], 2)
        self.assertIsNone(result["feature"])

    def test_large_image_boxes(self):
        large = cv2.resize(decode_image(A), (2048, 2048))
        result = extract_face_feature(large, return_images=True)
        self.assertEqual(result["annotated"].shape, large.shape)
        x, y, w, h = result["faces"][0]["bbox"]
        self.assertTrue(x < 880 < x + w and y < 460 < y + h)

    def test_parallel_calls(self):
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(extract_face_feature, [A, B, A, B]))
        for one, two in zip(results[:2], results[2:]):
            np.testing.assert_allclose(one["feature"], two["feature"], atol=1e-5)


if __name__ == "__main__":
    unittest.main()
