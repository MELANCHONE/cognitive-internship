#include "member_store.hpp"
#include "image_utils.hpp"
#include "support.hpp"
#include "template_utils.hpp"
#include <cmath>
#include <functional>
#include <regex>

namespace learning {
static const char* SCHEMA = R"sql(
CREATE TABLE IF NOT EXISTS members (
    member_id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS templates (
    template_id TEXT PRIMARY KEY,
    member_id TEXT NOT NULL REFERENCES members(member_id),
    modality TEXT NOT NULL CHECK(modality IN ('face','fingerprint')),
    template_path TEXT NOT NULL UNIQUE, source_image_path TEXT NOT NULL,
    metadata TEXT NOT NULL, created_at TEXT NOT NULL
);
)sql";

std::unique_ptr<Database> MemberStore::connection(bool readonly) const {
    // 对应 _connection。只读模式不建目录、不建表。
    if (!readonly) fs::create_directories(config_.DB_PATH.parent_path());
    auto db = std::make_unique<Database>(config_.DB_PATH, readonly);
    if (!readonly) db->exec(SCHEMA);
    return db;
}
void MemberStore::check_id(const std::string& id) {
    // C++ 参数类型已保证 string；仍需要业务格式检查。
    if (!std::regex_match(id, std::regex("[A-Za-z0-9_-]{1,32}")))
        throw std::invalid_argument("成员编号格式错误");
}
void MemberStore::require_member(Database& db, const std::string& id) {
    check_id(id);
    auto sql = db.prepare("SELECT 1 FROM members WHERE member_id=?");
    if (!sql.bind(1, id).step()) throw std::invalid_argument("成员不存在：" + id);
}
std::string MemberStore::metadata_json(const Json& metadata) {
    if (!metadata.is_object()) throw std::invalid_argument("metadata 必须是字典对象");
    // nlohmann::json 的默认 dump 会把非有限浮点数写成 null；这里显式拒绝，
    // 对应 Python json.dumps(..., allow_nan=False)。
    std::function<void(const Json&)> visit = [&](const Json& node) {
        if (node.is_discarded() || node.is_binary() || (node.is_number_float() && !std::isfinite(node.get<double>())))
            throw std::invalid_argument("metadata 需要是有限的普通 JSON 数据");
        if (node.is_array() || node.is_object()) for (const auto& child : node) visit(child);
    };
    visit(metadata);
    return metadata.dump();
}
std::string MemberStore::relative_path(const fs::path& path) const {
    // 对应 _relative：写库时使用项目相对路径。
    if (!is_under(path, config_.DATA_DIR)) throw std::invalid_argument("成员文件必须在 data 内");
    return resolved(path).lexically_relative(resolved(config_.PROJECT_ROOT)).generic_u8string();
}
fs::path MemberStore::absolute_path(const std::string& relative) const {
    // 对应 _absolute：向调用者交付绝对路径。
    auto path = resolved(config_.PROJECT_ROOT / fs::u8path(relative));
    if (!is_under(path, config_.DATA_DIR)) throw StorageError("数据库路径超出了 data");
    return path;
}

void MemberStore::init_db() { auto db = connection(); }

MemberRecord MemberStore::create_member(const std::string& id, const std::string& value) {
    check_id(id);
    auto name = strip(value);
    if (name.empty() || utf8_length(name) > 64) throw std::invalid_argument("姓名需要1到64个字符");
    MemberRecord member{id, name, utc_now()};
    auto db = connection();
    Transaction transaction(*db);
    try {
        auto insert = db->prepare("INSERT INTO members(member_id,name,created_at) VALUES (?,?,?)");
        insert.bind(1, id).bind(2, name).bind(3, member.created_at).step();
    } catch (const std::invalid_argument&) { throw std::invalid_argument("成员编号已存在：" + id); }
    transaction.commit();
    return member;
}

std::optional<MemberRecord> MemberStore::get_member(const std::string& id) const {
    check_id(id);
    auto db = connection();
    auto select = db->prepare("SELECT member_id,name,created_at FROM members WHERE member_id=?");
    select.bind(1, id);
    if (!select.step()) return std::nullopt; // Python return None。
    return MemberRecord{select.string(0), select.string(1), select.string(2)};
}

std::vector<MemberRecord> MemberStore::list_members(const std::string& value) const {
    auto db = connection();
    auto select = db->prepare("SELECT member_id,name,created_at FROM members "
        "WHERE instr(member_id,?)>0 OR instr(name,?)>0 ORDER BY member_id");
    auto keyword = strip(value);
    select.bind(1, keyword).bind(2, keyword);
    std::vector<MemberRecord> rows;
    while (select.step()) rows.push_back({select.string(0), select.string(1), select.string(2)});
    return rows; // 对应 Python 的列表推导式。
}

MemberRecord MemberStore::update_member(const std::string& id, const std::string& value) {
    check_id(id);
    auto name = strip(value);
    if (name.empty() || utf8_length(name) > 64) throw std::invalid_argument("姓名需要1到64个字符");
    auto db = connection();
    Transaction transaction(*db);
    require_member(*db, id);
    { auto update = db->prepare("UPDATE members SET name=? WHERE member_id=?");
      update.bind(1, name).bind(2, id).step(); }
    MemberRecord result;
    { auto select = db->prepare("SELECT member_id,name,created_at FROM members WHERE member_id=?");
      select.bind(1, id).step();
      result = {select.string(0), select.string(1), select.string(2)}; }
    transaction.commit();
    return result;
}

bool MemberStore::delete_member(const std::string& id, bool cascade) {
    check_id(id);
    auto db = connection();
    Transaction transaction(*db);
    { auto exists = db->prepare("SELECT 1 FROM members WHERE member_id=?");
      if (!exists.bind(1, id).step()) return false; }
    int count = 0;
    { auto select = db->prepare("SELECT COUNT(*) FROM templates WHERE member_id=?");
      select.bind(1, id).step(); count = select.integer(0); }
    if (count && !cascade) throw std::invalid_argument("成员仍有模板索引，需明确级联");
    if (cascade) { auto remove = db->prepare("DELETE FROM templates WHERE member_id=?"); remove.bind(1, id).step(); }
    bool legacy = false;
    { auto select = db->prepare("SELECT 1 FROM sqlite_master WHERE type='table' AND name='captures'");
      legacy = select.step(); }
    if (legacy) { auto update = db->prepare("UPDATE captures SET member_id=NULL WHERE member_id=?"); update.bind(1, id).step(); }
    { auto remove = db->prepare("DELETE FROM members WHERE member_id=?"); remove.bind(1, id).step(); }
    transaction.commit();
    return true; // 不执行文件删除，与 Python 保持相同意图。
}

fs::path MemberStore::archive_source_image(const std::string& id, Modality mode, const fs::path& source) {
    { auto db = connection(); require_member(*db, id); }
    auto target = config_.DATA_DIR / "enrollment" / id / text(mode) / (uuid_hex() + ".png");
    return write_image(target, read_bgr(source));
}

fs::path MemberStore::new_template_path(const std::string& id, Modality mode) {
    { auto db = connection(); require_member(*db, id); }
    auto directory = config_.DATA_DIR / "templates" / id / text(mode);
    try { fs::create_directories(directory); }
    catch (const fs::filesystem_error& e) { throw StorageError(e.what()); }
    return resolved(directory / (uuid_hex() + ".npz"));
}

std::string MemberStore::add_template(const std::string& id, Modality mode, const fs::path& feature,
                                      const fs::path& source, const Json& metadata) {
    check_id(id);
    auto path = resolved(feature), original = resolved(source);
    if (path.extension() != ".npz" || !fs::is_regular_file(path)) throw std::invalid_argument("请先写入 NPZ 特征文件");
    if (!fs::is_regular_file(original)) throw std::invalid_argument("源图片不存在");
    auto relative = relative_path(path), image_relative = relative_path(original);
    if (!is_under(path, config_.DATA_DIR / "templates" / id / text(mode)))
        throw std::invalid_argument("模板路径与成员或识别方式不同");
    validate_template_file(path, mode);
    auto encoded = metadata_json(metadata), identifier = uuid_hex();
    auto db = connection();
    Transaction transaction(*db);
    require_member(*db, id);
    try {
        auto insert = db->prepare("INSERT INTO templates VALUES (?,?,?,?,?,?,?)");
        insert.bind(1, identifier).bind(2, id).bind(3, text(mode)).bind(4, relative)
              .bind(5, image_relative).bind(6, encoded).bind(7, utc_now()).step();
    } catch (const std::invalid_argument&) { throw std::invalid_argument("该模板路径已经登记"); }
    transaction.commit();
    return identifier;
}

std::vector<TemplateRecord> MemberStore::list_templates(Modality mode, std::optional<std::string> id) const {
    if (id) check_id(*id);
    auto db = connection();
    auto select = db->prepare("SELECT t.template_id,t.member_id,m.name,t.modality,t.template_path,t.source_image_path,t.metadata "
        "FROM templates t JOIN members m ON t.member_id=m.member_id "
        "WHERE t.modality=? AND (? IS NULL OR t.member_id=?) ORDER BY t.created_at,t.template_id");
    select.bind(1, text(mode));
    if (id) select.bind(2, *id).bind(3, *id);
    else select.bind_null(2).bind_null(3);
    std::vector<TemplateRecord> rows;
    while (select.step()) {
        Json metadata;
        try { metadata = Json::parse(select.string(6)); }
        catch (const Json::exception&) { throw StorageError("模板元数据 JSON 损坏"); }
        if (!metadata.is_object()) throw StorageError("模板元数据不是字典");
        rows.push_back({select.string(0), select.string(1), select.string(2), modality(select.string(3)),
            absolute_path(select.string(4)), absolute_path(select.string(5)), metadata});
    }
    return rows;
}

bool MemberStore::delete_template(const std::string& id) {
    if (!std::regex_match(id, std::regex("[0-9a-f]{32}"))) throw std::invalid_argument("模板编号格式错误");
    auto db = connection();
    Transaction transaction(*db);
    { auto remove = db->prepare("DELETE FROM templates WHERE template_id=?"); remove.bind(1, id).step(); }
    bool removed = db->changes() > 0;
    transaction.commit();
    return removed;
}

Json MemberStore::get_statistics() const {
    auto db = connection();
    int count = 0, face = 0, finger = 0;
    { auto members = db->prepare("SELECT COUNT(*) FROM members"); members.step(); count = members.integer(0); }
    auto templates = db->prepare("SELECT modality,COUNT(*) FROM templates GROUP BY modality");
    while (templates.step()) {
        if (templates.string(0) == "face") face = templates.integer(1);
        if (templates.string(0) == "fingerprint") finger = templates.integer(1);
    }
    return {{"member_count", count}, {"template_count", face + finger},
            {"face_template_count", face}, {"fingerprint_template_count", finger}};
}

Json MemberStore::check_integrity() const {
    Json report = {{"ok", false}, {"database", resolved(config_.DB_PATH).u8string()},
                  {"member_count", 0}, {"template_count", 0}, {"issues", Json::array()}};
    if (!fs::is_regular_file(config_.DB_PATH)) { report["issues"].push_back("数据库不存在"); return report; }
    try {
        auto db = connection(true); // 只读打开，故障时不创建空库。
        { auto check = db->prepare("PRAGMA quick_check");
          while (check.step()) if (check.string(0) != "ok") report["issues"].push_back(check.string(0)); }
        { auto check = db->prepare("PRAGMA foreign_key_check");
          while (check.step()) report["issues"].push_back("外键异常：" + check.string(0)); }
        { auto count = db->prepare("SELECT COUNT(*) FROM members"); count.step(); report["member_count"] = count.integer(0); }
        auto rows = db->prepare("SELECT template_id,member_id,modality,template_path,source_image_path,metadata FROM templates");
        int count = 0;
        while (rows.step()) {
            ++count;
            try {
                auto mode = modality(rows.string(2));
                auto path = absolute_path(rows.string(3)), image = absolute_path(rows.string(4));
                if (!fs::is_regular_file(path) || !fs::is_regular_file(image)) throw std::invalid_argument("模板或源图缺失");
                if (!is_under(path, config_.DATA_DIR / "templates" / rows.string(1) / text(mode)))
                    throw std::invalid_argument("模板目录与成员不同");
                validate_template_file(path, mode);
                if (!Json::parse(rows.string(5)).is_object()) throw std::invalid_argument("元数据不是字典");
            } catch (const std::exception& e) { report["issues"].push_back("模板 " + rows.string(0) + "：" + e.what()); }
        }
        report["template_count"] = count;
    } catch (const std::exception& e) { report["issues"].push_back(e.what()); }
    report["ok"] = report["issues"].empty();
    return report;
}
} // namespace learning
