#pragma once
// 进阶脚本共同的教学辅助。核心业务见上层；这里不伪造模型或测试成功结果。
#include "../integration.hpp"
#include "../member_mapping.hpp"
#include "../image_utils.hpp"
#include "../support.hpp"
#include <QCryptographicHash>
#include <QFile>
#include <chrono>
#include <iterator>
#include <set>

namespace learning::verification {
struct Sample {
    fs::path path;
    std::string member_id, purpose, sample_id;
    Json metadata;
};
struct Session {
    // 声明顺序也决定逆序销毁：先销毁依赖配置和存储的 Integration。
    std::unique_ptr<Config> config;
    std::unique_ptr<MemberStore> store;
    std::unique_ptr<Integration> integration;
    virtual ~Session() = default;
};
class Environment {
public:
    virtual ~Environment() = default;
    // Python 依靠 TemporaryDirectory、patch、算法模块与 AppTest 实现这些能力。
    // 教学版只定义边界；没有这些适配实现时不能构成完整的 C++ 验收程序。
    virtual std::unique_ptr<Session> isolated_members(const Config& source) = 0;
    virtual std::unique_ptr<Session> prepared_snapshot(const Config& source,
        const std::map<std::string, std::string>& mapping) = 0;
    virtual Json gui_checks(Session& session, const std::vector<Sample>& faces, const std::vector<Sample>& fingers) = 0;
    // query_page 约定返回 {"final": 识别结果JSON, "html": 页面HTML文本}。
    virtual Json query_page(Session& session, Modality mode, const fs::path& path) = 0;
    virtual Json run_regression_without_skips() = 0;
    virtual Json source_versions() = 0;
    virtual void prepare_assets_explicitly() = 0;
    virtual void check_fixed_parameter_provenance(const Config& source) = 0;
};

inline std::string digest(const fs::path& path) {
    QFile file(QString::fromUtf8(path.u8string().c_str()));
    if (!file.open(QIODevice::ReadOnly)) throw StorageError("无法读取摘要源文件");
    QCryptographicHash hash(QCryptographicHash::Sha256);
    if (!hash.addData(&file)) throw StorageError("读取摘要失败");
    return hash.result().toHex().toStdString();
}
inline std::string pixel_digest(const fs::path& path) {
    auto image = read_bgr(path);
    // 自洽的C++教学摘要；形状的文本序列化方式不承诺与Python逐字节相同。
    QCryptographicHash hash(QCryptographicHash::Sha256);
    auto shape = std::to_string(image.rows) + "," + std::to_string(image.cols) + "," + std::to_string(image.channels());
    hash.addData(shape.data(), static_cast<int>(shape.size()));
    for (int row = 0; row < image.rows; ++row)
        hash.addData(reinterpret_cast<const char*>(image.ptr(row)), image.cols * image.channels());
    return hash.result().toHex().toStdString();
}
using Snapshot = std::map<fs::path, std::string>;
inline Snapshot snapshot(const Config& c) {
    Snapshot values;
    for (const auto& name : {"raw_faces", "captures", "templates", "enrollment"}) {
        auto root = c.DATA_DIR / name;
        if (fs::is_directory(root)) for (const auto& entry : fs::recursive_directory_iterator(root))
            if (entry.is_regular_file()) values[entry.path()] = digest(entry.path());
    }
    for (const auto& name : {"members.db", "face_parameters.json", "member_names.json", "member_id_map.json"}) {
        auto path = c.DATA_DIR / name;
        if (fs::is_regular_file(path)) values[path] = digest(path);
    }
    return values;
}
inline void require_unchanged(const Snapshot& values) {
    for (const auto& [path, hash] : values)
        if (!fs::is_regular_file(path) || digest(path) != hash) throw std::runtime_error("原数据发生变化");
}
inline std::vector<Sample> capture_samples(const Config& c, const std::string& batch) {
    auto captures = resolved(c.DATA_DIR / "captures"), root = resolved(captures / fs::u8path(batch));
    if (root == captures || !is_under(root, captures) || !fs::is_directory(root)) throw std::invalid_argument("无效批次");
    std::vector<Sample> samples;
    for (const auto& item : fs::recursive_directory_iterator(root)) {
        if (!item.is_regular_file() || item.path().extension() != ".json") continue;
        auto metadata = read_json(item.path());
        auto image = item.path(); image.replace_extension(".png");
        if (!fs::is_regular_file(image)) throw std::invalid_argument("缺少采集图片");
        samples.push_back({image, metadata.at("member_id").get<std::string>(), metadata.at("purpose").get<std::string>(),
                           metadata.at("sample_id").get<std::string>(), metadata});
    }
    std::sort(samples.begin(), samples.end(), [](const auto& a, const auto& b) { return a.path < b.path; });
    return samples;
}
inline std::vector<Sample> face_inputs(const Config& c, const std::string& split) {
    auto mapping = face_member_mapping(c);
    auto labels = IDS;
    if (split != "enrollment") labels.push_back("unknown");
    std::vector<Sample> samples;
    for (const auto& original_id : labels) {
        auto folder = c.DATA_DIR / "raw_faces" / split / original_id;
        if (!fs::is_directory(folder)) continue;
        std::vector<fs::path> paths;
        for (const auto& item : fs::directory_iterator(folder)) if (item.is_regular_file()) paths.push_back(item.path());
        std::sort(paths.begin(), paths.end());
        for (const auto& path : paths) {
            auto ext = path.extension().u8string();
            if (ext.empty()) ext = path.filename().u8string();
            std::transform(ext.begin(), ext.end(), ext.begin(), [](unsigned char x) { return std::tolower(x); });
            if (!std::set<std::string>{".png", ".jpg", ".jpeg", ".webp", ".bmp"}.count(ext)) continue;
            auto id = original_id == "unknown" ? original_id : mapping.at(original_id);
            samples.push_back({path, id, split, path.filename().u8string(), Json::object()});
        }
    }
    return samples;
}
inline Json query(Integration& integration, Modality mode, const Sample& sample) {
    auto start = std::chrono::steady_clock::now();
    auto result = integration.identify(mode, sample.path);
    if (result.visualization_path && !fs::is_regular_file(fs::u8path(*result.visualization_path)))
        throw std::runtime_error("匹配图没有实际生成");
    auto row = as_json(result);
    row["sample"] = sample.path.generic_u8string(); row["sample_id"] = sample.sample_id;
    row["expected_member_id"] = sample.member_id;
    row["elapsed_ms"] = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - start).count();
    return row;
}
inline Json summarize(const Json& rows) {
    std::size_t valid_member = 0, valid_unknown = 0, invalid = 0, correct = 0, rejected = 0, wrong = 0, accepts = 0, rejects = 0;
    for (const auto& row : rows) {
        if (row["status"] == "invalid") { ++invalid; continue; }
        if (row["expected_member_id"] == "unknown") {
            ++valid_unknown;
            if (row["status"] == "matched") ++accepts;
            if (row["status"] == "unknown") ++rejects;
        } else {
            ++valid_member;
            if (row["status"] == "unknown") ++rejected;
            if (row["status"] == "matched") { if (row["member_id"] == row["expected_member_id"]) ++correct; else ++wrong; }
        }
    }
    return {{"total", rows.size()}, {"valid_member", valid_member}, {"valid_unknown", valid_unknown},
        {"invalid", invalid}, {"correct", correct}, {"rejected", rejected}, {"wrong", wrong},
        {"false_accepts", accepts}, {"true_rejects", rejects},
        {"accuracy_valid_only", valid_member ? Json(double(correct) / valid_member) : Json(nullptr)},
        {"far_valid_only", valid_unknown ? Json(double(accepts) / valid_unknown) : Json(nullptr)}};
}
inline Json fingerprint_queries(Integration& integration, const std::vector<Sample>& samples) {
    Json report = Json::object();
    for (const auto& purpose : {"development", "evaluation", "rotation_evaluation"}) {
        Json rows = Json::array();
        for (const auto& sample : samples) if (sample.purpose == purpose) rows.push_back(query(integration, Modality::Fingerprint, sample));
        report[purpose] = {{"summary", summarize(rows)}, {"results", rows}};
    }
    return report;
}
inline Json combined_case(Integration& integration, const Sample& face, const Sample& finger) {
    auto result = integration.identify_inputs(face.path, finger.path);
    return {{"face_sample", face.path.generic_u8string()}, {"fingerprint_sample_id", finger.sample_id},
            {"expected_member_id", face.member_id}, {"status", result.status}, {"member_id", nullable(result.member_id)},
            {"face_result", result.face_result ? as_json(*result.face_result) : Json(nullptr)},
            {"fingerprint_result", result.fingerprint_result ? as_json(*result.fingerprint_result) : Json(nullptr)},
            {"errors", result.errors}};
}
inline void enroll_declared_samples(Session& session, const std::vector<Sample>& samples, const std::string& purpose) {
    for (const auto& id : IDS) {
        std::vector<fs::path> paths;
        for (const auto& sample : samples) if (sample.member_id == id && sample.purpose == purpose) paths.push_back(sample.path);
        if (!paths.empty()) {
            auto result = session.integration->enroll(Modality::Fingerprint, id, paths);
            if (result.saved_count != paths.size() || !result.rejected.empty()) throw std::runtime_error("登记未全部成功");
        }
    }
}
} // namespace learning::verification
