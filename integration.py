"""界面与单路算法之间的统一调用、校验入口。

算法负责人提供 face.py / fingerprint.py，本模块负责按需加载并检查其返回值。
当前实现的是单路 identify/enroll；GUI 双输入综合接口仍按分工文档另行实现。
"""

from importlib import import_module
import math
from numbers import Real
from pathlib import Path

import config
from contracts import (AlgorithmContractError, AlgorithmNotReadyError,
                       EnrollmentResult, RecognitionError, RecognitionResult)
import member_store

# 固定方式与模块的对应关系，界面不需要直接依赖算法内部结构。
_MODULES = {"face": "face", "fingerprint": "fingerprint"}
# 两路分数含义不同，校验时各自使用对应指标，不互相比较或平均。
_METRICS = {"face": "cosine_similarity", "fingerprint": "inlier_ratio"}


def _check_modality(modality):
    """校验调用方选择的算法方式。"""
    if not isinstance(modality, str) or modality not in _MODULES:
        raise ValueError("识别方式仅支持 face 或 fingerprint。")


def get_algorithm_status() -> dict:
    """仅报告源文件是否存在，不导入算法、不加载模型、不代表识别已就绪。"""
    return {modality: {"module": module, "source_present": (config.PROJECT_ROOT / f"{module}.py").is_file()}
            for modality, module in _MODULES.items()}


def _load(modality, operation):
    """按需取得算法入口；区分模块未提供、内部缺依赖和入口缺失。"""
    _check_modality(modality)
    module_name = _MODULES[modality]
    try:
        module = import_module(module_name)
    except ModuleNotFoundError as error:
        # error.name 等于目标模块才是尚未接入；否则是其内部依赖缺失。
        if error.name == module_name:
            raise AlgorithmNotReadyError(f"尚未接入 {module_name}.py，请由对应算法负责人提供。") from error
        raise RecognitionError(f"{module_name}.py 缺少依赖：{error.name}") from error
    except (ImportError, OSError, SyntaxError) as error:
        raise RecognitionError(f"无法加载 {module_name}.py：{error}") from error
    function = getattr(module, operation, None)
    if not callable(function):
        raise AlgorithmNotReadyError(f"{module_name}.py 尚未提供 {operation}()。")
    return function


def _invoke(function, *arguments):
    """调用真实算法，将占位函数的 NotImplementedError 统一为未就绪提示。"""
    try:
        return function(*arguments)
    except NotImplementedError as error:
        raise AlgorithmNotReadyError("该算法接口仍是占位实现，请联系对应负责人完成接入。") from error


def validate_recognition_result(result: dict, modality: str) -> RecognitionResult:
    """检查单路结果的字段、状态和分数，返回规范化后的浅拷贝。

    只验证接口数据，不替算法选择阈值；不符合约定时抛出
    AlgorithmContractError，防止把程序错误显示为业务识别结论。
    """
    _check_modality(modality)
    fields = {"status", "member_id", "name", "score", "metric", "message", "visualization_path"}
    if not isinstance(result, dict) or not fields.issubset(result):
        raise AlgorithmContractError("识别结果缺少公共接口规定的字段。")
    result = dict(result)  # 转换分数时不修改算法原先返回的字典。
    status = result["status"]
    if not isinstance(status, str) or status not in {"matched", "unknown", "invalid"}:
        raise AlgorithmContractError("识别状态必须为 matched、unknown 或 invalid。")
    if not isinstance(result["message"], str):
        raise AlgorithmContractError("message 必须是字符串。")
    # 只有匹配成功才能提供最终身份；unknown/invalid 的身份必须为空。
    if status == "matched":
        if not all(isinstance(result[key], str) and result[key].strip() for key in ("member_id", "name")):
            raise AlgorithmContractError("匹配成功时必须提供成员编号和姓名。")
        if result["score"] is None:
            raise AlgorithmContractError("匹配成功时必须提供算法分数。")
    elif result["member_id"] is not None or result["name"] is not None:
        raise AlgorithmContractError("未匹配或图片无效时不能返回成员身份。")
    score = result["score"]
    if score is not None:
        # Python bool 是 int 的子类，需要单独拒绝；NaN/Infinity 也不能作为分数。
        if isinstance(score, bool) or not isinstance(score, Real) or not math.isfinite(score):
            raise AlgorithmContractError("分数必须是有限数值。")
        score = float(score)  # 将 NumPy 等实数标量统一为普通 Python float。
        minimum = -1.0 if modality == "face" else 0.0
        if (not minimum <= score <= 1.0 or not isinstance(result["metric"], str)
                or result["metric"] != _METRICS[modality]):
            raise AlgorithmContractError("分数范围或指标名称与识别方式不一致。")
        result["score"] = score
    elif result["metric"] is not None:
        raise AlgorithmContractError("未计算分数时 metric 应为 None。")
    if status == "invalid" and score is not None:
        raise AlgorithmContractError("无效输入不应返回相似度分数。")
    visualization = result["visualization_path"]
    # 此处只检查路径字段格式，结果图片由算法模块实际生成。
    if visualization is not None and (not isinstance(visualization, str) or not visualization):
        raise AlgorithmContractError("visualization_path 必须是路径字符串或 None。")
    return result


