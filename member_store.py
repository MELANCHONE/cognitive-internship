"""成员资料与算法模板索引的统一存储入口。

SQLite 保存成员、文件路径和元数据，源图片及 NPZ 特征保存在 data/ 下。
界面和两位算法负责人调用本模块的公共函数，共用同一套成员编号。
"""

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

# IF NOT EXISTS 允许重复初始化，不会清空旧数据。
# templates 通过成员编号关联 members，一名成员可以拥有多个模板。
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
    """提供一次数据库操作所需的连接，并统一提交、回滚和关闭。

    正常退出提交业务写入，业务操作抛出异常时回滚；SQLite/文件系统故障
    转换为 StorageError，参数错误等其他异常继续交给调用方处理。
    """
    connection = None
    try:
        config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(config.DB_PATH, timeout=10)
        connection.row_factory = sqlite3.Row  # 查询结果可以按列名访问，再转为字典。
        connection.execute("PRAGMA foreign_keys = ON")  # 每个连接都需要启用外键约束。
        connection.executescript(_SCHEMA)
        with connection:  # 管理业务事务；连接本身仍由 finally 显式关闭。
            yield connection
    except (sqlite3.Error, OSError) as error:
        raise StorageError(f"成员数据库操作失败：{error}") from error
    finally:
        if connection is not None:
            connection.close()


def _now() -> str:
    """生成带 UTC 时区的创建时间，便于不同电脑记录同一时间口径。"""
    return datetime.now(timezone.utc).isoformat()


