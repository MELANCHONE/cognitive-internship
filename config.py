"""Shared project and model paths."""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
DATA_DIR = PROJECT_ROOT / "data"
DB_PATH = DATA_DIR / "members.db"
MODEL_DIR = PROJECT_ROOT / "models"
YUNET_MODEL_PATH = MODEL_DIR / "face_detection_yunet_2026may.onnx"
SFACE_MODEL_PATH = MODEL_DIR / "face_recognition_sface_2021dec.onnx"

# Initial fingerprint prototype settings, pending calibration on real development
# captures. These are similarity/geometry limits, never identity probabilities.
FINGERPRINT = {
    "preprocess_version": "gray-clahe-orb-v1",
    "max_dimension": 640,
    "min_dimension": 96,
    "min_contrast": 20.0,
    "min_sharpness": 25.0,
    "border": 12,
    "clahe_clip": 2.0,
    "clahe_grid": 8,
    "min_features": 40,
    "orb": {"nfeatures": 2000, "scaleFactor": 1.2, "nlevels": 8,
            "edgeThreshold": 15, "patchSize": 31, "fastThreshold": 10,
            "WTA_K": 2},
    "ratio_test": 0.75,
    "max_hamming": 64,
    "ransac_threshold": 3.0,
    "min_matches": 12,
    "min_inliers": 10,
    "min_inlier_ratio": 0.60,
    "min_coverage": 0.015,
    "min_scale": 0.80,
    "max_scale": 1.25,
    "max_rotation_degrees": 35.0,
    "min_member_margin": 0.04,
}
