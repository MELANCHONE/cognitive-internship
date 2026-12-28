"""命令行登记或查询。例：python scripts/demo_face.py identify photo.jpg"""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import integration
from contracts import RecognitionError


def main():
    parser = argparse.ArgumentParser(description="人脸单路联调，登记前需在成员库中创建编号")
    commands = parser.add_subparsers(dest="action", required=True)
    register = commands.add_parser("enroll")
    register.add_argument("member_id")
    register.add_argument("photos", nargs="+")
    commands.add_parser("identify").add_argument("photo")
    args = parser.parse_args()
    try:
        if args.action == "enroll":
            result = integration.enroll("face", args.member_id, args.photos)
        else:
            result = integration.identify("face", args.photo)
    except (ValueError, RecognitionError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