def _check_id(member_id: str) -> None:
    """限制编号格式；编号还会用于目录名，不能包含路径分隔符。"""
    if not isinstance(member_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", member_id):
        raise ValueError("成员编号限 1～32 位字母、数字、下划线或短横线，例如 001。")


def _check_modality(modality: str) -> None:
    """限制模板类别，避免两种算法的数据混入其他命名目录。"""
    if modality not in {"face", "fingerprint"}:
        raise ValueError("识别方式仅支持 face 或 fingerprint。")


def _metadata_json(metadata: dict) -> str:
    """把普通字典转换为 JSON，并拒绝不能序列化的数据及 NaN/Infinity。"""
    if not isinstance(metadata, dict):
        raise ValueError("metadata 必须是字典。")
    try:
        return json.dumps(metadata, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as error:
        raise ValueError("metadata 必须由可保存为 JSON 的有限数值和普通数据组成。") from error


def _relative(path: str | Path) -> str:
    """将 data/ 内文件转成项目相对路径，供数据库保存。"""
    path = Path(path).resolve()
    # 先解析实际路径再检查归属，避免通过 ../ 等路径跳出数据目录。
    if not path.is_relative_to(config.DATA_DIR.resolve()):
        raise ValueError("成员文件必须保存在项目 data 目录内。")
    return path.relative_to(config.PROJECT_ROOT.resolve()).as_posix()


def _absolute(relative_path: str) -> str:
    """恢复数据库中的路径，并再次检查数据目录边界。"""
    path = (config.PROJECT_ROOT / relative_path).resolve()
    if not path.is_relative_to(config.DATA_DIR.resolve()):
        raise StorageError("数据库中的文件路径超出了 data 目录。")
    return str(path)


def _require_member(connection, member_id: str) -> None:
    """在当前事务内确认成员存在；不存在时抛出 ValueError。"""
    _check_id(member_id)
    if connection.execute("SELECT 1 FROM members WHERE member_id = ?", (member_id,)).fetchone() is None:
        raise ValueError(f"成员不存在：{member_id}，请先创建成员。")


def init_db() -> None:
    """初始化目录及两张业务表；可在程序启动时重复调用。"""
    with _connection():
        pass


def create_member(member_id: str, name: str) -> MemberRecord:
    """创建成员并返回完整资料；编号重复或姓名不合法时抛出 ValueError。"""
    _check_id(member_id)
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 64:
        raise ValueError("姓名必须为 1～64 个字符。")
    member = {"member_id": member_id, "name": name.strip(), "created_at": _now()}
    with _connection() as connection:
        try:
            # 使用参数绑定传值，不把用户输入拼接到 SQL 文本中。
            connection.execute(
                "INSERT INTO members(member_id, name, created_at) VALUES (?, ?, ?)",
                (member_id, member["name"], member["created_at"]),
            )
        except sqlite3.IntegrityError as error:
            raise ValueError(f"成员编号已存在：{member_id}") from error
    return member


def get_member(member_id: str) -> MemberRecord | None:
    """按稳定编号查询一个成员；不存在时返回 None。"""
    _check_id(member_id)
    with _connection() as connection:
        row = connection.execute("SELECT * FROM members WHERE member_id = ?", (member_id,)).fetchone()
    return dict(row) if row else None


def list_members(keyword: str = "") -> list[MemberRecord]:
    """按编号或姓名做包含搜索，结果按编号排序；空关键词返回所有成员。"""
    if not isinstance(keyword, str):
        raise ValueError("搜索内容必须是字符串。")
    keyword = keyword.strip()
    with _connection() as connection:
        # instr 做字面包含匹配，关键词中的 % 等字符不会变成 LIKE 通配符。
        return [dict(row) for row in connection.execute(
            "SELECT * FROM members WHERE instr(member_id, ?) > 0 OR instr(name, ?) > 0 ORDER BY member_id",
            (keyword, keyword),
        )]


def update_member(member_id: str, name: str) -> MemberRecord:
    """修改姓名并返回更新资料，保留成员编号、创建时间及模板关联。"""
    _check_id(member_id)
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 64:
        raise ValueError("姓名必须为 1～64 个字符。")
    with _connection() as connection:
        _require_member(connection, member_id)
        connection.execute("UPDATE members SET name = ? WHERE member_id = ?", (name.strip(), member_id))
        return dict(connection.execute("SELECT * FROM members WHERE member_id = ?", (member_id,)).fetchone())


def delete_member(member_id: str, *, cascade: bool = False) -> bool:
    """删除成员资料，成功返回 True，成员已不存在则返回 False。

    默认拒绝删除仍有模板索引的成员；cascade=True 时先删除关联索引。
    两种模式都保留磁盘上的源图片和特征文件，不执行文件清理。
    """
    _check_id(member_id)
    with _connection() as connection:
        if connection.execute("SELECT 1 FROM members WHERE member_id = ?", (member_id,)).fetchone() is None:
            return False
        count = connection.execute("SELECT COUNT(*) FROM templates WHERE member_id = ?", (member_id,)).fetchone()[0]
        if count and not cascade:  # 显式确认级联前，不改变成员或模板记录。
            raise ValueError("成员仍有模板索引，请先移除模板索引或明确设置 cascade=True。")
        if cascade:
            connection.execute("DELETE FROM templates WHERE member_id = ?", (member_id,))
        # 兼容早期采集表：解除旧记录的成员引用，保留历史数据和源文件。
        # 这里只处理旧库关联，不提供或恢复任何设备采集功能。
        legacy = connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='captures'").fetchone()
        if legacy:
            connection.execute("UPDATE captures SET member_id = NULL WHERE member_id = ?", (member_id,))
        connection.execute("DELETE FROM members WHERE member_id = ?", (member_id,))
    return True


def archive_source_image(member_id: str, modality: str, source_path: str | Path) -> Path:
    """把已有图片读出并归档为新的 PNG，返回绝对路径，原文件不修改。

    供上传图片的登记流程调用；只归档源图，不提取特征或写入模板索引。
    """
    _check_modality(modality)
    with _connection() as connection:
        _require_member(connection, member_id)
    image = read_bgr(source_path)
    return write_image(
        config.DATA_DIR / "enrollment" / member_id / modality / f"{uuid4().hex}.png", image
    )


def new_template_path(member_id: str, modality: str) -> Path:
    """为已存在成员分配唯一的 .npz 路径，并创建其所属目录。

    此时不创建特征文件或数据库索引；算法写好文件后再调用 add_template。
    """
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
    """登记已有特征文件及源图关联，返回新的 template_id。

    顺序为检查文件/路径归属、验证 NPZ 结构、写入索引。错误模板和重复路径
    不会新增索引；实际特征提取和文件写入由算法模块负责。
    """
    _check_id(member_id)
    _check_modality(modality)
    template_path, source_image_path = Path(template_path).resolve(), Path(source_image_path).resolve()
    if template_path.suffix.lower() != ".npz" or not template_path.is_file():
        raise ValueError("请先写入 .npz 特征模板文件。")
    if not source_image_path.is_file():
        raise ValueError("登记源图片不存在。")
    # 数据库保存相对路径；模板还必须属于当前成员和识别方式的目录。
    template_relative, source_relative = _relative(template_path), _relative(source_image_path)
    expected = (config.DATA_DIR / "templates" / member_id / modality).resolve()
    if not template_path.is_relative_to(expected):
        raise ValueError("模板路径与成员编号或识别方式不一致。")
    validate_template_file(template_path, modality)  # 防止写入格式错误的特征索引。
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
    """查询某类模板，可按成员筛选；返回绝对路径和已解析的元数据字典。"""
    _check_modality(modality)
    if member_id is not None:
        _check_id(member_id)
    with _connection() as connection:
        # JOIN 读取当前成员姓名，改名后无需逐个修改模板记录。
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
    """只移除一个模板索引，保留图片和 NPZ；已不存在时返回 False。"""
    if not isinstance(template_id, str) or not re.fullmatch(r"[0-9a-f]{32}", template_id):
        raise ValueError("模板编号必须是系统生成的 32 位小写十六进制字符串。")
    with _connection() as connection:
        cursor = connection.execute("DELETE FROM templates WHERE template_id = ?", (template_id,))
        return cursor.rowcount > 0


def get_statistics() -> dict:
    """统计成员和两种模板的索引数量，供页面概览使用。

    索引数量不代表文件完好或算法可用，文件状态由 check_integrity 检查。
    """
    with _connection() as connection:
        member_count = connection.execute("SELECT COUNT(*) FROM members").fetchone()[0]
        counts = dict(connection.execute("SELECT modality, COUNT(*) FROM templates GROUP BY modality").fetchall())
    return {"member_count": member_count, "template_count": sum(counts.values()),
            "face_template_count": counts.get("face", 0),
            "fingerprint_template_count": counts.get("fingerprint", 0)}


def check_integrity() -> dict:
    """只读检查实际成员库，返回 ok、数量和 issues 问题列表。

    检查 SQLite 结构、外键、模板路径、文件存在性、NPZ 格式及元数据。
    不创建缺失数据库，不自动修复记录，也不验证算法识别准确率。
    """
    report = {"ok": False, "database": str(config.DB_PATH.resolve()),
              "member_count": 0, "template_count": 0, "issues": []}
    if not config.DB_PATH.is_file():
        report["issues"].append("数据库不存在，请先初始化成员库。")
        return report
    connection = None
    try:
        # 与普通 _connection 不同：mode=ro 从连接层禁止写库，也不会自动建表。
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
        # 每条模板独立检查，把多条问题汇总到同一份报告中。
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
