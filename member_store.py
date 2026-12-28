"""SQLite member management and algorithm-template indexes."""

from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
from uuid import uuid4

import config
from contracts import MemberRecord, StorageError, TemplateRecord
from image_utils import read_bgr, write_image
from template_utils import validate_template_file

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


def list_members(keyword: str = "") -> list[MemberRecord]:
    if not isinstance(keyword, str):
        raise ValueError("搜索内容必须是字符串。")
    keyword = keyword.strip()
    with _connection() as connection:
        return [dict(row) for row in connection.execute(
            "SELECT * FROM members WHERE instr(member_id, ?) > 0 OR instr(name, ?) > 0 ORDER BY member_id",
            (keyword, keyword),
        )]


def update_member(member_id: str, name: str) -> MemberRecord:
    _check_id(member_id)
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 64:
        raise ValueError("姓名必须为 1～64 个字符。")
    with _connection() as connection:
        _require_member(connection, member_id)
        connection.execute("UPDATE members SET name = ? WHERE member_id = ?", (name.strip(), member_id))
        return dict(connection.execute("SELECT * FROM members WHERE member_id = ?", (member_id,)).fetchone())


def delete_member(member_id: str, *, cascade: bool = False) -> bool:
    """Delete member/index rows only. Source and template files are retained."""
    _check_id(member_id)
    with _connection() as connection:
        if connection.execute("SELECT 1 FROM members WHERE member_id = ?", (member_id,)).fetchone() is None:
            return False
        count = connection.execute("SELECT COUNT(*) FROM templates WHERE member_id = ?", (member_id,)).fetchone()[0]
        if count and not cascade:
            raise ValueError("成员仍有模板索引，请先移除模板索引或明确设置 cascade=True。")
        if cascade:
            connection.execute("DELETE FROM templates WHERE member_id = ?", (member_id,))
        # Compatibility with the retired acquisition schema: keep history and files.
        legacy = connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='captures'").fetchone()
        if legacy:
            connection.execute("UPDATE captures SET member_id = NULL WHERE member_id = ?", (member_id,))
        connection.execute("DELETE FROM members WHERE member_id = ?", (member_id,))
    return True


def archive_source_image(member_id: str, modality: str, source_path: str | Path) -> Path:
    """Copy an existing image into enrollment storage as a unique PNG."""
    _check_modality(modality)
    with _connection() as connection:
        _require_member(connection, member_id)
    image = read_bgr(source_path)
    return write_image(
        config.DATA_DIR / "enrollment" / member_id / modality / f"{uuid4().hex}.png", image
    )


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
    _check_id(member_id)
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
    validate_template_file(template_path, modality)
    encoded_metadata = _metadata_json(metadata)
    template_id = uuid4().hex
    with _connection() as connection:
        _require_member(connection, member_id)
        try:
            connection.execute(
                "INSERT INTO templates VALUES (?, ?, ?, ?, ?, ?, ?)",
                (template_id, member_id, modality, template_relative, source_relative, encoded_metadata, _now()),
            )
        except sqlite3.IntegrityError as error:
            raise ValueError("该模板路径已经登记，不能重复添加。") from error
    return template_id


def list_templates(modality: str, member_id: str | None = None) -> list[TemplateRecord]:
    _check_modality(modality)
    if member_id is not None:
        _check_id(member_id)
    with _connection() as connection:
        rows = connection.execute(
            "SELECT t.template_id, t.member_id, m.name, t.modality, t.template_path, "
            "t.source_image_path, t.metadata FROM templates t JOIN members m "
            "ON t.member_id = m.member_id WHERE t.modality = ? AND (? IS NULL OR t.member_id = ?) "
            "ORDER BY t.created_at, t.template_id",
            (modality, member_id, member_id),
        ).fetchall()
    records = []
    for row in rows:
        record = dict(row)
        record["template_path"] = _absolute(record["template_path"])
        record["source_image_path"] = _absolute(record["source_image_path"])
        try:
            record["metadata"] = json.loads(record["metadata"])
            if not isinstance(record["metadata"], dict):
                raise ValueError("metadata is not an object")
        except (ValueError, TypeError) as error:
            raise StorageError(f"模板 {record['template_id']} 的元数据无效。") from error
        records.append(record)
    return records


def delete_template(template_id: str) -> bool:
    """Remove an index, retaining the source image and NPZ file."""
    if not isinstance(template_id, str) or not re.fullmatch(r"[0-9a-f]{32}", template_id):
        raise ValueError("模板编号必须是系统生成的 32 位小写十六进制字符串。")
    with _connection() as connection:
        cursor = connection.execute("DELETE FROM templates WHERE template_id = ?", (template_id,))
        return cursor.rowcount > 0


def get_statistics() -> dict:
    with _connection() as connection:
        member_count = connection.execute("SELECT COUNT(*) FROM members").fetchone()[0]
        counts = dict(connection.execute("SELECT modality, COUNT(*) FROM templates GROUP BY modality").fetchall())
    return {"member_count": member_count, "template_count": sum(counts.values()),
            "face_template_count": counts.get("face", 0),
            "fingerprint_template_count": counts.get("fingerprint", 0)}


def check_integrity() -> dict:
    """Read-only inspection. Does not create, repair or migrate the database."""
    report = {"ok": False, "database": str(config.DB_PATH.resolve()),
              "member_count": 0, "template_count": 0, "issues": []}
    if not config.DB_PATH.is_file():
        report["issues"].append("数据库不存在，请先初始化成员库。")
        return report
    connection = None
    try:
        connection = sqlite3.connect(config.DB_PATH.resolve().as_uri() + "?mode=ro", uri=True)
        connection.row_factory = sqlite3.Row
        checks = [row[0] for row in connection.execute("PRAGMA quick_check")]
        if checks != ["ok"]:
            report["issues"].extend(checks)
        for row in connection.execute("PRAGMA foreign_key_check"):
            report["issues"].append(f"外键关联异常：table={row[0]}, rowid={row[1]}")
        report["member_count"] = connection.execute("SELECT COUNT(*) FROM members").fetchone()[0]
        rows = connection.execute("SELECT * FROM templates").fetchall()
        report["template_count"] = len(rows)
        for row in rows:
            try:
                _check_modality(row["modality"])
                template = Path(_absolute(row["template_path"]))
                source = Path(_absolute(row["source_image_path"]))
                if not template.is_file() or not source.is_file():
                    raise ValueError("模板或登记源图文件缺失")
                expected = (config.DATA_DIR / "templates" / row["member_id"] / row["modality"]).resolve()
                if not template.is_relative_to(expected):
                    raise ValueError("模板路径与成员或识别方式不一致")
                validate_template_file(template, row["modality"])
                if not isinstance(json.loads(row["metadata"]), dict):
                    raise ValueError("模板元数据不是字典")
            except (ValueError, StorageError, OSError) as error:
                report["issues"].append(f"模板 {row['template_id']}：{error}")
    except sqlite3.Error as error:
        report["issues"].append(f"数据库检查失败：{error}")
    finally:
        if connection is not None:
            connection.close()
    report["ok"] = not report["issues"]
    return report
