// 流程对照：scripts/run_integration_tests.py。不是已经接通的 C++ 测试工程。
#include "verification_support.hpp"

namespace learning::scripts::run_integration_tests {
using namespace verification;
bool asset_ready(const fs::path& path, std::uintmax_t minimum) {
    if (!fs::is_regular_file(path) || fs::file_size(path) < minimum) return false;
    std::ifstream input(path, std::ios::binary);
    std::string head(100, '\0'); input.read(head.data(), static_cast<std::streamsize>(head.size()));
    return head.find("version https://git-lfs") != 0;
}
void prepare_assets(Environment& environment) { environment.prepare_assets_explicitly(); }
Json source_versions(Environment& environment) { return environment.source_versions(); }
int main_as_reference(Environment& environment, const Config& config, bool prepare = false) {
    // unittest 发现/执行、HTTP下载没有C++标准库的一行替代，交给显式适配器。
    // 适配器尚未实现；不能把没有真正执行的测试填为成功。
    if (prepare) prepare_assets(environment);
    Json report = environment.run_regression_without_skips();
    report["source_versions"] = source_versions(environment);
    write_json(config.DATA_DIR / "outputs/integration/test_results.json", report);
    return report.at("successful").get<bool>() ? 0 : 1;
}
} // namespace learning::scripts::run_integration_tests
