"""Lazy algorithm adapters and contract validation for the final UI."""

from importlib import import_module
import math
from numbers import Real
from pathlib import Path

import config
from contracts import (AlgorithmContractError, AlgorithmNotReadyError,
                       EnrollmentResult, RecognitionError, RecognitionResult)
import member_store

_MODULES = {"face": "face", "fingerprint": "fingerprint"}
_METRICS = {"face": "cosine_similarity", "fingerprint": "inlier_ratio"}


def _check_modality(modality):
    if not isinstance(modality, str) or modality not in _MODULES:
        raise ValueError("识别方式仅支持 face 或 fingerprint。")


def get_algorithm_status() -> dict:
    """Check source-file presence only; does not load models or claim readiness."""
    return {modality: {"module": module, "source_present": (config.PROJECT_ROOT / f"{module}.py").is_file()}
            for modality, module in _MODULES.items()}


def _load(modality, operation):
    _check_modality(modality)
    module_name = _MODULES[modality]
    try:
        module = import_module(module_name)
    except ModuleNotFoundError as error:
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
    try:
        return function(*arguments)
    except NotImplementedError as error:
        raise AlgorithmNotReadyError("该算法接口仍是占位实现，请联系对应负责人完成接入。") from error


def validate_recognition_result(result: dict, modality: str) -> RecognitionResult:
    _check_modality(modality)
    fields = {"status", "member_id", "name", "score", "metric", "message", "visualization_path"}
    if not isinstance(result, dict) or not fields.issubset(result):
        raise AlgorithmContractError("识别结果缺少公共接口规定的字段。")
    result = dict(result)
    status = result["status"]
    if not isinstance(status, str) or status not in {"matched", "unknown", "invalid"}:
        raise AlgorithmContractError("识别状态必须为 matched、unknown 或 invalid。")
    if not isinstance(result["message"], str):
        raise AlgorithmContractError("message 必须是字符串。")
    if status == "matched":
        if not all(isinstance(result[key], str) and result[key].strip() for key in ("member_id", "name")):
            raise AlgorithmContractError("匹配成功时必须提供成员编号和姓名。")
        if result["score"] is None:
            raise AlgorithmContractError("匹配成功时必须提供算法分数。")
    elif result["member_id"] is not None or result["name"] is not None:
        raise AlgorithmContractError("未匹配或图片无效时不能返回成员身份。")
    score = result["score"]
    if score is not None:
        if isinstance(score, bool) or not isinstance(score, Real) or not math.isfinite(score):
            raise AlgorithmContractError("分数必须是有限数值。")
        score = float(score)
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
    if visualization is not None and (not isinstance(visualization, str) or not visualization):
        raise AlgorithmContractError("visualization_path 必须是路径字符串或 None。")
    return result


def identify(modality: str, image_path: str | Path) -> RecognitionResult:
    function = _load(modality, "identify")
    result = validate_recognition_result(_invoke(function, image_path), modality)
    if result["status"] == "matched":
        try:
            member = member_store.get_member(result["member_id"])
        except ValueError as error:
            raise AlgorithmContractError("算法返回了无效的成员编号。") from error
        if member is None or member["name"] != result["name"]:
            raise AlgorithmContractError("算法返回的身份与成员库不一致。")
    return result


def enroll(modality: str, member_id: str, image_paths: list[str | Path]) -> EnrollmentResult:
    _check_modality(modality)
    if member_store.get_member(member_id) is None:
        raise ValueError("请先创建成员。")
    if not isinstance(image_paths, list) or not image_paths:
        raise ValueError("请提供非空图片路径列表。")
    if any(not isinstance(path, (str, Path)) for path in image_paths):
        raise ValueError("图片列表中的元素必须是路径字符串或 Path。")
    function = _load(modality, "enroll")
    before = {item["template_id"] for item in member_store.list_templates(modality, member_id)}
    result = _invoke(function, member_id, image_paths)
    fields = {"member_id", "modality", "saved_count", "rejected", "message"}
    if not isinstance(result, dict) or not fields.issubset(result):
        raise AlgorithmContractError("登记结果缺少公共接口规定的字段。")
    saved, rejected = result["saved_count"], result["rejected"]
    if (result["member_id"] != member_id or result["modality"] != modality
            or type(saved) is not int or saved < 0 or not isinstance(rejected, list)
            or not isinstance(result["message"], str)):
        raise AlgorithmContractError("登记结果的身份、数量或数据类型无效。")
    if any(not isinstance(item, dict) or not all(isinstance(item.get(key), str) for key in ("path", "reason"))
           for item in rejected):
        raise AlgorithmContractError("rejected 必须包含 path 和 reason 字符串。")
    if saved + len(rejected) != len(image_paths):
        raise AlgorithmContractError("登记成功与拒绝数量之和应等于输入图片数。")
    after = {item["template_id"] for item in member_store.list_templates(modality, member_id)}
    if not before.issubset(after) or len(after - before) != saved:
        raise AlgorithmContractError("登记返回数量与实际新增模板索引数量不一致。")
    return dict(result)
