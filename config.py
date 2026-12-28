"""公共路径配置：成员库、模板和算法模块都从这里取得项目位置。"""

from pathlib import Path

# 基于本文件定位项目，避免从不同终端目录启动时读写到错误位置。
PROJECT_ROOT = Path(__file__).resolve().parent
DATA_DIR = PROJECT_ROOT / "data"  # 可共享的项目数据目录，临时文件另行忽略。
DB_PATH = DATA_DIR / "members.db"  # SQLite 成员资料和模板索引。
MODEL_DIR = PROJECT_ROOT / "models"
# 这里只声明模型路径；模型下载、加载和推理由人脸模块负责。
YUNET_MODEL_PATH = MODEL_DIR / "face_detection_yunet_2026may.onnx"
SFACE_MODEL_PATH = MODEL_DIR / "face_recognition_sface_2021dec.onnx"
