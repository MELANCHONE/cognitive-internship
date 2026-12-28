"""供界面与系统集成模块调用的公开接口。"""

from .face_api import extract_face_feature, recognize_face
from .matching import DEFAULT_MARGIN, DEFAULT_THRESHOLD, match_feature

__all__ = [
    "extract_face_feature", "recognize_face", "match_feature",
    "DEFAULT_THRESHOLD", "DEFAULT_MARGIN",
]
