"""Project paths and acquisition settings; no recognition thresholds guessed."""

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
DATA_DIR = PROJECT_ROOT / "data"
DB_PATH = DATA_DIR / "members.db"
MODEL_DIR = PROJECT_ROOT / "models"
YUNET_MODEL_PATH = MODEL_DIR / "face_detection_yunet_2026may.onnx"
SFACE_MODEL_PATH = MODEL_DIR / "face_recognition_sface_2021dec.onnx"

CAMERA_INDEX = 0
CAMERA_TIMEOUT_SECONDS = 5.0
FINGERPRINT_INDEX = 0
FINGERPRINT_TIMEOUT_SECONDS = 10.0
# PowerShell: $env:ZKFP_DLL_PATH = 'C:\path\to\x64\libzkfp.dll'
ZKFP_DLL_PATH = os.environ.get("ZKFP_DLL_PATH") or None
