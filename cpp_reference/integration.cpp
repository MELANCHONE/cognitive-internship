#include "integration.hpp"
#include "support.hpp"
#include <algorithm>
#include <cmath>
#include <iterator>
#include <set>

namespace learning {
static void require_fields(const Json& value, const std::vector<std::string>& fields) {
    if (!value.is_object()) throw AlgorithmContractError("算法结果必须是对象");
    for (const auto& key : fields)
        if (!value.contains(key)) throw AlgorithmContractError("缺少字段：" + key);
}
static std::optional<std::string> maybe_string(const Json& raw, const std::string& key) {
    const auto& value = raw.at(key);
    if (value.is_null()) return std::nullopt;
    if (!value.is_string()) throw AlgorithmContractError(key + " 需要是字符串或空值");
    return value.get<std::string>();
}

Json Integration::get_algorithm_status() const {
    Json result = Json::object();
    for (auto mode : {Modality::Face, Modality::Fingerprint}) {
        auto name = text(mode);
        result[name] = {{"module", name}, {"source_present",
            fs::is_regular_file(store_.config().ALGORITHM_SOURCE_DIR / (name + ".cpp"))}};
    }
    return result; // 只检查文件，不运行模型，含义与 Python 相同。
}

std::shared_ptr<IAlgorithm> Integration::load(Modality mode) const {
    // C++ 教学差异：不模拟 Python import_module，而是拿已注册的算法对象。
    // 虚函数接口在编译阶段规定 identify/enroll 必须存在。
    text(mode); // 检查枚举值没有被错误的强制转换破坏。
    auto found = algorithms_.find(mode);
    if (found == algorithms_.end() || !found->second)
        throw AlgorithmNotReadyError("尚未接入 " + text(mode) + " 算法对象");
    return found->second;
}

RecognitionResult Integration::validate_recognition_result(const Json& raw, Modality mode) {
    text(mode);
    require_fields(raw, {"status", "member_id", "name", "score", "metric", "message", "visualization_path"});
    if (!raw["status"].is_string() || !raw["message"].is_string())
        throw AlgorithmContractError("status 和 message 必须是字符串");
    RecognitionResult result;
    result.status = raw["status"].get<std::string>();
    result.message = raw["message"].get<std::string>();
    result.member_id = maybe_string(raw, "member_id");
    result.name = maybe_string(raw, "name");
    result.metric = maybe_string(raw, "metric");
    result.visualization_path = maybe_string(raw, "visualization_path");
    if (!std::set<std::string>{"matched", "unknown", "invalid"}.count(result.status))
        throw AlgorithmContractError("非法单路状态");
    if (result.status == "matched") {
        if (!result.member_id || strip(*result.member_id).empty() || !result.name || strip(*result.name).empty())
            throw AlgorithmContractError("匹配成功时必须提供非空成员编号和姓名");
        if (raw["score"].is_null()) throw AlgorithmContractError("匹配成功必须提供分数");
    } else if (result.member_id || result.name) throw AlgorithmContractError("未匹配不能返回身份");
    if (!raw["score"].is_null()) {
        // JSON 的 bool 独立于 number；显式写出检查，方便与 Python bool/int 对照。
        if (raw["score"].is_boolean() || !raw["score"].is_number()) throw AlgorithmContractError("分数需要是数值");
        double score = raw["score"].get<double>();
        auto metric = mode == Modality::Face ? "cosine_similarity" : "inlier_ratio";
        if (!std::isfinite(score) || score < (mode == Modality::Face ? -1.0 : 0.0) || score > 1.0 || !result.metric || *result.metric != metric)
            throw AlgorithmContractError("分数范围或 metric 错误");
        result.score = score;
    } else if (result.metric) throw AlgorithmContractError("没有分数时 metric 应为空");
    if (result.status == "invalid" && result.score) throw AlgorithmContractError("无效输入不能带分数");
    if (result.visualization_path && strip(*result.visualization_path).empty())
        throw AlgorithmContractError("可视化路径不能为空字符串");
    return result;
}

RecognitionResult Integration::identify(Modality mode, const fs::path& path) {
    auto algorithm = load(mode);
    // lambda 捕获 shared_ptr，调用接口的实际实现；这里体现 C++ 的多态。
    auto raw = invoke([algorithm](const fs::path& input) { return algorithm->identify(input); }, path);
    auto result = validate_recognition_result(raw, mode);
    if (result.status == "matched") {
        try {
            auto member = store_.get_member(*result.member_id);
            if (!member || member->name != *result.name) throw AlgorithmContractError("算法身份与当前成员库不一致");
        } catch (const std::invalid_argument& e) { throw AlgorithmContractError(e.what()); }
    }
    return result;
}

EnrollmentResult Integration::enroll(Modality mode, const std::string& id, const std::vector<fs::path>& paths) {
    if (!store_.get_member(id)) throw std::invalid_argument("请先创建成员");
    if (paths.empty()) throw std::invalid_argument("图片列表不能是空的");
    std::set<std::string> before, after;
    for (const auto& row : store_.list_templates(mode, id)) before.insert(row.template_id);
    auto algorithm = load(mode);
    auto raw = invoke([algorithm, &id](const std::vector<fs::path>& input) { return algorithm->enroll(id, input); }, paths);
    require_fields(raw, {"member_id", "modality", "saved_count", "rejected", "message"});
    if (raw["member_id"] != id || raw["modality"] != text(mode) || !raw["message"].is_string() ||
        !raw["saved_count"].is_number_integer() || raw["saved_count"].is_boolean() || !raw["rejected"].is_array())
        throw AlgorithmContractError("登记返回的身份、数量或类型错误");
    if (raw["saved_count"].get<double>() < 0 || raw["saved_count"].get<double>() > paths.size())
        throw AlgorithmContractError("登记数量超出输入范围");
    EnrollmentResult result{id, mode, raw["saved_count"].get<std::size_t>(), {}, raw["message"].get<std::string>()};
    for (const auto& item : raw["rejected"]) {
        require_fields(item, {"path", "reason"});
        if (!item["path"].is_string() || !item["reason"].is_string()) throw AlgorithmContractError("拒绝项字段错误");
        result.rejected.push_back({item["path"].get<std::string>(), item["reason"].get<std::string>()});
    }
    if (result.saved_count + result.rejected.size() != paths.size()) throw AlgorithmContractError("输入样本去向不完整");
    for (const auto& row : store_.list_templates(mode, id)) after.insert(row.template_id);
    std::vector<std::string> added;
    std::set_difference(after.begin(), after.end(), before.begin(), before.end(), std::back_inserter(added));
    if (!std::includes(after.begin(), after.end(), before.begin(), before.end()) || added.size() != result.saved_count)
        throw AlgorithmContractError("算法登记统计与实际索引不同");
    return result;
}

InputRecognitionResult Integration::identify_inputs(std::optional<fs::path> face, std::optional<fs::path> finger) {
    if (!face && !finger) throw std::invalid_argument("请至少提供一种图片");
    std::vector<std::pair<Modality, fs::path>> paths;
    if (face) paths.push_back({Modality::Face, *face});
    if (finger) paths.push_back({Modality::Fingerprint, *finger});
    for (const auto& [mode, path] : paths)
        if (strip(path.u8string()).empty()) throw std::invalid_argument("路径必须非空");
    InputRecognitionResult final;
    final.mode = paths.size() == 2 ? "combined" : text(paths.front().first);
    std::vector<RecognitionResult> submitted;
    for (const auto& [mode, path] : paths) {
        try {
            auto result = identify(mode, path);
            if (mode == Modality::Face) final.face_result = result;
            else final.fingerprint_result = result;
            submitted.push_back(result);
        } catch (const std::exception& e) { final.errors[text(mode)] = e.what(); }
    }
    if (!final.errors.empty()) {
        for (const auto& [mode, message] : final.errors) final.message += mode + "识别异常：" + message + "；";
        return final; // 系统错误优先，保留另一项结果，不能当成组外成员。
    }
    if (std::any_of(submitted.begin(), submitted.end(), [](const auto& r) { return r.status == "invalid"; })) {
        final.status = "invalid"; final.message = "输入无效，请检查单项结果";
    } else if (submitted.size() == 1) {
        final.status = submitted[0].status; final.message = submitted[0].message;
    } else if (submitted[0].status == "matched" && submitted[1].status == "matched") {
        const bool same = submitted[0].member_id == submitted[1].member_id;
        final.status = same ? "matched" : "conflict";
        final.message = same ? "综合识别通过" : "人脸与指纹结果不一致";
    } else if (submitted[0].status == "unknown" && submitted[1].status == "unknown") {
        final.status = "unknown"; final.message = "组外成员";
    } else { final.status = "unconfirmed"; final.message = "综合验证未通过"; }
    if (final.status == "matched") {
        try {
            auto member = store_.get_member(*submitted[0].member_id);
            if (!member) throw AlgorithmContractError("成员已不存在");
            final.member_id = member->member_id; final.name = member->name;
        } catch (const std::exception& e) {
            final.status = "error"; final.message = e.what(); final.errors["member_store"] = e.what();
        }
    }
    return final;
}
} // namespace learning
