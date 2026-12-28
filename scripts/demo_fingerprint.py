"""Run fingerprint registration/query without starting Streamlit."""

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from contracts import RecognitionError
import integration
import member_store


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    enroll = commands.add_parser("enroll", help="登记图片（成员须已存在）")
    enroll.add_argument("--member", required=True)
    enroll.add_argument("images", nargs="+", type=Path)
    identify = commands.add_parser("identify", help="查询独立指纹图片")
    identify.add_argument("image", type=Path)
    commands.add_parser("members", help="查看已有成员")
    arguments = parser.parse_args()
    try:
        if arguments.command == "enroll":
            result = integration.enroll("fingerprint", arguments.member, arguments.images)
        elif arguments.command == "identify":
            result = integration.identify("fingerprint", arguments.image)
        else:
            result = member_store.list_members()
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (RecognitionError, ValueError) as error:
        print(json.dumps({"error": type(error).__name__, "message": str(error)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
