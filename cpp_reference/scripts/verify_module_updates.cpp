// 控制流对照：scripts/verify_module_updates.py。只读来源，补采仅进入隔离副本。
#include "verification_support.hpp"

namespace learning::scripts::verify_module_updates {
using namespace verification;
std::vector<Sample> supplemental_samples(const Config& source, const std::string& batch) {
    auto samples = capture_samples(source, batch);
    auto names = read_json(source.DATA_DIR / "member_names.json");
    std::set<std::string> ids, pixels;
    std::map<std::pair<std::string, std::string>, int> groups;
    for (const auto& sample : samples) {
        const auto& m = sample.metadata;
        auto member_folder = sample.path.parent_path().parent_path().parent_path().filename().u8string();
        auto finger = sample.path.parent_path().parent_path().filename().u8string();
        if (sample.purpose != "supplemental_enrollment" || sample.path.parent_path().filename() != "enrollment" ||
            member_folder != sample.member_id || std::find(IDS.begin(), IDS.end(), sample.member_id) == IDS.end() ||
            !std::set<std::string>{"right_index", "right_thumb"}.count(finger) ||
            !m.contains("quality_passed") || m["quality_passed"] != true || !m.contains("quality_reasons") ||
            m["quality_reasons"] != Json::array() || m.at("name") != names.at(sample.member_id) ||
            m.at("batch_id") != batch || m.at("sha256") != digest(sample.path))
            throw std::invalid_argument("补采的用途、质量、身份或摘要不一致");
        if (sample.sample_id.empty() || !ids.insert(sample.sample_id).second || !pixels.insert(pixel_digest(sample.path)).second)
            throw std::invalid_argument("补采编号或像素重复");
        ++groups[{sample.member_id, finger}];
    }
    if (samples.size() != 50 || groups.size() != 10) throw std::invalid_argument("应有五人两根手指共50张");
    for (const auto& [key, count] : groups) if (count != 5) throw std::invalid_argument("每根手指应有五张补采");
    return samples;
}
std::size_t enroll_supplement(Session& session, const std::vector<Sample>& samples) {
    std::size_t added = 0;
    for (const auto& id : IDS) {
        std::set<std::string> existing;
        for (const auto& r : session.store->list_templates(Modality::Fingerprint, id)) existing.insert(pixel_digest(r.source_image_path));
        std::vector<fs::path> paths;
        for (const auto& sample : samples)
            if (sample.member_id == id && !existing.count(pixel_digest(sample.path))) paths.push_back(sample.path);
        if (!paths.empty()) {
            auto r = session.integration->enroll(Modality::Fingerprint, id, paths);
            if (r.saved_count != paths.size() || !r.rejected.empty()) throw std::runtime_error("登记未全部成功");
            added += r.saved_count;
        }
    }
    return added;
}
Json verify(Environment& environment, const Config& source, const std::string& batch) {
    auto before = snapshot(source);
    environment.check_fixed_parameter_provenance(source);
    auto samples = capture_samples(source, "batch_20261228_152734_restart");
    auto supplement = supplemental_samples(source, batch);
    auto session = environment.prepared_snapshot(source, face_member_mapping(source));
    Json report;
    report["source_versions"] = environment.source_versions();
    report["before_statistics"] = session->store->get_statistics();
    report["fingerprint_before"] = fingerprint_queries(*session->integration, samples);
    report["supplement_templates_added"] = enroll_supplement(*session, supplement);
    report["after_statistics"] = session->store->get_statistics();
    if (enroll_supplement(*session, supplement) != 0) throw std::runtime_error("重复登记没有被防止");
    report["fingerprint_after"] = fingerprint_queries(*session->integration, samples);
    for (const auto& split : {"validation", "test"}) {
        Json rows = Json::array();
        for (const auto& sample : face_inputs(source, split)) rows.push_back(query(*session->integration, Modality::Face, sample));
        report["face"][split] = {{"summary", summarize(rows)}, {"results", rows}};
    }
    // 与 verify_release_v1.cpp 相同的固定顺序同人/错配循环，展示如何组合调用。
    std::map<std::string, std::size_t> counts;
    auto faces = face_inputs(source, "test");
    report["combined"] = Json::array();
    for (const auto& finger : samples) if (finger.purpose == "evaluation" || finger.purpose == "rotation_evaluation") {
        std::vector<Sample> own;
        for (const auto& face : faces) if (face.member_id == finger.member_id) own.push_back(face);
        if (own.empty()) throw std::invalid_argument("缺少同人的人脸样本");
        report["combined"].push_back(combined_case(*session->integration, own[counts[finger.member_id]++ % own.size()], finger));
    }
    report["gui_checks"] = environment.gui_checks(*session, faces, samples);
    require_unchanged(before);
    report["execution_ok"] = true;
    report["formal_data_unchanged"] = true;
    return report;
}
int main_as_reference(Environment& environment, const Config& source) {
    auto report = verify(environment, source, "supplement_20261229_144916_7b3b");
    write_json(source.DATA_DIR / "outputs/integration_20261229/acceptance_results.json", report);
    return 0;
}
} // namespace learning::scripts::verify_module_updates
