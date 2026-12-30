#pragma once
// 教学对照：integration.py。Python 模块函数 → C++ 抽象类及对象注册表。
#include "member_store.hpp"
#include <functional>
#include <memory>
#include <utility>

namespace learning {
class IAlgorithm {
public:
    virtual ~IAlgorithm() = default;
    // 返回原始 JSON，才有机会演示 Python 集成层对错误字段的实际校验。
    virtual Json identify(const fs::path& image_path) = 0;
    virtual Json enroll(const std::string& member_id, const std::vector<fs::path>& image_paths) = 0;
};

class Integration {
    MemberStore& store_;
    std::map<Modality, std::shared_ptr<IAlgorithm>> algorithms_;
    std::shared_ptr<IAlgorithm> load(Modality mode) const;
    template<class Function, class... Arguments>
    static auto invoke(Function&& function, Arguments&&... arguments) {
        // 对应 _invoke(function, *arguments)：参数包代替 Python 的 *args。
        try { return std::invoke(std::forward<Function>(function), std::forward<Arguments>(arguments)...); }
        catch (const NotImplementedError& e) { throw AlgorithmNotReadyError(e.what()); }
    }
public:
    explicit Integration(MemberStore& store) : store_(store) {}
    void register_algorithm(Modality mode, std::shared_ptr<IAlgorithm> algorithm) {
        algorithms_[mode] = std::move(algorithm);
    }
    Json get_algorithm_status() const;
    static RecognitionResult validate_recognition_result(const Json& raw, Modality mode);
    RecognitionResult identify(Modality mode, const fs::path& path);
    EnrollmentResult enroll(Modality mode, const std::string& id, const std::vector<fs::path>& paths);
    InputRecognitionResult identify_inputs(std::optional<fs::path> face_image_path = std::nullopt,
                                           std::optional<fs::path> fingerprint_image_path = std::nullopt);
};
} // namespace learning
