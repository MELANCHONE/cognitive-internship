#pragma once
// 教学对照：member_store.py。模块函数改成 MemberStore 类的成员函数。
#include "config.hpp"
#include "sqlite_raii.hpp"

namespace learning {
class MemberStore {
    const Config& config_; // 类比 Python 访问 config；Config 的生命期须长于 Store。
    std::unique_ptr<Database> connection(bool readonly = false) const;
    static void check_id(const std::string& id);
    static void require_member(Database& db, const std::string& id);
    static std::string metadata_json(const Json& metadata);
    std::string relative_path(const fs::path& path) const;
    fs::path absolute_path(const std::string& relative) const;
public:
    explicit MemberStore(const Config& config) : config_(config) {}
    const Config& config() const { return config_; }
    void init_db();
    MemberRecord create_member(const std::string& id, const std::string& name);
    std::optional<MemberRecord> get_member(const std::string& id) const;
    std::vector<MemberRecord> list_members(const std::string& keyword = "") const;
    MemberRecord update_member(const std::string& id, const std::string& name);
    bool delete_member(const std::string& id, bool cascade = false);
    fs::path archive_source_image(const std::string& id, Modality mode, const fs::path& source);
    fs::path new_template_path(const std::string& id, Modality mode);
    std::string add_template(const std::string& id, Modality mode, const fs::path& feature,
                             const fs::path& source, const Json& metadata);
    std::vector<TemplateRecord> list_templates(Modality mode, std::optional<std::string> id = std::nullopt) const;
    bool delete_template(const std::string& template_id);
    Json get_statistics() const;
    Json check_integrity() const;
};
} // namespace learning
