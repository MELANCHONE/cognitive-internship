// 流程对照：scripts/verify_fingerprint_api.py。没有实际执行。
#include "verification_support.hpp"

namespace learning::scripts::verify_fingerprint_api {
using namespace verification;
Json verify_batch(Environment& environment, const Config& source, const std::string& batch) {
    auto before = snapshot(source);
    auto samples = capture_samples(source, batch);
    std::set<std::string> ids, hashes;
    for (const auto& sample : samples)
        if (!ids.insert(sample.sample_id).second || !hashes.insert(digest(sample.path)).second)
            throw std::invalid_argument("采集编号或图片内容重复");
    if (samples.empty()) throw std::invalid_argument("没有样本");
    auto session = environment.isolated_members(source);
    // 对应 Python for member_id: create_member + integration.enroll。
    for (const auto& id : IDS)
        if (!session->store->get_member(id)) session->store->create_member(id, "联调成员" + id);
    enroll_declared_samples(*session, samples, "enrollment");
    auto results = fingerprint_queries(*session->integration, samples);
    if (!session->store->check_integrity()["ok"].get<bool>()) throw std::runtime_error("隔离库不完整");
    require_unchanged(before);
    return {{"execution_ok", true}, {"batch", batch}, {"results", results},
            {"groupout_false_accept_rate", nullptr}, {"formal_database_unchanged", true}};
}
int main_as_reference(Environment& environment, const Config& source, const std::string& batch) {
    // 参数解析与文件导出与 debug_members.cpp 相同；这里突出该脚本的数据流。
    auto report = verify_batch(environment, source, batch);
    write_json(source.DATA_DIR / "outputs/fingerprint_integration" / batch / "public_api_results.json", report);
    return report["execution_ok"].get<bool>() ? 0 : 1;
}
} // namespace learning::scripts::verify_fingerprint_api
