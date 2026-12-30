#pragma once
// 教学对照：image_utils.py。
#include "contracts.hpp"
#include <opencv2/core.hpp>
namespace learning {
cv::Mat read_bgr(const fs::path& path);
fs::path write_image(const fs::path& path, const cv::Mat& image);
}
