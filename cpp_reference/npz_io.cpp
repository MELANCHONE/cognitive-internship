#include "npz_io.hpp"
#include "support.hpp"
#include <zip.h>
#include <limits>
#include <memory>
#include <regex>
#include <sstream>

namespace learning::npz {
std::size_t Array::size() const {
    std::size_t count = 1;
    for (auto n : shape) {
        if (n && count > std::numeric_limits<std::size_t>::max() / n)
            throw std::invalid_argument("数组形状溢出");
        count *= n;
    }
    return count;
}
std::vector<float> Array::floats() const {
    if (dtype != "<f4" && dtype != "=f4") throw std::invalid_argument("数组不是 float32");
    if (size() > std::numeric_limits<std::size_t>::max() / sizeof(float) || bytes.size() != size() * sizeof(float))
        throw std::invalid_argument("float32 数组长度错误");
    std::vector<float> values(size());
    if (!bytes.empty()) std::memcpy(values.data(), bytes.data(), bytes.size());
    return values;
}
Array float_array(std::vector<std::size_t> shape, const std::vector<float>& values) {
    Array a{"<f4", std::move(shape), {}, false};
    if (a.size() != values.size()) throw std::invalid_argument("形状与元素数量不同");
    a.bytes.resize(values.size() * sizeof(float));
    if (!a.bytes.empty()) std::memcpy(a.bytes.data(), values.data(), a.bytes.size());
    return a;
}
Array byte_array(std::vector<std::size_t> shape, std::vector<std::uint8_t> values) {
    Array a{"|u1", std::move(shape), std::move(values), false};
    if (a.size() != a.bytes.size()) throw std::invalid_argument("形状与字节数量不同");
    return a;
}

static Array decode_npy(const std::vector<std::uint8_t>& data) {
    if (data.size() < 10 || data[0] != 0x93 || std::string(data.begin() + 1, data.begin() + 6) != "NUMPY")
        throw std::invalid_argument("NPY 文件头错误");
    const auto version = data[6];
    const std::size_t prefix = version == 1 ? 10 : 12;
    if (version < 1 || version > 3 || data.size() < prefix) throw std::invalid_argument("NPY 版本不支持");
    std::size_t length = 0;
    for (std::size_t i = 8; i < prefix; ++i) length |= std::size_t(data[i]) << (8 * (i - 8));
    if (length > data.size() - prefix) throw std::invalid_argument("NPY 头被截断");
    std::string header(data.begin() + prefix, data.begin() + prefix + length);
    std::smatch match;
    Array a;
    if (!std::regex_search(header, match, std::regex(R"('descr'[[:space:]]*:[[:space:]]*'([^']+)')")))
        throw std::invalid_argument("NPY 缺少 dtype");
    a.dtype = match[1].str();
    if (a.dtype != "<f4" && a.dtype != "=f4" && a.dtype != "|u1")
        throw std::invalid_argument("教学适配器仅接受 float32 / uint8，不加载 pickle 对象");
    if (!std::regex_search(header, match, std::regex(R"('fortran_order'[[:space:]]*:[[:space:]]*(True|False))")))
        throw std::invalid_argument("NPY 缺少顺序标记");
    a.fortran_order = match[1].str() == "True";
    if (a.fortran_order) throw std::invalid_argument("教学适配器只处理 C 顺序数组");
    if (!std::regex_search(header, match, std::regex(R"('shape'[[:space:]]*:[[:space:]]*[(]([^)]*)[)])")))
        throw std::invalid_argument("NPY 缺少 shape");
    std::istringstream dimensions(match[1].str());
    std::string piece;
    while (std::getline(dimensions, piece, ',')) {
        piece = strip(piece);
        if (!piece.empty()) a.shape.push_back(static_cast<std::size_t>(std::stoull(piece)));
    }
    a.bytes.assign(data.begin() + prefix + length, data.end());
    const auto width = a.dtype == "|u1" ? 1u : 4u;
    if (a.size() > std::numeric_limits<std::size_t>::max() / width || a.bytes.size() != a.size() * width)
        throw std::invalid_argument("NPY 内容与数组形状不符");
    return a;
}

Arrays load(const fs::path& path) {
    // 只在内存中解码条目，不把 ZIP 文件解压到磁盘。
    std::uint16_t endian = 1;
    if (*reinterpret_cast<unsigned char*>(&endian) != 1) throw std::invalid_argument("该示例面向小端平台");
    int error = 0;
    std::unique_ptr<zip_t, decltype(&zip_discard)> archive(zip_open(path.u8string().c_str(), ZIP_RDONLY, &error), zip_discard);
    if (!archive) throw std::invalid_argument("无法打开 NPZ 文件");
    Arrays result;
    for (zip_int64_t i = 0; i < zip_get_num_entries(archive.get(), 0); ++i) {
        zip_stat_t info{};
        if (zip_stat_index(archive.get(), i, 0, &info) < 0 || !info.name)
            throw std::invalid_argument("NPZ 条目损坏");
        std::string name = info.name;
        if (name.size() < 4 || name.substr(name.size() - 4) != ".npy") continue;
        if (info.size > std::numeric_limits<std::size_t>::max()) throw std::invalid_argument("NPZ 条目太大");
        std::unique_ptr<zip_file_t, decltype(&zip_fclose)> file(zip_fopen_index(archive.get(), i, 0), zip_fclose);
        if (!file) throw std::invalid_argument("无法读取 NPZ 条目");
        std::vector<std::uint8_t> data(static_cast<std::size_t>(info.size));
        if (zip_fread(file.get(), data.data(), info.size) != static_cast<zip_int64_t>(info.size))
            throw std::invalid_argument("NPZ 条目读取不完整");
        result.emplace(name.substr(0, name.size() - 4), decode_npy(data));
    }
    return result;
}

void save_compressed(const fs::path& path, const Arrays& arrays) {
    // 对照 np.savez_compressed。只用于教学沙盒，不与正式 Python 运行互调。
    std::vector<std::vector<std::uint8_t>> buffers;
    buffers.reserve(arrays.size());
    fs::create_directories(path.parent_path());
    int error = 0;
    std::unique_ptr<zip_t, decltype(&zip_discard)> archive(zip_open(path.u8string().c_str(), ZIP_CREATE | ZIP_TRUNCATE, &error), zip_discard);
    if (!archive) throw StorageError("无法创建教学 NPZ");
    for (const auto& [name, a] : arrays) {
        std::ostringstream shape;
        for (auto n : a.shape) shape << n << ',';
        std::string header = "{'descr': '" + a.dtype + "', 'fortran_order': False, 'shape': (" + shape.str() + "), }";
        header += std::string((64 - (10 + header.size() + 1) % 64) % 64, ' ');
        header += '\n';
        if (header.size() > 65535) throw StorageError("NPY 教学头过长");
        buffers.push_back({0x93, 'N', 'U', 'M', 'P', 'Y', 1, 0,
            static_cast<std::uint8_t>(header.size() & 0xff), static_cast<std::uint8_t>(header.size() >> 8)});
        auto& bytes = buffers.back();
        bytes.insert(bytes.end(), header.begin(), header.end());
        bytes.insert(bytes.end(), a.bytes.begin(), a.bytes.end());
        zip_source_t* source = zip_source_buffer(archive.get(), bytes.data(), bytes.size(), 0);
        if (!source) throw StorageError("无法准备 NPZ 条目");
        auto index = zip_file_add(archive.get(), (name + ".npy").c_str(), source, ZIP_FL_OVERWRITE);
        if (index < 0) { zip_source_free(source); throw StorageError("无法写入 NPZ 条目"); }
        if (zip_set_file_compression(archive.get(), index, ZIP_CM_DEFLATE, 6) < 0)
            throw StorageError("无法配置压缩");
    }
    if (zip_close(archive.get()) < 0) throw StorageError("NPZ 完成写入失败");
    archive.release(); // zip_close 成功已经释放句柄，防止再次释放。
}
} // namespace learning::npz
