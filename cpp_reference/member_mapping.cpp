// 教学对照：member_mapping.py。字符串编号保留前导零，不转换成 int。
#include "member_mapping.hpp"
#include "support.hpp"
#include <set>

namespace learning {
std::map<std::string, std::string> face_member_mapping(const Config& config, std::optional<fs::path> filename) {
    auto path = filename.value_or(config.DATA_DIR / "member_id_map.json");
    std::map<std::string, std::string> result;
    if (!fs::is_regular_file(path)) {
        for (const auto& id : IDS) result[id] = id;
        return result; // 对应 Python 的恒等映射回退。
    }
    auto content = read_json(path);
    if (!content.is_object() || content.value("confirmed_by", "") != "user" ||
        content.value("canonical_ids", "") != "fingerprint" || !content.contains("face_raw_to_member") ||
        !content["face_raw_to_member"].is_object()) throw std::invalid_argument("映射需要用户确认");
    std::set<std::string> keys, values, expected(IDS.begin(), IDS.end());
    for (const auto& [key, value] : content["face_raw_to_member"].items()) {
        if (!value.is_string()) throw std::invalid_argument("编号需要是字符串");
        result[key] = value.get<std::string>(); keys.insert(key); values.insert(result[key]);
    }
    if (keys != expected || values != expected) throw std::invalid_argument("映射必须覆盖五人且一一对应");
    return result;
}
} // namespace learning
