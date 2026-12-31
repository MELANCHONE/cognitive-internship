#pragma once
// C++ 辅助函数：把 Python 标准库的便利操作集中说明。
#include "contracts.hpp"
#include <algorithm>
#include <array>
#include <chrono>
#include <cctype>
#include <ctime>
#include <fstream>
#include <iomanip>
#include <random>
#include <sstream>

namespace learning {
inline std::string strip(std::string value) {
    // 便于阅读的 ASCII 空白裁剪；Python str.strip 支持更广的 Unicode 空白。
    const auto nonspace = [](unsigned char c) { return !std::isspace(c); };
    value.erase(value.begin(), std::find_if(value.begin(), value.end(), nonspace));
    value.erase(std::find_if(value.rbegin(), value.rend(), nonspace).base(), value.end());
    return value;
}
inline std::size_t utf8_length(const std::string& value) {
    // 在输入为有效 UTF-8 的前提下，数非续字节，对照 Python len(str)。
    return std::count_if(value.begin(), value.end(), [](unsigned char c) { return (c & 0xc0) != 0x80; });
}
inline fs::path resolved(const fs::path& path) { return fs::weakly_canonical(fs::absolute(path)); }
inline bool is_under(const fs::path& path, const fs::path& parent) {
    // 按路径组件比较，避免把 data2 当成 data 的子目录。
    auto p = resolved(path), root = resolved(parent);
    auto i = p.begin();
    for (auto r = root.begin(); r != root.end(); ++r, ++i)
        if (i == p.end() || *i != *r) return false;
    return true;
}
inline std::string uuid_hex() {
    std::random_device random;
    std::array<unsigned char, 16> bytes{};
    for (auto& b : bytes) b = static_cast<unsigned char>(random());
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    std::ostringstream out;
    out << std::hex << std::setfill('0');
    for (auto b : bytes) out << std::setw(2) << static_cast<unsigned>(b);
    return out.str();
}
inline std::string utc_now() {
    auto now = std::chrono::system_clock::now();
    auto micros = std::chrono::duration_cast<std::chrono::microseconds>(now.time_since_epoch()).count() % 1000000;
    auto stamp = std::chrono::system_clock::to_time_t(now);
    std::tm tm{};
#ifdef _WIN32
    gmtime_s(&tm, &stamp);
#else
    gmtime_r(&stamp, &tm);
#endif
    std::ostringstream out;
    out << std::put_time(&tm, "%Y-%m-%dT%H:%M:%S") << '.' << std::setw(6)
        << std::setfill('0') << micros << "+00:00";
    return out.str();
}
inline Json read_json(const fs::path& path) {
    std::ifstream input(path);
    if (!input) throw StorageError("无法读取 JSON：" + path.u8string());
    Json result;
    input >> result;
    return result;
}
inline void write_json(const fs::path& path, const Json& value) {
    fs::create_directories(path.parent_path());
    std::ofstream output(path);
    if (!output) throw StorageError("无法写入 JSON：" + path.u8string());
    output << value.dump(2);
    if (!output) throw StorageError("JSON 写入失败");
}
} // namespace learning
