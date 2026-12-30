#pragma once
// 教学对照：contracts.py。没有接入现有 Python 程序；未编译、未运行、未测试。
#include <filesystem>
#include <map>
#include <optional>
#include <stdexcept>
#include <string>
#include <vector>
#include <nlohmann/json.hpp>

namespace learning {
namespace fs = std::filesystem;
using Json = nlohmann::json;  // 类比 Python 可嵌套的 dict/list；由外部 JSON 库提供。

enum class Modality { Face, Fingerprint }; // 对应 Literal["face", "fingerprint"]。
inline std::string text(Modality mode) {
    if (mode == Modality::Face) return "face";
    if (mode == Modality::Fingerprint) return "fingerprint";
    throw std::invalid_argument("识别方式无效");
}
inline Modality modality(const std::string& name) {
    if (name == "face") return Modality::Face;
    if (name == "fingerprint") return Modality::Fingerprint;
    throw std::invalid_argument("识别方式仅支持 face 或 fingerprint");
}

// 这里保留 status 字符串，方便逐行对照 Python；允许值仍由集成层校验。
struct RecognitionResult {
    std::string status;
    std::optional<std::string> member_id, name;
    std::optional<double> score;
    std::optional<std::string> metric;
    std::string message;
    std::optional<std::string> visualization_path;
};
struct InputRecognitionResult {
    std::string mode, status = "error";
    std::optional<std::string> member_id, name;
    std::string message;
    std::optional<RecognitionResult> face_result, fingerprint_result;
    std::map<std::string, std::string> errors;
};
struct RejectedSample { std::string path, reason; };
struct EnrollmentResult {
    std::string member_id;
    Modality modality;
    std::size_t saved_count = 0;
    std::vector<RejectedSample> rejected;
    std::string message;
};
struct MemberRecord { std::string member_id, name, created_at; };
struct TemplateRecord {
    std::string template_id, member_id, name;
    Modality modality;
    fs::path template_path, source_image_path;
    Json metadata;
};

// optional 没有值对应 Python None；它不是一个需要手动 delete 的指针。
template<class T> Json nullable(const std::optional<T>& value) {
    return value ? Json(*value) : Json(nullptr);
}
inline Json as_json(const MemberRecord& m) {
    return {{"member_id", m.member_id}, {"name", m.name}, {"created_at", m.created_at}};
}
inline Json as_json(const RecognitionResult& r) {
    return {{"status", r.status}, {"member_id", nullable(r.member_id)}, {"name", nullable(r.name)},
        {"score", nullable(r.score)}, {"metric", nullable(r.metric)}, {"message", r.message},
        {"visualization_path", nullable(r.visualization_path)}};
}
inline Json as_json(const EnrollmentResult& r) {
    Json rejected = Json::array();
    for (const auto& item : r.rejected) rejected.push_back({{"path", item.path}, {"reason", item.reason}});
    return {{"member_id", r.member_id}, {"modality", text(r.modality)},
        {"saved_count", r.saved_count}, {"rejected", rejected}, {"message", r.message}};
}

// Python 的 class Child(Parent) 对应 C++ 的 class Child : public Parent。
class RecognitionError : public std::runtime_error { public: using std::runtime_error::runtime_error; };
class ModelLoadError : public RecognitionError { public: using RecognitionError::RecognitionError; };
class GalleryEmptyError : public RecognitionError { public: using RecognitionError::RecognitionError; };
class StorageError : public RecognitionError { public: using RecognitionError::RecognitionError; };
class AlgorithmNotReadyError : public RecognitionError { public: using RecognitionError::RecognitionError; };
class AlgorithmContractError : public RecognitionError { public: using RecognitionError::RecognitionError; };
class InvalidImageError : public std::invalid_argument { public: using std::invalid_argument::invalid_argument; };
class NotImplementedError : public std::logic_error { public: using std::logic_error::logic_error; };
} // namespace learning
