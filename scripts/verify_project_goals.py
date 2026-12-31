"""课程项目发布前功能验收；只测试隔离副本，不修改界面、算法或正式成员库。"""
import ast
from collections import Counter
from datetime import datetime, timezone
from html import escape
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from streamlit.testing.v1 import AppTest

import config
from member_ids import IDS
import member_store
from scripts import face_experiment
from scripts.verify_release_v1 import (digest, fingerprint_samples, prepared_snapshot,
                                       query, verify as verify_formal_gallery)

OUT = ROOT / "data/outputs/main_acceptance_20261229"


def git_text(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def query_page(mode, path):
    page = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    assert not page.exception and not page.error
    index = 0 if mode == "face" else 1
    page.file_uploader[index].upload(path.name, path.read_bytes(), "image/png").run()
    next(button for button in page.button if button.label == "开始识别").click().run()
    assert not page.exception and not page.error
    return page, page.session_state["last"][3], "".join(block.value for block in page.get("html"))


def check_unknown_page(mode, path):
    _, final, html = query_page(mode, path)
    assert final["status"] == "unknown" and final["member_id"] is None and final["name"] is None
    assert 'class="identity unknown"' in html and "非组内成员" in html and 'alt="匿名头像"' in html
    assert 'class="identity matched"' not in html


def verify_goals(report):
    source = config.DATA_DIR.resolve()
    protected = [ROOT / name for name in ("integration.py", "member_store.py", "app.py")]
    # AI 协作约定仅在本机保留；全新克隆不能依赖它存在。
    if (ROOT / "AGENTS.md").is_file():
        protected.append(ROOT / "AGENTS.md")
    protected.extend(source / name for name in ("members.db", "face_parameters.json", "member_names.json"))
    protected.extend((source / "outputs").glob("fingerprint_*.png"))
    before = {path: digest(path) for path in protected}
    for name in ("integration.py", "member_store.py"):
        original = subprocess.check_output(["git", "show", "HEAD:" + name], cwd=ROOT).decode("utf-8")
        assert ast.dump(ast.parse(original)) == ast.dump(ast.parse((ROOT / name).read_text(encoding="utf-8"))), \
            "工作区含未提交的功能变化，需要先确定发布候选。"
    report.update(created_at=datetime.now(timezone.utc).isoformat(),
        business_code_candidate=git_text("rev-parse", "HEAD"),
        main_before=git_text("rev-parse", "origin/main"), goals={}, registered_statistics=member_store.get_statistics())
    report["goals"]["five_member_records"] = {m["member_id"] for m in member_store.list_members()} == set(IDS)
    report["goals"]["both_modalities_registered_for_each_member"] = all(
        member_store.list_templates(mode, mid) for mode in ("face", "fingerprint") for mid in IDS)
    referenced = []
    for mode in ("face", "fingerprint"):
        for template in member_store.list_templates(mode):
            for field in ("template_path", "source_image_path"):
                path = Path(template[field]).resolve()
                assert path.is_relative_to(source) and path.is_file()
                relative = path.relative_to(ROOT).as_posix()
                subprocess.run(["git", "ls-files", "--error-unmatch", "--", relative], cwd=ROOT,
                               check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
                referenced.append(relative)
    report["goals"]["database_references_tracked_files"] = True
    report["referenced_file_count"] = len(set(referenced))

    # 完整复测正式库的50个指纹模板，不把补采副本的100模板当作发布快照。
    base = verify_formal_gallery(False)
    (OUT / "formal_gallery_results.json").write_text(json.dumps(base, ensure_ascii=False, indent=2), encoding="utf-8")
    report["formal_gallery_report"] = "formal_gallery_results.json"
    report["goals"]["formal_gallery_real_api_and_gui_checks"] = base["execution_ok"] and len(base["gui_checks"]) == 8
    for mode, rows in (("face", base["face"]["test"]["results"]),
                       ("fingerprint", base["fingerprint"]["evaluation"]["results"])):
        correctly_identified = {r["expected_member_id"] for r in rows if
            r["status"] == "matched" and r["member_id"] == r["expected_member_id"]}
        report["goals"][mode + "_identifies_all_five_members"] = correctly_identified == set(IDS)
    negative = base["face"]["test"]["summary"]
    report["goals"]["real_unknown_faces_rejected"] = negative["valid_unknown"] > 0 and negative["false_accepts"] == 0
    report["goals"]["combined_identity_consistency"] = base["unsafe_combined_acceptances"] == 0
    confirmed_ids = {row["member_id"] for row in base["combined"]["evaluation"]["results"] if row["status"] == "matched"}
    report["goals"]["same_person_combined_success_for_all_five"] = confirmed_ids == set(IDS)

    samples = fingerprint_samples(source)
    face_tests = list(face_experiment.inputs("test"))
    report["registered_member_gui"] = []
    with prepared_snapshot(source):
        # UI展示测试选已核对成功的图，准确率仍由上面的全量查询独立统计。
        known = base["fingerprint"]["evaluation"]["results"]
        for mid in IDS:
            row = next(r for r in known if r["expected_member_id"] == mid and r["member_id"] == mid)
            _, final, html = query_page("fingerprint", source / row["sample"])
            name = member_store.get_member(mid)["name"]
            assert final["status"] == "matched" and final["member_id"] == mid
            assert escape(name) in html and 'class="portrait"' in html and 'alt="登记照"' in html
            report["registered_member_gui"].append({"member_id": mid, "name_and_portrait_shown": True})
        unknown = next(path for mid, path in face_tests if mid == "unknown")
        check_unknown_page("face", unknown)
    report["goals"]["five_member_names_and_portraits"] = len(report["registered_member_gui"]) == 5
    report["goals"]["unknown_face_display"] = True

    report["fingerprint_holdout"] = []
    for mid in IDS:
        with prepared_snapshot(source):
            held = member_store.list_templates("fingerprint", mid)
            for template in held:
                assert member_store.delete_template(template["template_id"])
            assert member_store.get_statistics()["fingerprint_template_count"] == 40
            rows = [query("fingerprint", item["path"], "unknown", source) for item in samples
                    if item["member_id"] == mid and item["purpose"] == "evaluation"]
            statuses = Counter(row["status"] for row in rows)
            report["fingerprint_holdout"].append({"held_out_member_id": mid, "gallery_members": 4,
                "gallery_templates": 40, "query_count": len(rows), "statuses": dict(statuses), "results": rows})
            # 先收集全量实际结果；错误接受将使最终功能验收失败。
            first = next(item for item in samples if item["member_id"] == mid and item["purpose"] == "evaluation")
            if statuses == {"unknown": 10}:
                check_unknown_page("fingerprint", first["path"])
            print("Unregistered fingerprint holdout:", mid, dict(statuses), flush=True)
    report["goals"]["unregistered_real_fingerprints_rejected"] = all(
        fold["statuses"] == {"unknown": 10} for fold in report["fingerprint_holdout"])
    report["goals"]["real_data_and_ui_unchanged"] = all(digest(path) == value for path, value in before.items())
    report["goals"]["database_integrity"] = member_store.check_integrity()["ok"]
    regression = json.loads((OUT / "regression_results.json").read_text(encoding="utf-8"))
    report["goals"]["regression_passed_without_skips"] = regression["successful"] and not regression["skipped"]
    report["regression_tests"] = regression["tests_run"]
    report["limitations"] = ["验收针对课程原型功能，不要求每张困难样本都匹配成功，拒识与无效数量见全量报告。",
        "人脸组外最终测试只有3张；指纹留一成员测试仅验证未登记指纹的拒识流程，不替代独立组外人群FAR测量。",
        "既有查询集已被查看，本轮是固定参数复测，不是新盲测；配对中存在照片复用。",
        "50张补采登记图保留在仓库，但没有写入此次正式数据库。",
        "模型权重与虚拟环境不入Git，其他电脑仍按README准备依赖和官方模型。"]
    report["functional_goals_met"] = all(report["goals"].values())


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    report = {"functional_goals_met": False}
    try:
        verify_goals(report)
    except Exception as error:
        report["error"] = f"{type(error).__name__}: {error}"
        print(report["error"], flush=True)
    target = OUT / "project_goals.json"
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Project goal report:", target)
    return 0 if report["functional_goals_met"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
