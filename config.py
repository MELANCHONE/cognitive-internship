"""Shared project and model paths."""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
DATA_DIR = PROJECT_ROOT / "data"
DB_PATH = DATA_DIR / "members.db"
MODEL_DIR = PROJECT_ROOT / "models"
YUNET_MODEL_PATH = MODEL_DIR / "face_detection_yunet_2026may.onnx"
SFACE_MODEL_PATH = MODEL_DIR / "face_recognition_sface_2021dec.onnx"
