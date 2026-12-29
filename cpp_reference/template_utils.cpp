// 教学对照：template_utils.py。只检查格式，不提取特征，不判断识别率。
#include "template_utils.hpp"
#include "npz_io.hpp"
#include <algorithm>
#include <cmath>
#include <numeric>

namespace learning {
void validate_template_file(const fs::path& path, Modality mode) {
    auto arrays = npz::load(path);
    if (mode == Modality::Face) {
        if (!arrays.count("embedding")) throw std::invalid_argument("人脸模板缺少 embedding");
        const auto& a = arrays.at("embedding");
        auto values = a.floats();
        if (a.shape.size() != 1 || values.empty() ||
            !std::all_of(values.begin(), values.end(), [](float x) { return std::isfinite(x); }))
            throw std::invalid_argument("embedding 必须为非空有限值的一维 float32 数组");
        double sum = 0;
        for (float x : values) sum += double(x) * x;
        if (std::abs(std::sqrt(sum) - 1.0) > 1e-5 + 1e-3)
            throw std::invalid_argument("人脸特征须完成 L2 归一化");
    } else if (mode == Modality::Fingerprint) {
        if (!arrays.count("points") || !arrays.count("descriptors"))
            throw std::invalid_argument("指纹模板缺少 points 或 descriptors");
        const auto& points = arrays.at("points");
        const auto& descriptors = arrays.at("descriptors");
        auto values = points.floats();
        if (points.shape.size() != 2 || points.shape[1] != 2 || points.shape[0] == 0 ||
            !std::all_of(values.begin(), values.end(), [](float x) { return std::isfinite(x); }))
            throw std::invalid_argument("points 必须为非空有限值的 N x 2 float32 数组");
        if (descriptors.dtype != "|u1" || descriptors.shape != std::vector<std::size_t>{points.shape[0], 32})
            throw std::invalid_argument("descriptors 必须为对应的 N x 32 uint8 数组");
    } else throw std::invalid_argument("模板类型无效");
}
} // namespace learning
