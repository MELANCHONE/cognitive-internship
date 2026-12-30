#pragma once
// 补充依赖适配：Python 的 np.load / np.savez_compressed 由 NumPy 实现。
// C++ 示例用 libzip 读取 ZIP，再解析本项目使用的普通 NPY 数组头。
#include "contracts.hpp"
#include <cstdint>
#include <cstring>

namespace learning::npz {
struct Array {
    std::string dtype;              // 本项目只需要 <f4（小端float32）、|u1（uint8）。
    std::vector<std::size_t> shape;
    std::vector<std::uint8_t> bytes;
    bool fortran_order = false;
    std::size_t size() const;
    std::vector<float> floats() const;
};
using Arrays = std::map<std::string, Array>;
Arrays load(const fs::path& path);
void save_compressed(const fs::path& path, const Arrays& arrays);
Array float_array(std::vector<std::size_t> shape, const std::vector<float>& values);
Array byte_array(std::vector<std::size_t> shape, std::vector<std::uint8_t> values);
} // namespace learning::npz
