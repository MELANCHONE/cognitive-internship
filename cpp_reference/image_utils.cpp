#include "image_utils.hpp"
#include "support.hpp"
#include <opencv2/imgcodecs.hpp>
#include <fstream>
#include <iterator>
#include <set>

namespace learning {
cv::Mat read_bgr(const fs::path& path) {
    // 对应 np.fromfile + cv2.imdecode：先读字节，再解码图片。
    std::ifstream input(path, std::ios::binary);
    if (!input) throw InvalidImageError("无法读取图片：" + path.u8string());
    std::vector<unsigned char> bytes((std::istreambuf_iterator<char>(input)), {});
    if (bytes.empty()) throw InvalidImageError("图片文件为空");
    try {
        cv::Mat image = cv::imdecode(bytes, cv::IMREAD_COLOR);
        if (image.empty()) throw InvalidImageError("文件无法解码为图片");
        return image;
    } catch (const cv::Exception& error) { throw InvalidImageError(error.what()); }
}
fs::path write_image(const fs::path& name, const cv::Mat& image) {
    auto path = resolved(name);
    if (image.empty() || image.depth() != CV_8U || image.dims != 2 ||
        (image.channels() != 1 && image.channels() != 3 && image.channels() != 4))
        throw InvalidImageError("图片必须是非空 uint8 灰度或彩色数组");
    std::string extension = path.extension().u8string();
    std::transform(extension.begin(), extension.end(), extension.begin(), [](unsigned char c) { return std::tolower(c); });
    if (!std::set<std::string>{".png", ".jpg", ".jpeg", ".bmp"}.count(extension))
        throw InvalidImageError("仅支持保存 PNG、BMP 或 JPEG");
    try {
        std::vector<unsigned char> bytes;
        if (!cv::imencode(extension, image, bytes)) throw StorageError("图片编码失败");
        fs::create_directories(path.parent_path());
        std::ofstream output(path, std::ios::binary);
        output.write(reinterpret_cast<const char*>(bytes.data()), static_cast<std::streamsize>(bytes.size()));
        if (!output) throw StorageError("图片写入失败");
    } catch (const cv::Exception& error) { throw StorageError(error.what()); }
      catch (const fs::filesystem_error& error) { throw StorageError(error.what()); }
    return path;
}
} // namespace learning
