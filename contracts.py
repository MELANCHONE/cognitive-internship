"""成员库、单路算法和集成层共用的数据结构与异常。

TypedDict 用于说明字典字段和辅助编辑器检查，不会自动校验运行时数据；
算法返回值的实际检查由 integration.py 完成。
"""

from typing import Any, Literal, TypedDict

# 两种算法共用成员编号，通过 modality 区分各自的特征模板。
Modality = Literal["face", "fingerprint"]


class RecognitionResult(TypedDict):
    """单路算法结果；多输入判断使用外层 InputRecognitionResult。"""

    status: Literal["matched", "unknown", "invalid"]  # 已匹配 / 未匹配 / 无效输入。
    member_id: str | None  # 只有 matched 状态允许提供成员身份。
    name: str | None
    score: float | None  # 未计算时为 None；不是身份正确概率。
    metric: str | None  # 说明分数含义，避免把人脸和指纹分数直接比较。
    message: str  # 界面可直接展示的简短说明。
    visualization_path: str | None  # 算法生成的标注图或匹配图路径。


class InputRecognitionResult(TypedDict):
    """GUI 统一输入结果；各路保留独立分数，外层只给身份结论。"""

    mode: Literal["face", "fingerprint", "combined"]
    status: Literal["matched", "unknown", "unconfirmed", "conflict", "invalid", "error"]
    member_id: str | None
    name: str | None
    message: str
    face_result: RecognitionResult | None
    fingerprint_result: RecognitionResult | None
    errors: dict[str, str]


class RejectedSample(TypedDict):
    """登记中被拒绝的一张图片及原因。"""

    path: str
    reason: str


class EnrollmentResult(TypedDict):
    """一次批量登记的汇总；保存成功数应与实际新增模板索引数一致。"""

    member_id: str
    modality: Modality
    saved_count: int  # 已保存特征文件并写入索引的样本数量。
    rejected: list[RejectedSample]
    message: str


class MemberRecord(TypedDict):
    """成员基本资料；member_id 是稳定主键，改名时保持不变。"""

    member_id: str
    name: str
    created_at: str  # 带时区的 UTC ISO 格式时间。


class TemplateRecord(TypedDict):
    """模板索引查询结果；文件保存在磁盘，数据库记录其关联与路径。"""

    template_id: str
    member_id: str
    name: str  # 查询时从成员表关联取得，因此反映最新姓名。
    modality: Modality
    template_path: str  # 对外返回绝对路径，数据库内部保存项目相对路径。
    source_image_path: str
    metadata: dict[str, Any]  # 模型名、预处理版本、维数等可 JSON 序列化的信息。


class RecognitionError(RuntimeError):
    """系统或运行故障的基类，由界面捕获，不应转成“组外成员”。"""


class ModelLoadError(RecognitionError):
    """模型文件缺失、损坏或加载失败。"""

    pass


class GalleryEmptyError(RecognitionError):
    """当前识别方式尚无可用的已登记模板。"""

    pass


class StorageError(RecognitionError):
    """数据库或文件存储失败，也用于报告无效的存储记录。"""

    pass


class InvalidImageError(ValueError):
    """图片无法读取、解码，或输入数组格式不符合要求。"""

    pass


class AlgorithmNotReadyError(RecognitionError):
    """算法模块、入口函数缺失，或仍是未实现的占位接口。"""

    pass


class AlgorithmContractError(RecognitionError):
    """算法返回字段、身份或登记数量违反公共接口约定。"""

    pass
