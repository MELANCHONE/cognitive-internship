"""图片解码与 OpenCV YuNet / SFace 推理。模型只从本地读取。"""

from functools import lru_cache
import os
from pathlib import Path
from threading import Lock

import cv2
import numpy as np
import config

ROOT = config.PROJECT_ROOT
DEFAULT_MODELS = Path(__file__).resolve().parents[3] / "models" / "cognitive-internship"
YUNET = Path("face_detection_yunet/face_detection_yunet_2026may.onnx")
SFACE = Path("face_recognition_sface/face_recognition_sface_2021dec.onnx")
MAX_SIDE = 1280
RETRY_SIDES = (640, 320)
DETECTION_SCORE = 0.85


def decode_image(source):
    """返回 BGR uint8 图片。对中文路径用 Python 读字节，避免依赖 imread 路径编码。"""
    if isinstance(source, (str, os.PathLike)):
        source = Path(source).read_bytes()
    elif hasattr(source, "getvalue"):
        source = source.getvalue()
    if isinstance(source, (bytes, bytearray, memoryview)):
        source = cv2.imdecode(np.frombuffer(source, np.uint8), cv2.IMREAD_COLOR)
    if not isinstance(source, np.ndarray) or source.dtype != np.uint8 or not source.size:
        raise ValueError("图片无效")
    if source.ndim == 2 or (source.ndim == 3 and source.shape[2] == 1):
        return cv2.cvtColor(source, cv2.COLOR_GRAY2BGR)
    if source.ndim == 3 and source.shape[2] == 4:
        return cv2.cvtColor(source, cv2.COLOR_BGRA2BGR)
    if source.ndim == 3 and source.shape[2] == 3:
        return np.ascontiguousarray(source)
    raise ValueError("图片通道数无效")


def _model_bytes(path):
    if not path.is_file():
        raise FileNotFoundError(f"找不到 {path.name}，请检查模型目录或 FACE_MODEL_DIR。")
    return np.fromfile(path, np.uint8)


class FaceEngine:
    def __init__(self, yunet, sface):
        # 使用内存方式加载，以兼容 Windows 中文目录。
        self.detector = cv2.FaceDetectorYN.create(
            "onnx", _model_bytes(yunet), np.empty(0, np.uint8),
            (320, 320), DETECTION_SCORE, 0.3, 5000,
        )
        self.recognizer = cv2.FaceRecognizerSF.create(
            "onnx", _model_bytes(sface), np.empty(0, np.uint8)
        )
        self.lock = Lock()

    def _detect(self, image):
        """持锁调用。只有完全漏检时才缩小重试，保留首次检测到的所有人脸。"""
        height, width = image.shape[:2]
        long_side = max(width, height)
        for limit in (MAX_SIDE, *RETRY_SIDES):
            if limit != MAX_SIDE and long_side <= limit:
                continue  # 不放大或重复检测小图
            scale = min(1.0, limit / long_side)
            size = (round(width * scale), round(height * scale))
            if min(size) < 16:
                break
            small = image if scale == 1 else cv2.resize(image, size, interpolation=cv2.INTER_AREA)
            h, w = small.shape[:2]
            self.detector.setInputSize((w, h))
            _, faces = self.detector.detect(small)
            if faces is None or len(faces) == 0:
                continue
            # 将矩形框和 5 个关键点还原到原图坐标，使用原图进行对齐。
            faces[:, 0:14:2] *= width / w
            faces[:, 1:14:2] *= height / h
            return faces
        return []

    def analyze(self, image):
        # 同一进程内的 Streamlit 会话共享模型。改变输入尺寸和推理要一起加锁。
        with self.lock:
            faces = self._detect(image)
            if len(faces) != 1:
                return faces, None, None
            aligned = self.recognizer.alignCrop(image, faces[0])
            vector = self.recognizer.feature(aligned).reshape(-1).copy()
        norm = np.linalg.norm(vector)
        if vector.size != 128 or not np.isfinite(norm) or norm == 0:
            raise ValueError("模型输出特征无效")
        return faces, aligned, (vector / norm).tolist()


@lru_cache(maxsize=2)
def _load(yunet, sface):
    return FaceEngine(yunet, sface)


def get_engine():
    directory = os.environ.get("FACE_MODEL_DIR")
    if not directory and (config.YUNET_MODEL_PATH.exists() or config.SFACE_MODEL_PATH.exists()):
        return _load(config.YUNET_MODEL_PATH, config.SFACE_MODEL_PATH)
    directory = Path(directory or DEFAULT_MODELS).resolve()
    return _load(*(directory / model.name if (directory / model.name).is_file()
                   else directory / model for model in (YUNET, SFACE)))


def annotate(image, faces):
    """只在用于预览的副本上画框和五点。"""
    preview = image.copy()
    line = max(2, round(max(image.shape[:2]) / 500))
    for row in faces:
        x, y, w, h = np.rint(row[:4]).astype(int)
        cv2.rectangle(preview, (x, y), (x + w, y + h), (100, 220, 30), line)
        for point in np.rint(row[4:14]).astype(int).reshape(5, 2):
            cv2.circle(preview, tuple(point), line + 1, (0, 150, 255), -1)
    return preview
