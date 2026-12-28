import ctypes
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np
import cv2

import config
from contracts import DeviceError, DeviceNotFoundError, DeviceTimeoutError, InvalidImageError
from devices.camera import Camera
from devices.zkfinger import FingerprintReader
from image_utils import read_bgr, write_image
import member_store


class IsolatedStore(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        for name, value in {"PROJECT_ROOT": self.root, "DATA_DIR": self.root / "data",
                            "DB_PATH": self.root / "data" / "members.db"}.items():
            patcher = patch.object(config, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        member_store.init_db()


class StoreTests(IsolatedStore):
    def test_members_persist_across_connections_and_duplicate_does_not_overwrite(self):
        member_store.create_member("001", "测试成员")
        member_store.init_db()
        with self.assertRaises(ValueError):
            member_store.create_member("001", "其他姓名")
        self.assertEqual(member_store.get_member("001")["name"], "测试成员")
        self.assertEqual(len(member_store.list_members()), 1)

    def test_invalid_identifier_and_empty_name_are_rejected(self):
        for identifier, name in [("../outside", "测试"), ("001", " "), ("", "测试")]:
            with self.subTest(identifier=identifier), self.assertRaises(ValueError):
                member_store.create_member(identifier, name)

    def test_grayscale_capture_is_linked_to_member_but_is_not_a_template(self):
        member_store.create_member("001", "测试成员")
        image = np.arange(48, dtype=np.uint8).reshape(6, 8)
        record = member_store.save_capture("001", "fingerprint", image, "zkfinger", {"width": 8})
        self.assertTrue(Path(record["image_path"]).is_file())
        self.assertEqual(read_bgr(record["image_path"]).shape, (6, 8, 3))
        stored = member_store.list_captures("001", "fingerprint")
        self.assertEqual(stored[0]["metadata"], {"width": 8})
        self.assertEqual(member_store.list_templates("fingerprint"), [])
        with member_store._connection() as connection:
            relative = connection.execute("SELECT image_path FROM captures").fetchone()[0]
        self.assertFalse(Path(relative).is_absolute())

    def test_unknown_member_cannot_create_capture_or_template(self):
        with self.assertRaises(ValueError):
            member_store.save_capture("001", "face", np.zeros((8, 8, 3), np.uint8), "camera")
        with self.assertRaises(ValueError):
            member_store.new_template_path("001", "face")
        self.assertEqual(member_store.list_captures(), [])

    def test_template_round_trip_preserves_identity_paths_and_metadata(self):
        member_store.create_member("001", "测试成员")
        source = member_store.save_capture("001", "face", np.zeros((8, 8, 3), np.uint8), "camera")
        template = member_store.new_template_path("001", "face")
        np.savez_compressed(template, embedding=np.ones(4, dtype=np.float32))
        identifier = member_store.add_template("001", "face", template, source["image_path"],
                                               {"model": "test", "dimension": 4})
        result = member_store.list_templates("face")[0]
        self.assertEqual(result["template_id"], identifier)
        self.assertEqual(result["name"], "测试成员")
        self.assertEqual(result["template_path"], str(template))
        self.assertEqual(result["metadata"]["dimension"], 4)
        self.assertEqual(member_store.list_templates("fingerprint"), [])

    def test_template_for_another_member_cannot_be_mislabelled(self):
        for identifier in ("001", "002"):
            member_store.create_member(identifier, identifier)
        source = member_store.save_capture("001", "face", np.zeros((8, 8, 3), np.uint8), "camera")
        template = member_store.new_template_path("001", "face")
        np.savez_compressed(template, embedding=np.ones(4, dtype=np.float32))
        with self.assertRaises(ValueError):
            member_store.add_template("002", "face", template, source["image_path"], {})

    def test_unicode_image_paths_and_invalid_files(self):
        path = self.root / "中文目录" / "图片.png"
        image = np.full((8, 9, 3), 127, np.uint8)
        write_image(path, image)
        np.testing.assert_array_equal(read_bgr(path), image)
        path.write_bytes(b"not an image")
        with self.assertRaises(InvalidImageError):
            read_bgr(path)


def fake_sdk(device_count=1, capture_result=0):
    def parameters(handle, code, buffer, size):
        value = 8 if code == 1 else 6
        for index, byte in enumerate(value.to_bytes(4, "little")):
            buffer[index] = byte
        ctypes.cast(size, ctypes.POINTER(ctypes.c_uint))[0] = 4
        return 0

    def acquire(handle, buffer, size):
        if capture_result == 0:
            for index in range(size):
                buffer[index] = index % 256
        return capture_result

    return SimpleNamespace(
        ZKFPM_Init=Mock(return_value=0), ZKFPM_Terminate=Mock(return_value=0),
        ZKFPM_GetDeviceCount=Mock(return_value=device_count),
        ZKFPM_OpenDevice=Mock(return_value=(1 << 40) + 123),
        ZKFPM_CloseDevice=Mock(return_value=0),
        ZKFPM_GetParameters=Mock(side_effect=parameters),
        ZKFPM_AcquireFingerprintImage=Mock(side_effect=acquire),
    )


class DeviceTests(unittest.TestCase):
    def test_fingerprint_image_shape_handle_width_and_resource_release(self):
        sdk = fake_sdk()
        with patch("devices.zkfinger._load_library", return_value=(sdk, None)):
            with FingerprintReader() as reader:
                image = reader.capture()
                self.assertIs(sdk.ZKFPM_OpenDevice.restype, ctypes.c_void_p)
                self.assertEqual(image.shape, (6, 8))
                self.assertEqual(int(image[-1, -1]), 47)
        sdk.ZKFPM_CloseDevice.assert_called_once_with((1 << 40) + 123)
        sdk.ZKFPM_Terminate.assert_called_once()

    def test_missing_device_terminates_sdk_and_releases_global_lock(self):
        sdk = fake_sdk(device_count=0)
        with patch("devices.zkfinger._load_library", return_value=(sdk, None)):
            for _ in range(2):
                with self.assertRaises(DeviceNotFoundError):
                    FingerprintReader().open()
        self.assertEqual(sdk.ZKFPM_Terminate.call_count, 2)
        sdk.ZKFPM_CloseDevice.assert_not_called()

    def test_image_timeout_is_not_reported_as_identity_unknown(self):
        sdk = fake_sdk(capture_result=-8)
        with patch("devices.zkfinger._load_library", return_value=(sdk, None)):
            with FingerprintReader() as reader:
                with patch("devices.zkfinger.time.monotonic", side_effect=[0, 0, 2]), \
                     patch("devices.zkfinger.time.sleep"):
                    with self.assertRaises(DeviceTimeoutError):
                        reader.capture(timeout_seconds=1)
        sdk.ZKFPM_CloseDevice.assert_called_once()

    def test_disconnected_reader_fails_immediately_and_closes(self):
        sdk = fake_sdk(capture_result=-3)
        with patch("devices.zkfinger._load_library", return_value=(sdk, None)):
            with self.assertRaises(DeviceNotFoundError):
                with FingerprintReader() as reader:
                    reader.capture()
        sdk.ZKFPM_CloseDevice.assert_called_once()

    def test_open_failure_cleans_up_handle(self):
        sdk = fake_sdk()
        sdk.ZKFPM_GetParameters.return_value = -5
        sdk.ZKFPM_GetParameters.side_effect = None
        with patch("devices.zkfinger._load_library", return_value=(sdk, None)):
            with self.assertRaises(DeviceError):
                FingerprintReader().open()
        sdk.ZKFPM_CloseDevice.assert_called_once()
        sdk.ZKFPM_Terminate.assert_called_once()

    def test_camera_failure_releases_capture(self):
        capture = Mock()
        capture.isOpened.return_value = False
        with patch("devices.camera.cv2.VideoCapture", return_value=capture):
            with self.assertRaises(DeviceNotFoundError):
                Camera(backend=0).open()
        capture.release.assert_called_once()

    def test_camera_driver_exception_becomes_device_error_and_releases(self):
        capture = Mock()
        capture.isOpened.return_value = True
        capture.read.side_effect = cv2.error("camera disconnected")
        with patch("devices.camera.cv2.VideoCapture", return_value=capture):
            with self.assertRaises(DeviceError):
                with Camera(backend=0) as camera:
                    camera.capture()
        capture.release.assert_called_once()

    def test_camera_timeout_and_success_both_release_device(self):
        capture = Mock()
        capture.isOpened.return_value = True
        capture.read.return_value = (False, None)
        with patch("devices.camera.cv2.VideoCapture", return_value=capture):
            with self.assertRaises(DeviceTimeoutError):
                with Camera(backend=0) as camera:
                    with patch("devices.camera.time.monotonic", side_effect=[0, 0, 2]), \
                         patch("devices.camera.time.sleep"):
                        camera.capture(timeout_seconds=1)
        capture.release.assert_called_once()
        capture.reset_mock()
        capture.read.return_value = (True, np.zeros((6, 8, 3), np.uint8))
        with patch("devices.camera.cv2.VideoCapture", return_value=capture):
            with Camera(backend=0) as camera:
                self.assertEqual(camera.capture().shape, (6, 8, 3))
        capture.release.assert_called_once()


class WorkbenchTests(IsolatedStore):
    def test_create_member_and_mock_camera_capture_through_page(self):
        from streamlit.testing.v1 import AppTest

        page_path = Path(__file__).resolve().parents[1] / "device_debug.py"
        page = AppTest.from_file(str(page_path)).run(timeout=15)
        self.assertEqual(len(page.exception), 0)
        page.text_input[0].set_value("001")
        page.text_input[1].set_value("测试成员")
        next(button for button in page.button if button.label == "创建成员").click().run()
        self.assertEqual(len(page.exception), 0)
        self.assertEqual(member_store.get_member("001")["name"], "测试成员")
        page.selectbox[0].set_value("001").run()
        camera = Mock()
        camera.__enter__ = Mock(return_value=camera)
        camera.__exit__ = Mock(return_value=False)
        camera.capture.return_value = np.zeros((6, 8, 3), np.uint8)
        with patch("devices.camera.Camera", return_value=camera):
            next(button for button in page.button if button.label == "采集并保存人脸源图").click().run()
        self.assertEqual(len(page.exception), 0)
        self.assertEqual(len(member_store.list_captures("001", "face")), 1)
        camera.__exit__.assert_called_once()


if __name__ == "__main__":
    unittest.main()
