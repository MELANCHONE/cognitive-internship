// 流程对照：scripts/verify_release_v1.py。共用函数见 verification_support.hpp。
#include "verification_support.hpp"

namespace learning::scripts::verify_release_v1 {
using namespace verification;
std::vector<Sample> fingerprint_samples(const Config& source) {
    auto samples = capture_samples(source, "batch_20261228_152734_restart");
    if (samples.size() != 170) throw std::invalid_argument("原批次需要170张图片");
    return samples;
}
std::unique_ptr<Session> prepared_snapshot(Environment& environment, const Config& source) {
    // 对照 Python @contextmanager + yield：unique_ptr 出作用域后释放 Session。
    // 具体复制SQLite、身份迁移、路径重写由环境适配器负责，未在教学版接入。
    return environment.prepared_snapshot(source, face_member_mapping(source));
}
Json gui_checks(Environment& environment, Session& session, const Config& source, const std::vector<Sample>& fingers) {
    return environment.gui_checks(session, face_inputs(source, "test"), fingers);
}
void publish_snapshot(const Config&, const Config&) {
    // 仅说明原函数的顺序：备份原库/参数 → 复制引用文件 → 改写路径 → 替换 → 失败恢复。
    // 教学任务不提供发布写入实现，不能误用到已经验收的正式数据库。
    throw NotImplementedError("教学版不实现正式库发布；请阅读对应Python函数理解备份和恢复");
}
Json verify(Environment& environment, const Config& source) {
    auto before = snapshot(source);
    environment.check_fixed_parameter_provenance(source);
    auto session = prepared_snapshot(environment, source);
    auto fingers = fingerprint_samples(source);
    Json report = {{"execution_ok", false}, {"applied", false}};
    for (const auto& split : {"validation", "test"}) {
        Json rows = Json::array();
        for (const auto& sample : face_inputs(source, split)) rows.push_back(query(*session->integration, Modality::Face, sample));
        report["face"][split] = {{"summary", summarize(rows)}, {"results", rows}};
    }
    report["fingerprint"] = fingerprint_queries(*session->integration, fingers);
    auto faces = face_inputs(source, "test");
    for (const auto& purpose : {"evaluation", "rotation_evaluation"}) {
        std::map<std::string, std::size_t> counts;
        Json pairs = Json::array();
        for (const auto& finger : fingers) if (finger.purpose == purpose) {
            std::vector<Sample> own;
            for (const auto& face : faces) if (face.member_id == finger.member_id) own.push_back(face);
            if (own.empty()) throw std::invalid_argument("缺少同人的人脸测试图");
            pairs.push_back(combined_case(*session->integration, own[counts[finger.member_id]++ % own.size()], finger));
        }
        report["combined"][purpose] = pairs;
    }
    Json negatives = Json::array();
    for (const auto& face : faces) {
        auto found = std::find(IDS.begin(), IDS.end(), face.member_id);
        std::string other = face.member_id == "unknown" ? IDS.front() : IDS[(std::distance(IDS.begin(), found) + 1) % IDS.size()];
        auto finger = std::find_if(fingers.begin(), fingers.end(), [&](const auto& f) { return f.member_id == other && f.purpose == "evaluation"; });
        if (finger == fingers.end()) throw std::invalid_argument("缺少错配查询指纹");
        negatives.push_back(combined_case(*session->integration, face, *finger));
    }
    report["combined"]["negative_pairs"] = negatives;
    report["gui_checks"] = gui_checks(environment, *session, source, fingers);
    require_unchanged(before);
    report["execution_ok"] = true;
    return report;
}
int main_as_reference(Environment& environment, const Config& source) {
    auto report = verify(environment, source); // 教学版没有 --apply 分支。
    write_json(source.DATA_DIR / "outputs/release_v1/acceptance_results.json", report);
    return 0;
}
} // namespace learning::scripts::verify_release_v1
