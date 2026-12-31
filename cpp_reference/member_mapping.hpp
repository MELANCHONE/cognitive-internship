#pragma once
#include "config.hpp"
namespace learning {
inline const std::vector<std::string> IDS{"001", "002", "003", "004", "005"};
std::map<std::string, std::string> face_member_mapping(const Config& config,
    std::optional<fs::path> path = std::nullopt);
}
