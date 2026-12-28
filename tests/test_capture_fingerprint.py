"""Capture call order/cleanup regression tests; no hardware or personal data."""

import ctypes as ct
import importlib.util
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import numpy as np

spec = importlib.util.spec_from_file_location("capture_tool", Path(__file__).resolve().parents[1] / "scripts" / "capture_fingerprint.py")
capture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(capture)


class Function:
    def __init__(self, function):
        self.function = function

    def __call__(self, *args):
        return self.function(*args)


class FakeSDK:
    def __init__(self, *, fail_setup=False):
        self.calls = []
        def record(name, result):
            def call(*args):
                self.calls.append(name)
                return result
            return Function(call)
        self.ZKFPM_Init = record("init", 0)
        self.ZKFPM_Terminate = record("terminate", 0)
        self.ZKFPM_GetDeviceCount = record("count", 1)
        self.ZKFPM_OpenDevice = record("open", 123)
        self.ZKFPM_CloseDevice = record("close", 0)
        self.ZKFPM_DBInit = record("db_init", 456)
        self.ZKFPM_DBFree = record("db_free", 0)
        self.ZKFPM_SetParameters = record("set_2002", -4 if fail_setup else 0)
        def get(device, code, value, size):
            self.calls.append(f"get_{code}")
            data = (31 if code == 2004 else 64).to_bytes(4, "little")
            value[:] = data
            size._obj.value = 4
            return 0
        self.ZKFPM_GetParameters = Function(get)
        def acquire(device, image, size, template, template_size):
            self.calls.append("acquire_combined")
            ct.memset(image, 127, size)
            return 0
        self.ZKFPM_AcquireFingerprint = Function(acquire)


class CaptureTests(unittest.TestCase):
    def run_capture(self, sdk, event=None):
        with patch.object(capture.sys, "platform", "win32"), patch.object(capture.ct, "WinDLL", return_value=sdk, create=True):
            return capture.capture_image(event or threading.Event())

    def test_official_sequence_returns_copied_raw_frame_and_closes(self):
        sdk = FakeSDK()
        image = self.run_capture(sdk)
        self.assertEqual(image.shape, (64, 64))
        self.assertEqual(image.dtype, np.uint8)
        self.assertTrue((image == 127).all())
        self.assertTrue(image.flags.owndata)
        self.assertLess(sdk.calls.index("set_2002"), sdk.calls.index("acquire_combined"))
        self.assertIn("get_2004", sdk.calls)
        self.assertEqual(sdk.calls[-3:], ["db_free", "close", "terminate"])

    def test_failed_initialization_cleans_open_handles(self):
        sdk = FakeSDK(fail_setup=True)
        with self.assertRaises(capture.CaptureError):
            self.run_capture(sdk)
        self.assertEqual(sdk.calls[-3:], ["db_free", "close", "terminate"])
        self.assertNotIn("acquire_combined", sdk.calls)

    def test_cancel_closes_without_acquiring(self):
        sdk = FakeSDK()
        event = threading.Event()
        event.set()
        with self.assertRaises(capture.CaptureError):
            self.run_capture(sdk, event)
        self.assertNotIn("acquire_combined", sdk.calls)
        self.assertEqual(sdk.calls[-3:], ["db_free", "close", "terminate"])

    def test_batches_preserve_old_samples_and_save_lossless_frame(self):
        import cv2
        import json
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(capture.config, "PROJECT_ROOT", root), patch.object(capture.config, "DATA_DIR", root / "data"):
                image = np.arange(64 * 64, dtype=np.uint8).reshape(64, 64)
                old = capture.save_capture(image, "001", "enrollment", "右手食指")
                new = capture.save_capture(image, "001", "enrollment", "右手食指", "batch_new", "正放")
                self.assertTrue(old.is_file())
                self.assertNotEqual(old.parent, new.parent)
                self.assertEqual(new.parent, capture.capture_directory("001", "enrollment", "batch_new", "右手食指"))
                self.assertTrue(np.array_equal(cv2.imdecode(np.fromfile(new, dtype=np.uint8), 0), image))
                metadata = json.loads(new.with_suffix(".json").read_text(encoding="utf-8"))
                self.assertEqual(metadata["batch_id"], "batch_new")
                self.assertEqual(metadata["planned_pose"], "正放")
                with self.assertRaises(ValueError):
                    capture.capture_directory("001", "enrollment", "../../escape")

    def test_fingers_have_separate_folders_and_counts(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(capture.config, "PROJECT_ROOT", root), patch.object(capture.config, "DATA_DIR", root / "data"):
                image = np.full((64, 64), 127, np.uint8)
                right = capture.save_capture(image, "001", "enrollment", "右手食指", "round1")
                left = capture.save_capture(image, "001", "enrollment", "左手食指", "round1")
                capture.save_capture(image, "001", "enrollment", "左手食指", "round1")
                self.assertNotEqual(right.parent, left.parent)
                self.assertEqual(len(list(right.parent.glob("*.png"))), 1)
                self.assertEqual(len(list(left.parent.glob("*.png"))), 2)

    def test_legacy_organisation_copies_by_metadata_without_deleting(self):
        import json
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(capture.config, "PROJECT_ROOT", root), patch.object(capture.config, "DATA_DIR", root / "data"):
                old = capture.capture_directory("001", "enrollment", "round1")
                old.mkdir(parents=True)
                original = old / "sample.png"
                original.write_bytes(b"original image bytes")
                original.with_suffix(".json").write_text(json.dumps({
                    "member_id": "001", "purpose": "enrollment", "finger": "左手食指",
                }), encoding="utf-8")
                self.assertEqual(capture.organize_legacy_batch("round1"), 1)
                self.assertTrue(original.is_file())
                destination = capture.capture_directory("001", "enrollment", "round1", "左手食指") / original.name
                self.assertEqual(destination.read_bytes(), original.read_bytes())
                self.assertEqual(capture.organize_legacy_batch("round1"), 0)
                self.assertEqual(len(list(destination.parent.glob("*.png"))), 1)
