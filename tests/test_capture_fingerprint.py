"""Capture call order/cleanup regression tests; no hardware or personal data."""

import ctypes as ct
import importlib.util
from pathlib import Path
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
