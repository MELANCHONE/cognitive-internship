"""将验证和测试 CSV 汇总为本地 HTML，报告不内嵌照片或特征。"""
from collections import Counter
import csv
from html import escape
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config


def report(folder):
    def load(name):
        return json.loads((folder / name).read_text("utf-8"))

    def rows(name):
        with (folder / name).open("r", encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))

    val, test = load("validate.json"), load("test.json")
    if any(val[key] != test[key] for key in ("gallery", "threshold", "margin")):
        raise ValueError("验证集和测试集的模板或参数不一致。")
    details = rows("test.csv")
    curve = rows("thresholds.csv")
    if len(details) != test["total"]:
        raise ValueError("测试明细与汇总数量不符。")

    def pct(value):
        return "不适用" if value is None else f"{float(value):.1%}"

    def table(head, body):
        titles = "".join(f"<th>{escape(label)}</th>" for label in head)
        trs = "".join("<tr>" + "".join(f"<td>{escape(str(v))}</td>" for v in row) + "</tr>"
                      for row in body)
        return f"<div class='scroll'><table><thead><tr>{titles}</tr></thead><tbody>{trs}</tbody></table></div>"

    def group(s):
        return [s["total"], s["invalid"], f'{s["correct"]} / {s["valid_member"]}',
                pct(s["accuracy"]), pct(s["rejection_rate"]), pct(s["wrong_rate"]),
                f'{s["false_accepts"]} / {s["valid_unknown"]}', pct(s["far"]), s["mean_ms"]]

    summary = table(["样本集", "总数", "无效", "组内正确/有效", "正确率", "拒绝率", "错认率",
                     "组外误接受/有效", "误接受率", "均耗时 ms"],
                    [["验证", *group(val)], ["测试", *group(test)]])
    by_id = []
    for mid in sorted({row["实际"] for row in details}):
        counts = Counter(row["判定"] for row in details if row["实际"] == mid)
        by_id.append([mid if mid != "ID-unknown" else "组外", sum(counts.values()),
                      counts["正确识别"] + counts["正确拒绝"], counts["错认"], counts["组内拒绝"],
                      counts["误接受"], counts["无效输入"]])
    groups = table(["真实身份", "全部", "正确判断", "组内错认", "组内拒绝", "组外误接受", "无效"], by_id)
    bars = []
    for r in curve:
        selected = "chosen" if float(r["threshold"]) == test["threshold"] else ""
        bars.append(f'<div class="bars {selected}"><b>{float(r["threshold"]):.3f}</b>')
        for field in ("accuracy", "far"):
            width = float(r[field]) * 100
            bars.append(f'<div class="meter"><i style="width:{width}%"></i></div><span>{width:.1f}%</span>')
        bars.append("</div>")
    issues = [[r["样本"], r["判定"], r["说明"]] for r in details
              if r["判定"] not in ("正确识别", "正确拒绝")]
    errors = table(["测试样本", "判定", "原因"], issues) if issues else "<p>本轮未出现错误或无效输入。</p>"
    all_member = sum(r["实际"] != "ID-unknown" for r in details)
    overall = pct(test["correct"] / all_member if all_member else None)
    content = f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>人脸识别实验结果</title>
<style>
*{{box-sizing:border-box}} body{{margin:0;background:#f0f5f7;color:#173453;font:15px/1.7 "Microsoft YaHei",sans-serif}}
main{{margin:24px auto;max-width:1120px;padding:4%;background:white}} h1,h2{{line-height:1.35}}
h2{{margin:30px 0 10px;font-size:20px}} header{{border-top:5px solid #007c72}} p{{color:#435e72}}
.scroll{{overflow:auto}}table{{border-collapse:collapse;width:100%;font-size:14px}}
th,td{{text-align:right;padding:8px;border-bottom:1px solid #dce4ea;white-space:nowrap}}
th{{background:#eef3f6}}td:first-child,th:first-child{{text-align:left}}
.bars{{display:grid;grid-template-columns:55px 1fr 65px 1fr 60px;align-items:center;gap:9px;padding:4px 8px;font-size:13px}}
.chosen{{background:#d9f4ec}}.meter{{background:#edf0f3}} i{{background:#007c72;height:11px;display:block}}
.meter:nth-of-type(2) i{{background:#b95320}}.warn{{border-left:4px solid #b95320;padding-left:12px}}
@media print{{body,main{{background:white;margin:0;padding:0;font-size:11px}}table{{font-size:10px}}th,td{{padding:4px}}
section{{break-inside:avoid}}.bars{{print-color-adjust:exact}}}}
</style><main><header><h1>人脸单路识别实验结果</h1>
<p>YuNet 检测 · SFace 128 维特征 · 每人取最高余弦相似度 · 阈值 {test['threshold']:.3f} · 最小分差 {test['margin']:.3f}</p></header>
<section><h2>独立测试</h2><p>组内共 {all_member} 张，正确识别 {test['correct']} 张。计入无效输入后，组内照片识别成功比例为 {overall}。</p>
{summary}<p>组内正确率、拒绝率、错认率和组外误接受率均只计有效输入。无效输入单列。耗时按所有查询计算，含模型初次加载和模板读取。</p>
<p class="warn">组外有效测试仅 {test['valid_unknown']} 张。该结果只描述本轮样本，不能代表其他拍摄条件或人群的表现。</p>{groups}</section>
<section><h2>验证集阈值对比</h2>
<p>先用验证集比较两类错误率，选定参数后再测独立测试集。浅绿色行是实际采用的阈值。</p>
<div class="bars"><b>阈值</b><b>组内正确率</b><span></span><b>组外误接受率</b><span></span></div>
{''.join(bars)}</section><section><h2>需要复查的测试输入</h2>{errors}</section>
<p>本机实验记录 · 模板快照 {test['gallery'][:12]} · 明细见同目录 test.csv 和 validate.csv。</p></main></html>"""
    path = folder / "report.html"
    path.write_text(content, "utf-8")
    print(path)


if __name__ == "__main__":
    report(config.DATA_DIR / "outputs" / "face")
