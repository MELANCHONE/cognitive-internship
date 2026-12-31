// 教学对照：scripts/debug_members.py。下面是源代码展示，本次没有执行。
#include "../integration.hpp"
#include "../image_utils.hpp"
#include "../npz_io.hpp"
#include "../support.hpp"
#include <iostream>
#include <limits>

namespace learning::scripts::debug_members {
class TemporaryDirectory {
    fs::path parent_, path_;
public:
    TemporaryDirectory() {
        parent_ = resolved(fs::current_path() / "cpp_reference" / "sandbox");
        path_ = parent_ / ("member-debug-" + uuid_hex());
        if (path_ == parent_ || !is_under(path_, parent_)) throw StorageError("学习沙盒路径异常");
        fs::create_directories(path_);
    }
    const fs::path& path() const { return path_; }
    ~TemporaryDirectory() {
        // 对照 TemporaryDirectory 的退出清理：只清理本对象创建的特定子目录。
        std::error_code ignored;
        try { if (path_ != parent_ && is_under(path_, parent_)) fs::remove_all(path_, ignored); } catch (...) {}
    }
};
template<class Error, class Function> void expect_error(Function function) {
    try { function(); } catch (const Error&) { return; }
    throw std::runtime_error("预期异常没有发生");
}
static void require(bool value, const std::string& message) {
    if (!value) throw std::runtime_error(message);
}

Json run_smoke() {
    TemporaryDirectory temporary;
    Config config(temporary.path());
    MemberStore store(config);
    Json steps = Json::array();
    auto passed = [&](const std::string& label) {
        steps.push_back({{"step", label}, {"ok", true}}); std::cout << "[PASS] " << label << '\n';
    };
    // Config 是局部对象，无需像 Python 一样临时修改全局配置再 finally 还原。
    store.init_db(); passed("Initialize isolated SQLite database");
    store.create_member("001", "Debug Member");
    expect_error<std::invalid_argument>([&] { store.create_member("001", "Duplicate"); });
    expect_error<std::invalid_argument>([&] { store.create_member("../outside", "Invalid"); });
    passed("Create member; reject duplicate and invalid identifiers");
    store.update_member("001", "Renamed Member");
    require(store.list_members("Renamed").front().member_id == "001", "搜索失败");
    passed("Update member and search by name");
    auto fixture = write_image(config.PROJECT_ROOT / "fixtures/sample.png", cv::Mat(32, 40, CV_8UC3, cv::Scalar(127, 127, 127)));
    auto source = store.archive_source_image("001", Modality::Face, fixture);
    auto face = store.new_template_path("001", Modality::Face);
    npz::save_compressed(face, {{"embedding", npz::float_array({4}, {0.5f, 0.5f, 0.5f, 0.5f})}});
    auto face_id = store.add_template("001", Modality::Face, face, source, {{"debug_only", true}});
    auto finger_source = store.archive_source_image("001", Modality::Fingerprint, fixture);
    auto finger = store.new_template_path("001", Modality::Fingerprint);
    npz::save_compressed(finger, {{"points", npz::float_array({2, 2}, {1, 2, 3, 4})},
                                {"descriptors", npz::byte_array({2, 32}, std::vector<std::uint8_t>(64, 0))}});
    store.add_template("001", Modality::Fingerprint, finger, finger_source, {{"debug_only", true}});
    require(store.get_statistics()["template_count"] == 2, "模板统计失败");
    passed("Archive images; register both template formats; verify statistics");
    expect_error<std::invalid_argument>([&] { store.add_template("001", Modality::Face, face, source, Json::object()); });
    passed("Reject duplicate template registration");
    store.init_db();
    require(store.get_member("001")->name == "Renamed Member" && store.check_integrity()["ok"].get<bool>(), "重开检查失败");
    passed("Reopen database and verify records/files");
    Json invalid = {{"status", "unknown"}, {"member_id", nullptr}, {"name", nullptr},
        {"score", std::numeric_limits<double>::quiet_NaN()}, {"metric", "cosine_similarity"},
        {"message", "debug fixture"}, {"visualization_path", nullptr}};
    expect_error<AlgorithmContractError>([&] { Integration::validate_recognition_result(invalid, Modality::Face); });
    passed("Reject invalid algorithm result contracts");
    require(is_under(face, temporary.path()), "只能删除临时文件");
    fs::remove(face);
    require(!store.check_integrity()["ok"].get<bool>(), "未发现丢失文件");
    passed("Detect a missing template file");
    require(store.delete_template(face_id), "删除索引失败");
    expect_error<std::invalid_argument>([&] { store.delete_member("001"); });
    require(store.delete_member("001", /*cascade=*/true), "删除成员失败");
    require(fs::is_regular_file(finger) && fs::is_regular_file(source), "源文件应保留");
    passed("Remove indexes/member while retaining files");
    return {{"ok", true}, {"mode", "temporary_sandbox"}, {"steps", steps},
            {"note", "合成数据只检查流程，不评估识别率；该C++版本未运行"}};
}

int main_as_reference(const std::vector<std::string>& args) {
    // Python argparse 的可读展开；不是自动执行的程序入口。
    bool inspect = false;
    std::optional<fs::path> report_path;
    for (std::size_t i = 0; i < args.size(); ++i) {
        if (args[i] == "--inspect") inspect = true;
        else if (args[i] == "--report" && i + 1 < args.size()) report_path = fs::u8path(args[++i]);
        else throw std::invalid_argument("未知参数或报告路径缺失");
    }
    Config sandbox(fs::current_path() / "cpp_reference/sandbox");
    MemberStore store(sandbox);
    Integration integration(store);
    Json report;
    try {
        report = inspect ? store.check_integrity() : run_smoke();
        if (inspect) { report["mode"] = "read_only_learning_data"; report["algorithm_sources"] = integration.get_algorithm_status(); }
    } catch (const std::exception& e) { report = {{"ok", false}, {"error", e.what()}}; }
    std::cout << report.dump(2) << '\n';
    if (report_path) {
        if (report_path->extension() != ".json" || !is_under(*report_path, sandbox.PROJECT_ROOT))
            throw std::invalid_argument("教学报告必须是沙盒内JSON文件");
        write_json(*report_path, report);
    }
    return report["ok"].get<bool>() ? 0 : 1;
}
} // namespace learning::scripts::debug_members
