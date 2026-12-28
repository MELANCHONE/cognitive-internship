"""Run from the project root: python scripts/check_devices.py."""

import argparse
import json
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from devices.diagnostics import probe_camera, probe_fingerprint


def main() -> int:
    parser = argparse.ArgumentParser(description="检测摄像头与 ZKFinger 指纹仪，不保存采集图片。")
    parser.add_argument("--camera-index", type=int, default=0)
    parser.add_argument("--fingerprint-index", type=int, default=0)
    parser.add_argument("--dll-path", default=None)
    parser.add_argument("--skip-camera", action="store_true")
    arguments = parser.parse_args()
    if arguments.camera_index < 0 or arguments.fingerprint_index < 0:
        parser.error("设备索引不能为负数")
    report = {"python_bits": struct.calcsize("P") * 8,
              "fingerprint": probe_fingerprint(arguments.fingerprint_index, arguments.dll_path)}
    if not arguments.skip_camera:
        report["camera"] = probe_camera(arguments.camera_index)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    statuses = [value["status"] for value in report.values() if isinstance(value, dict)]
    return 0 if all(status == "ready" for status in statuses) else 1


if __name__ == "__main__":
    raise SystemExit(main())
