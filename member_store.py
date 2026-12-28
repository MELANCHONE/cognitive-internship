"""SQLite members, algorithm-template indexes and captured source images."""

from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
from uuid import uuid4

import numpy as np

import config
from contracts import CaptureRecord, MemberRecord, StorageError, TemplateRecord
from image_utils import write_image

_SCHEMA = """
CREATE TABLE IF NOT EXISTS members (
    member_id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS templates (
    template_id TEXT PRIMARY KEY,
    member_id TEXT NOT NULL REFERENCES members(member_id),
    modality TEXT NOT NULL CHECK (modality IN ('face', 'fingerprint')),
    template_path TEXT NOT NULL UNIQUE, source_image_path TEXT NOT NULL,
    metadata TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS captures (
    capture_id TEXT PRIMARY KEY,
    member_id TEXT REFERENCES members(member_id),
    modality TEXT NOT NULL CHECK (modality IN ('face', 'fingerprint')),
    source TEXT NOT NULL, image_path TEXT NOT NULL UNIQUE,
    metadata TEXT NOT NULL, created_at TEXT NOT NULL
);
"""


@contextmanager
def _connection():
    connection = None
    try:
        config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(config.DB_PATH, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.executescript(_SCHEMA)
        with connection:
            yield connection
    except (sqlite3.Error, OSError) as error:
        raise StorageError(f"成员数据库操作失败：{error}") from error
    finally:
        if connection is not None:
            connection.close()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _check_id(member_id: str) -> None:
    if not isinstance(member_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", member_id):
        raise ValueError("成员编号限 1～32 位字母、数字、下划线或短横线，例如 001。")


def _check_modality(modality: str) -> None:
    if modality not in {"face", "fingerprint"}:
        raise ValueError("识别方式仅支持 face 或 fingerprint。")


def _metadata_json(metadata: dict) -> str:
    if not isinstance(metadata, dict):
        raise ValueError("metadata 必须是字典。")
    try:
        return json.dumps(metadata, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as error:
        raise ValueError("metadata 必须由可保存为 JSON 的有限数值和普通数据组成。") from error


def _relative(path: str | Path) -> str:
    path = Path(path).resolve()
    if not path.is_relative_to(config.DATA_DIR.resolve()):
        raise ValueError("成员文件必须保存在项目 data 目录内。")
    return path.relative_to(config.PROJECT_ROOT.resolve()).as_posix()


def _absolute(relative_path: str) -> str:
    path = (config.PROJECT_ROOT / relative_path).resolve()
    if not path.is_relative_to(config.DATA_DIR.resolve()):
        raise StorageError("数据库中的文件路径超出了 data 目录。")
    return str(path)


def _require_member(connection, member_id: str) -> None:
    _check_id(member_id)
    if connection.execute("SELECT 1 FROM members WHERE member_id = ?", (member_id,)).fetchone() is None:
        raise ValueError(f"成员不存在：{member_id}，请先创建成员。")


def init_db() -> None:
    with _connection():
        pass


def create_member(member_id: str, name: str) -> MemberRecord:
    _check_id(member_id)
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 64:
        raise ValueError("姓名必须为 1～64 个字符。")
    member = {"member_id": member_id, "name": name.strip(), "created_at": _now()}
    with _connection() as connection:
        try:
            connection.execute(
                "INSERT INTO members(member_id, name, created_at) VALUES (?, ?, ?)",
                (member_id, member["name"], member["created_at"]),
            )
        except sqlite3.IntegrityError as error:
            raise ValueError(f"成员编号已存在：{member_id}") from error
    return member


def get_member(member_id: str) -> MemberRecord | None:
    _check_id(member_id)
    with _connection() as connection:
        row = connection.execute("SELECT * FROM members WHERE member_id = ?", (member_id,)).fetchone()
    return dict(row) if row else None


def list_members() -> list[MemberRecord]:
    with _connection() as connection:
        return [dict(row) for row in connection.execute("SELECT * FROM members ORDER BY member_id")]


def new_template_path(member_id: str, modality: str) -> Path:
    _check_modality(modality)
    with _connection() as connection:
        _require_member(connection, member_id)
    directory = config.DATA_DIR / "templates" / member_id / modality
    try:
        directory.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise StorageError("无法创建模板目录。") from error
    return (directory / f"{uuid4().hex}.npz").resolve()


def add_template(member_id: str, modality: str, template_path: str | Path,
                 source_image_path: str | Path, metadata: dict) -> str:
    _check_modality(modality)
    template_path, source_image_path = Path(template_path).resolve(), Path(source_image_path).resolve()
    if template_path.suffix.lower() != ".npz" or not template_path.is_file():
        raise ValueError("请先写入 .npz 特征模板文件。")
    if not source_image_path.is_file():
        raise ValueError("登记源图片不存在。")
    template_relative, source_relative = _relative(template_path), _relative(source_image_path)
    expected = (config.DATA_DIR / "templates" / member_id / modality).resolve()
    if not template_path.is_relative_to(expected):
        raise ValueError("模板路径与成员编号或识别方式不一致。")
    encoded_metadata = _metadata_json(metadata)
    template_id = uuid4().hex
    with _connection() as connection:
        _require_member(connection, member_id)
        connection.execute(
            "INSERT INTO templates VALUES (?, ?, ?, ?, ?, ?, ?)",
            (template_id, member_id, modality, template_relative, source_relative, encoded_metadata, _now()),
        )
    return template_id


def list_templates(modality: str) -> list[TemplateRecord]:
    _check_modality(modality)
    with _connection() as connection:
        rows = connection.execute(
            "SELECT t.template_id, t.member_id, m.name, t.modality, t.template_path, "
            "t.source_image_path, t.metadata FROM templates t JOIN members m "
            "ON t.member_id = m.member_id WHERE t.modality = ? ORDER BY t.created_at, t.template_id",
            (modality,),
        ).fetchall()
    records = []
    for row in rows:
        record = dict(row)
        record["template_path"] = _absolute(record["template_path"])
        record["source_image_path"] = _absolute(record["source_image_path"])
        record["metadata"] = json.loads(record["metadata"])
        records.append(record)
    return records


def save_capture(member_id: str | None, modality: str, image: np.ndarray,
                 source: str, metadata: dict | None = None) -> CaptureRecord:
    """Save a source image only; this does not enroll an algorithm template."""
    _check_modality(modality)
    if source not in {"camera", "zkfinger", "upload"}:
        raise ValueError("采集来源必须是 camera、zkfinger 或 upload。")
    metadata = {} if metadata is None else metadata
    encoded_metadata = _metadata_json(metadata)
    path = None
    try:
        with _connection() as connection:
            if member_id is not None:
                _require_member(connection, member_id)
            capture_id = uuid4().hex
            directory = (config.DATA_DIR / "enrollment" / member_id / modality
                         if member_id is not None else config.DATA_DIR / "outputs" / "captures" / modality)
            path = (directory / f"{capture_id}.png").resolve()
            write_image(path, image)
            created_at = _now()
            connection.execute(
                "INSERT INTO captures VALUES (?, ?, ?, ?, ?, ?, ?)",
                (capture_id, member_id, modality, source, _relative(path), encoded_metadata, created_at),
            )
    except Exception:
        if path is not None:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        raise
    return {"capture_id": capture_id, "member_id": member_id, "modality": modality,
            "source": source, "image_path": str(path), "metadata": metadata, "created_at": created_at}


def list_captures(member_id: str | None = None, modality: str | None = None) -> list[CaptureRecord]:
    conditions, parameters = [], []
    if member_id is not None:
        _check_id(member_id)
        conditions.append("member_id = ?")
        parameters.append(member_id)
    if modality is not None:
        _check_modality(modality)
        conditions.append("modality = ?")
        parameters.append(modality)
    query = "SELECT * FROM captures"
    if conditions:
        query += " WHERE " + " AND ".join(conditions)
    query += " ORDER BY created_at DESC, capture_id"
    with _connection() as connection:
        rows = connection.execute(query, parameters).fetchall()
    records = []
    for row in rows:
        record = dict(row)
        record["image_path"] = _absolute(record["image_path"])
        record["metadata"] = json.loads(record["metadata"])
        records.append(record)
    return records
