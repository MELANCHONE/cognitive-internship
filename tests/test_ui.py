"""使用临时成员库和合成图检查 UI，不读取真实样本或模型。"""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import cv2
import numpy as np
from streamlit.testing.v1 import AppTest

import config
import integration
import member_store


def result(mid=None, status="matched"):
    return dict(status=status, member_id=mid, name="成员" + mid if mid else None,
                message="测试", score=None, metric=None, visualization_path=None)


class UiTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        data = Path(temp.name)
        self.enterContext(patch.multiple(config, PROJECT_ROOT=data, DATA_DIR=data, DB_PATH=data / "members.db"))
        member_store.init_db()
        for mid in ("001", "002"):
            member_store.create_member(mid, "成员" + mid)
        self.image = cv2.imencode(".png", np.zeros((32, 32, 3), np.uint8))[1].tobytes()
        self.page = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"),
                                      default_timeout=15).run()
        self.enterContext(patch.object(integration, "identify_inputs", None, create=True))
        self.query = self.enterContext(patch.object(integration, "identify", return_value=result("001")))

    def click(self, label):
        next(b for b in self.page.button if b.label == label).click().run()
        self.assertFalse(self.page.exception or self.page.error)

    def upload(self, i):
        self.page.file_uploader[i].upload("样本.png", self.image, "image/png").run()
        self.assertFalse(self.page.exception or self.page.error)

    def html(self):
        return "".join(e.value for e in self.page.get("html"))

    def test_student_profile(self):
        self.click("成员管理")
        for field in self.page.text_input:
            if field.label == "学号":
                field.input("00081234")
            elif field.label == "专业":
                field.input("计算机科学与技术")
        self.click("保存学籍信息")
        self.click("身份识别")
        for inputs in ((0,), (1,), (0, 1)):
            for index in inputs:
                self.upload(index)
            self.click("开始识别")
            html = self.html()
            self.assertIn("学号　00081234", html)
            self.assertIn("专业　计算机科学与技术", html)
            self.assertNotIn("成员编号", html)
            self.assertNotIn("（001）", html)
            self.click("重置")
        self.query.return_value = result("002")
        self.upload(0)
        self.click("开始识别")
        self.assertIn("学号　未填写", self.html())
        self.assertNotIn("00081234", self.html())

    def test_empty_result_panel(self):
        self.assertIn("识别结果", self.html())
        self.assertIn('class="resultBlank"', self.html())
        self.upload(0)
        self.click("重置")
        self.assertIn("识别结果", self.html())
        self.assertIn('class="resultBlank"', self.html())
        self.assertFalse(any("未接入" in c.value or "无法读取" in c.value for c in self.page.caption))

    def test_no_examples(self):
        self.assertFalse(any("示例" in button.label for button in self.page.button))
        self.assertNotIn('class="identity matched"', self.html())
        self.assertNotIn('class="identity unknown"', self.html())
        self.query.assert_not_called()

    def test_unknown_card(self):
        self.query.return_value = result(status="unknown")
        for i in (0, 1):
            self.upload(i)
            self.click("开始识别")
            self.assertIn("非组内成员", self.html())
            self.assertIn('class="anonymous"', self.html())
            self.assertNotIn("成员001", self.html())
            self.click("重置")

    def test_no_animation_on_recognition(self):
        for inputs in ((0,), (1,), (0, 1)):
            with self.subTest(inputs=inputs):
                for i in inputs:
                    self.upload(i)
                self.click("开始识别")
                self.assertIn('class="identity matched"', self.html())
                self.assertIn("成员001", self.html())
                self.assertNotIn('class="resultBlank"', self.html())
                self.assertNotIn("animation:arrive", self.html())
                self.assertNotIn("lineScan", self.html())
                if 0 in inputs:
                    self.assertIn('class="portrait"', self.html())
                self.click("重置")

    def test_single_and_clear(self):
        for i, mode in enumerate(("face", "fingerprint")):
            self.upload(i)
            self.click("开始识别")
            self.assertEqual(self.query.call_args.args[0], mode)
            self.assertIn("成员001", self.html())
            self.assertFalse(self.query.call_args.args[1].exists())
            self.page.file_uploader[i].clear().run()
            self.assertNotIn("成员001", self.html())
        self.assertEqual(self.query.call_count, 2)

    def test_combined(self):
        self.upload(0)
        self.upload(1)
        cases = [
            (result("001"), result("001"), "综合识别通过"),
            (result("001"), result("002"), "人脸与指纹结果不一致"),
            (result("001"), result(status="unknown"), "综合验证未通过"),
            (result(status="unknown"), result(status="unknown"), "非组内成员"),
            (result(status="invalid"), result("001"), "输入无效"),
            (result("001"), RuntimeError("指纹模块缺失"), "识别服务异常"),
        ]
        for face, finger, expected in cases:
            def identify(mode, path):
                value = face if mode == "face" else finger
                if isinstance(value, Exception):
                    raise value
                return value

            with self.subTest(expected=expected):
                self.query.side_effect = identify
                self.click("开始识别")
                self.assertIn(expected, self.html())
                self.assertEqual('class="identity unknown"' in self.html(), expected == "非组内成员")
                self.assertEqual('class="identity matched"' in self.html(), expected == "综合识别通过")

    def test_fingerprint_uses_registered_portrait(self):
        photo = config.DATA_DIR / "enrollment" / "face.png"
        photo.parent.mkdir(parents=True, exist_ok=True)
        photo.write_bytes(self.image)
        self.upload(1)
        templates = [dict(member_id="001", source_image_path=str(photo))]
        with patch.object(member_store, "list_templates", return_value=templates):
            self.click("开始识别")
            self.assertIn('alt="登记照"', self.html())
            self.assertIn("成员001", self.html())

    def test_unified_entry(self):
        self.upload(0)
        final = dict(status="matched", mode="face", member_id="001", name="成员001",
                     face_result=result("001"), fingerprint_result=None, errors={}, message="通过")
        with patch.object(integration, "identify_inputs", return_value=final) as dispatch:
            self.click("开始识别")
            self.assertIn("成员001", self.html())
            dispatch.assert_called_once()
            self.assertIsNone(dispatch.call_args.kwargs["fingerprint_image_path"])
            self.query.assert_not_called()