def identify(modality: str, image_path: str | Path) -> RecognitionResult:
    """转发一次单路识别，再核对结果格式以及匹配身份是否仍在成员库中。

    算法或模型故障按异常向上传递，不会在此转换成 unknown。
    """
    function = _load(modality, "identify")
    result = validate_recognition_result(_invoke(function, image_path), modality)
    if result["status"] == "matched":
        # 及时发现算法写死姓名、缓存过期或返回已删除成员等联调问题。
        try:
            member = member_store.get_member(result["member_id"])
        except ValueError as error:
            raise AlgorithmContractError("算法返回了无效的成员编号。") from error
        if member is None or member["name"] != result["name"]:
            raise AlgorithmContractError("算法返回的身份与成员库不一致。")
    return result


def enroll(modality: str, member_id: str, image_paths: list[str | Path]) -> EnrollmentResult:
    """转发批量登记，并核对返回数量与实际新增模板索引。

    算法需按输入逐张保存或拒绝，并同步完成后再返回。若算法中途失败，
    其已写入的文件/索引不会被本层自动回滚，重试前应先查询现有记录。
    """
    _check_modality(modality)
    if member_store.get_member(member_id) is None:
        raise ValueError("请先创建成员。")
    if not isinstance(image_paths, list) or not image_paths:
        raise ValueError("请提供非空图片路径列表。")
    if any(not isinstance(path, (str, Path)) for path in image_paths):
        raise ValueError("图片列表中的元素必须是路径字符串或 Path。")
    function = _load(modality, "enroll")
    # 保存登记前的索引集合，用于校验本次实际增加了哪些模板。
    before = {item["template_id"] for item in member_store.list_templates(modality, member_id)}
    result = _invoke(function, member_id, image_paths)
    fields = {"member_id", "modality", "saved_count", "rejected", "message"}
    if not isinstance(result, dict) or not fields.issubset(result):
        raise AlgorithmContractError("登记结果缺少公共接口规定的字段。")
    saved, rejected = result["saved_count"], result["rejected"]
    # type(saved) is int 也会排除 bool，避免把 True 当作成功登记 1 张。
    if (result["member_id"] != member_id or result["modality"] != modality
            or type(saved) is not int or saved < 0 or not isinstance(rejected, list)
            or not isinstance(result["message"], str)):
        raise AlgorithmContractError("登记结果的身份、数量或数据类型无效。")
    if any(not isinstance(item, dict) or not all(isinstance(item.get(key), str) for key in ("path", "reason"))
           for item in rejected):
        raise AlgorithmContractError("rejected 必须包含 path 和 reason 字符串。")
    if saved + len(rejected) != len(image_paths):  # 每个输入样本都应有明确去向。
        raise AlgorithmContractError("登记成功与拒绝数量之和应等于输入图片数。")
    after = {item["template_id"] for item in member_store.list_templates(modality, member_id)}
    # 不允许登记操作移除旧索引，也不接受“仅返回成功但没有实际写入”。
    if not before.issubset(after) or len(after - before) != saved:
        raise AlgorithmContractError("登记返回数量与实际新增模板索引数量不一致。")
    return dict(result)
