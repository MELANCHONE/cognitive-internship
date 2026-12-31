// 控制流对照：scripts/verify_project_goals.py。未执行，也不会推送或更新任何分支。
#include "verification_support.hpp"

namespace learning::scripts::verify_release_v1 {
Json verify(verification::Environment& environment, const Config& source);
}
namespace learning::scripts::verify_project_goals {
using namespace verification;
std::string git_text(Environment& environment, const std::string& revision) {
    // Python subprocess.check_output 的边界，用显式 Git 信息适配器表示。
    return environment.source_versions().at(revision).get<std::string>();
}
Json query_page(Environment& environment, Session& session, Modality mode, const fs::path& path) {
    return environment.query_page(session, mode, path);
}
void check_unknown_page(Environment& environment, Session& session, Modality mode, const fs::path& path) {
    auto page = query_page(environment, session, mode, path);
    const auto& final = page.at("final");
    if (final.at("status") != "unknown" || !final.at("member_id").is_null() || !final.at("name").is_null())
        throw std::runtime_error("未知身份不应显示成员信息");
    auto html = page.at("html").get<std::string>();
    if (html.find("非组内成员") == std::string::npos || html.find("匿名头像") == std::string::npos)
        throw std::runtime_error("没有展示组外提示");
}
Json verify_goals(Environment& environment, const Config& source) {
    auto before = snapshot(source);
    auto base = learning::scripts::verify_release_v1::verify(environment, source);
    Json report = {{"formal_gallery", base}, {"goals", Json::object()}, {"fingerprint_holdout", Json::array()}};
    auto session = environment.prepared_snapshot(source, face_member_mapping(source));
    std::set<std::string> members;
    for (const auto& m : session->store->list_members()) members.insert(m.member_id);
    report["goals"]["five_member_records"] = members == std::set<std::string>(IDS.begin(), IDS.end());
    bool registered = true;
    for (const auto& id : IDS) for (auto mode : {Modality::Face, Modality::Fingerprint})
        registered = registered && !session->store->list_templates(mode, id).empty();
    report["goals"]["both_modalities_registered_for_each_member"] = registered;

    auto samples = capture_samples(source, "batch_20261228_152734_restart");
    bool all_unknown = true;
    for (const auto& id : IDS) {
        // 每轮重新复制，不能在上一轮已经删过成员模板的库上累积删除。
        auto held = environment.prepared_snapshot(source, face_member_mapping(source));
        for (const auto& row : held->store->list_templates(Modality::Fingerprint, id)) held->store->delete_template(row.template_id);
        Json rows = Json::array();
        for (auto sample : samples) if (sample.member_id == id && sample.purpose == "evaluation") {
            sample.member_id = "unknown";
            auto row = query(*held->integration, Modality::Fingerprint, sample);
            all_unknown = all_unknown && row["status"] == "unknown";
            rows.push_back(row);
        }
        report["fingerprint_holdout"].push_back({{"held_out_member_id", id}, {"results", rows}});
    }
    report["goals"]["unregistered_real_fingerprints_rejected"] = all_unknown;
    // 其余候选代码AST、Git跟踪状态及逐人头像断言，需在真正C++移植中适配。
    // 不把省略的检查伪装成 true；本讲义不输出“完整目标已通过”。
    report["unported_checks"] = {"Python AST对照", "Git索引引用检查", "完整逐人姓名头像断言"};
    report["regression"] = environment.run_regression_without_skips();
    require_unchanged(before);
    report["functional_goals_met"] = nullptr;
    report["note"] = "教学控制流，不能代替Python正式验收结论";
    return report;
}
int main_as_reference(Environment& environment, const Config& source) {
    auto report = verify_goals(environment, source);
    write_json(source.DATA_DIR / "outputs/cpp_reference/project_goals.json", report);
    return 1; // 讲义未提供完整适配，不宣称验收通过。
}
} // namespace learning::scripts::verify_project_goals
