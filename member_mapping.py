"""将人脸原始目录编号转换为用户确认的统一成员编号。"""
import json
from pathlib import Path

import config

IDS = ("001", "002", "003", "004", "005")


def face_member_mapping(path: Path | None = None) -> dict[str, str]:
    path = path if path is not None else config.DATA_DIR / "member_id_map.json"
    if not path.is_file():
        return {mid: mid for mid in IDS}
    try:
        content = json.loads(path.read_text(encoding="utf-8"))
        mapping = content["face_raw_to_member"]
        if (content.get("confirmed_by") != "user"
                or content.get("canonical_ids") != "fingerprint"
                or not isinstance(mapping, dict)
                or set(mapping) != set(IDS)
                or not all(isinstance(value, str) for value in mapping.values())
                or set(mapping.values()) != set(IDS)):
            raise ValueError("需要经用户确认的五人一一对应映射。")
        return mapping
    except (OSError, ValueError, TypeError, KeyError) as error:
        raise ValueError(f"成员编号映射无效：{path}") from error
