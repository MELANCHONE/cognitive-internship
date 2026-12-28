"""OpenCV camera adapter. No window or recognition algorithm is started here."""

import math
import os
import time

import cv2
import numpy as np

import config
from contracts import DeviceError, DeviceNotFoundError, DeviceTimeoutError


class Camera:
    def __init__(self, index: int = config.CAMERA_INDEX, backend: int | None = None):
        if index < 0:
            raise ValueError("摄像头索引不能为负数。")
        self.index = index
        self.backend = backend
        self._capture = None

    def open(self):
        if self._capture is not None:
            return self
        backends = ([self.backend] if self.backend is not None else
                    [cv2.CAP_DSHOW, cv2.CAP_MSMF] if os.name == "nt" else [cv2.CAP_ANY])
        for backend in backends:
            capture = None
            try:
                capture = cv2.VideoCapture(self.index, backend)
                if capture.isOpened():
                    self._capture = capture
                    return self
            except cv2.error:
                pass
            finally:
                if capture is not None and self._capture is not capture:
                    capture.release()
        raise DeviceNotFoundError(
            f"无法打开摄像头 {self.index}。请连接设备，并检查相机权限、设备索引及是否被其他程序占用。"
        )

    def capture(self, timeout_seconds: float = config.CAMERA_TIMEOUT_SECONDS) -> np.ndarray:
        if self._capture is None:
            raise DeviceError("请先打开摄像头。")
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("采集超时必须是正数。")
        deadline = time.monotonic() + timeout_seconds
        while time.monotonic() < deadline:
            try:
                success, frame = self._capture.read()
            except cv2.error as error:
                raise DeviceError("读取摄像头失败，请检查设备是否断开或驱动异常。") from error
            if success and frame is not None and frame.size:
                if frame.ndim == 2:
                    frame = cv2.cvtColor(frame, cv2.COLOR_GRAY2BGR)
                elif frame.ndim == 3 and frame.shape[2] == 4:
                    frame = cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)
                if frame.ndim != 3 or frame.shape[2] != 3 or frame.dtype != np.uint8:
                    raise DeviceError("摄像头返回了不支持的图片格式。")
                return frame.copy()
            time.sleep(0.03)
        raise DeviceTimeoutError("摄像头已打开，但未在规定时间内取得有效画面。")

    def close(self) -> None:
        if self._capture is not None:
            self._capture.release()
            self._capture = None

    def __enter__(self):
        return self.open()

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()
        return False
