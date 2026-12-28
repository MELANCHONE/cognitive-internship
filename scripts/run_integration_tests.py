"""跨分支完整回归与 JSON 报告；可显式下载官方模型和公开测试图片。

运行：python scripts/run_integration_tests.py --prepare-assets
资源准备后重复测试可省略 --prepare-assets。测试仅使用隔离成员库。
"""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# 模型使用 OpenCV Zoo 权重，图片使用两个科学计算项目公开的示例资源。
ASSETS = [
    ("models/face_detection_yunet_2026may.onnx", 10000,
     "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/face_detection_yunet_2026may.onnx"),
    ("models/face_recognition_sface_2021dec.onnx", 1000000,
     "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx"),
    ("data/face_demo/samples/astronaut.png", 1000,
     "https://raw.githubusercontent.com/scikit-image/scikit-image/v0.25.2/skimage/data/astronaut.png"),
    ("data/face_demo/samples/grace_hopper.jpg", 1000,
     "https://raw.githubusercontent.com/matplotlib/matplotlib/main/lib/matplotlib/mpl-data/sample_data/grace_hopper.jpg"),
]


def asset_ready(path, minimum):
    if not path.is_file() or path.stat().st_size < minimum:
        return False
    with path.open("rb") as stream:
        return not stream.read(100).startswith(b"version https://git-lfs")


def prepare_assets():
    """只补齐缺失或过小的测试资源；不会读取或下载组员的个人照片。"""
    for relative, minimum, url in ASSETS:
        target = ROOT / relative
        if asset_ready(target, minimum):
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=target.parent, suffix=".download", delete=False) as output:
                temporary = Path(output.name)
                with urlopen(url, timeout=60) as source:
                    shutil.copyfileobj(source, output)
            if not asset_ready(temporary, minimum):
                raise ValueError(f"下载内容不是有效的测试资源：{relative}")
            temporary.replace(target)
            print(f"Prepared: {relative}")
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)


def source_versions():
    versions = {}
    for branch in ("main", "feature/members", "feature/face", "feature/ui", "feature/fingerprint"):
        result = subprocess.run(["git", "rev-parse", "--short", "origin/" + branch],
                                cwd=ROOT, capture_output=True, text=True)
        versions[branch] = result.stdout.strip() if result.returncode == 0 else None
    return versions


def main():
    parser = argparse.ArgumentParser(description="运行真实人脸/指纹、GUI、成员管理和综合判定的完整回归。")
    parser.add_argument("--prepare-assets", action="store_true", help="显式补齐官方权重和公开测试图片")
    parser.add_argument("--report", type=Path, default=ROOT / "data/outputs/integration/test_results.json")
    arguments = parser.parse_args()
    if arguments.report.suffix.lower() != ".json":
        parser.error("报告路径必须以 .json 结尾")
    report = {"created_at": datetime.now(timezone.utc).isoformat(), "successful": False,
              "source_versions": source_versions(),
              "scope": "真实人脸/指纹功能、正式GUI、成员库及综合决策矩阵；不评估真实同人双模态准确率",
              "fingerprint_validation": {
                  "regression": "合成指纹算法测试，以及真实批次独立登记/查询的GUI功能测试",
                  "real_batch": "batch_20261228_152734_restart",
                  "full_batch_command": "python scripts/verify_fingerprint_api.py --batch batch_20261228_152734_restart",
                  "full_batch_included_in_this_run": False,
                  "groupout_false_accept_rate": None,
                  "combined_pairing": "公开人脸与组员指纹按测试编号配对，仅用于功能验证，并非同一真人",
              }}
    try:
        if arguments.prepare_assets:
            prepare_assets()
        missing = [name for name, minimum, url in ASSETS if not asset_ready(ROOT / name, minimum)]
        if missing:
            raise FileNotFoundError("测试资源缺失，请加 --prepare-assets 运行：" + ", ".join(missing))
        report["assets"] = [{"path": name, "bytes": (ROOT / name).stat().st_size, "source": url}
                            for name, minimum, url in ASSETS]
        suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"))
        result = unittest.TextTestRunner(verbosity=2, stream=sys.stdout).run(suite)
        report.update(
            tests_run=result.testsRun,
            failures=[{"test": test.id(), "traceback": trace} for test, trace in result.failures],
            errors=[{"test": test.id(), "traceback": trace} for test, trace in result.errors],
            skipped=[{"test": test.id(), "reason": reason} for test, reason in result.skipped],
            successful=result.wasSuccessful() and not result.skipped,
        )
        report["passed"] = result.testsRun - len(result.failures) - len(result.errors) - len(result.skipped)
    except Exception as error:
        report["setup_error"] = f"{type(error).__name__}: {error}"
        print(report["setup_error"])
    target = arguments.report.resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Integration report: {target}")
    return 0 if report["successful"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
