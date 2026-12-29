#pragma once
// 教学对照：config.py。把模块全局变量收进一个对象，便于隔离目录。
#include "contracts.hpp"

namespace learning {
struct Config {
    fs::path PROJECT_ROOT, DATA_DIR, DB_PATH, MODEL_DIR;
    fs::path YUNET_MODEL_PATH, SFACE_MODEL_PATH, ALGORITHM_SOURCE_DIR;
    Json FINGERPRINT;

    // 显式传根目录。教学示例只传 cpp_reference/sandbox，不自动寻找正式数据库。
    explicit Config(const fs::path& learning_root) {
        PROJECT_ROOT = fs::absolute(learning_root).lexically_normal();
        DATA_DIR = PROJECT_ROOT / "data";
        DB_PATH = DATA_DIR / "members.db";
        MODEL_DIR = PROJECT_ROOT / "models";
        YUNET_MODEL_PATH = MODEL_DIR / "face_detection_yunet_2026may.onnx";
        SFACE_MODEL_PATH = MODEL_DIR / "face_recognition_sface_2021dec.onnx";
        ALGORITHM_SOURCE_DIR = PROJECT_ROOT / "algorithms";
        FINGERPRINT = {
            {"preprocess_version", "gray-clahe-orb-v1"}, {"max_dimension", 640}, {"min_dimension", 96},
            {"min_contrast", 20.0}, {"min_sharpness", 25.0}, {"border", 12},
            {"clahe_clip", 2.0}, {"clahe_grid", 8}, {"min_features", 40},
            {"orb", {{"nfeatures", 2000}, {"scaleFactor", 1.2}, {"nlevels", 8},
                     {"edgeThreshold", 15}, {"patchSize", 31}, {"fastThreshold", 10}, {"WTA_K", 2}}},
            {"ratio_test", 0.75}, {"max_hamming", 64}, {"ransac_threshold", 3.0},
            {"min_matches", 12}, {"min_inliers", 10}, {"min_inlier_ratio", 0.60},
            {"min_coverage", 0.015}, {"min_scale", 0.80}, {"max_scale", 1.25},
            {"max_rotation_degrees", 180.0}, {"min_member_margin", 0.04}
        };
    }
};
} // namespace learning
