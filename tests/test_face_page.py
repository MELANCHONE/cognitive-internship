"""通过 Streamlit AppTest 执行页面交互，不需要打开浏览器。"""

from base64 import b64encode
import unittest
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path

import config
from streamlit.testing.v1 import AppTest

from face_core.engine import ROOT

SAMPLES = ROOT / "data/face_demo/samples"
A = SAMPLES / "astronaut.png"
B = SAMPLES / "grace_hopper.jpg"


@unittest.skipUnless(A.is_file() and B.is_file(), "未安装可选样例图片")
class TestFacePage(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        db = patch.object(config, "DB_PATH", Path(temp.name) / "members.db")
        db.start()
        self.addCleanup(db.stop)
        self.page = AppTest.from_file(str(ROOT / "demos/face_demo.py"), default_timeout=30).run()
        self.assertFalse(self.page.exception)

    def test_examples(self):
        app = self.page
        app.sidebar.radio[0].set_value("样例演示").run()
        self.assertIn("识别成功", app.success[0].value)
        for case, text in [("样例 B", "非组内成员"), ("双人合照", "多张人脸"), ("空白图片", "未检测到")]:
            app.main.radio[0].set_value(case).run()
            self.assertFalse(app.exception)
            self.assertIn(text, app.warning[0].value)

    def test_personal_session(self):
        app = self.page
        app.sidebar.radio[0].set_value("个人测试").run()
        app.text_input[0].set_value("001")
        app.file_uploader[0].upload("录入.png", A.read_bytes(), "image/png")
        app.button[0].click().run()
        self.assertIn("001", app.session_state["templates"])
        app.file_uploader[1].upload("query.jpg", B.read_bytes(), "image/jpeg").run()
        self.assertIn("非组内成员", app.warning[0].value)
        app.file_uploader[1].clear().upload("query.png", A.read_bytes(), "image/png").run()
        self.assertIn("001", app.success[0].value)
        app.button[1].click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state["templates"], {})

    def test_personal_camera_switch_clears_result(self):
        app = self.page
        app.sidebar.radio[0].set_value("个人测试").run()
        app.text_input[0].set_value("001")
        app.file_uploader[0].upload("sample.jpg", B.read_bytes(), "image/jpeg")
        app.button[0].click().run()
        app.main.radio[0].set_value("摄像头拍照").run()
        self.assertEqual(len(app.get("bidi_component")), 1)
        app.session_state["camera0"] = {"photo": b64encode(B.read_bytes()).decode("ascii")}
        app.run()
        self.assertIn("001", app.success[0].value)
        app.session_state["camera0"] = {"photo": ""}
        app.run()
        self.assertFalse(app.exception)
        self.assertFalse(app.success)
        self.assertFalse(app.metric)
