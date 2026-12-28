"""专业实践Ⅰ：人脸与指纹识别界面。"""
import base64
import hashlib
import integration
import member_store
from concurrent.futures import ThreadPoolExecutor
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter, sleep

import cv2
import streamlit as st

import config
from image_utils import read_bgr

st.set_page_config(page_title="人脸与指纹识别系统", layout="wide")
DATA = config.DATA_DIR
UPLOADS = DATA / "uploads"
FORMATS = ["jpg", "jpeg", "png", "bmp"]
MODES = {"人脸识别": "face", "指纹识别": "fingerprint"}
state = st.session_state
state.setdefault("page", "身份识别")

st.html("""
<style>
.stMainBlockContainer{max-width:1080px;padding:26px 4% 32px}
header[data-testid=stHeader]{visibility:hidden;height:0}
.stApp{background:#f3f5f8;color:#202c3d;font-family:"Microsoft YaHei UI",sans-serif}
.st-key-top{padding-bottom:12px;border-bottom:1px solid #ccd5df}
.brand{font-size:22px;font-weight:650;border-left:4px solid #235797;padding-left:12px}
.stApp button{border-radius:5px}
.stApp button[kind=secondary]{background:white;color:#274567;border-color:#c7d3df}
.stApp button:is([kind=primary],[kind=primaryFormSubmit]){background:#245994;border-color:#245994;color:white}
.stApp button:disabled{background:#dde4ec!important;border-color:#dde4ec!important;color:#607187!important}
.st-key-top button:is([kind=secondary],[kind=primary]){background:none;color:#46596e;border:0;border-radius:0}
.st-key-top button[kind=primary]{color:#154f8c;border-bottom:2px solid #245994}
.st-key-inputs,.st-key-output,.st-key-reg,.st-key-library{background:white;border:1px solid #d6dde6;border-radius:6px;padding:18px 22px}
.sectionTitle{font-size:17px;font-weight:650;color:#1f3248}
.helpText,.stApp [data-testid=stCaptionContainer] p{color:#556579;font-size:14px}
.emptyImage,.sample{height:clamp(160px,24vh,242px);display:flex;flex-direction:column;justify-content:center;
align-items:center;background:#f5f7fa;gap:10px;color:#62738a;font-size:14px;border:1px solid #e3e8ee}
.sample img{width:100%;height:100%;object-fit:contain}
.emptyImage img{height:42px;width:42px;filter:grayscale(1);opacity:.65}
[data-testid=stFileUploaderDropzone]{background:white;padding:0;border:0;min-height:38px}
[data-testid=stFileUploaderDropzoneInstructions]{display:none}
[data-testid=stFileUploaderDropzone] button:not([kind=minimal]) [data-testid=stMarkdownContainer]{display:none}
[data-testid=stFileUploaderDropzone] button:not([kind=minimal]):after{content:'选择图片';font-size:14px}
.st-key-face [data-testid=stFileUploaderDropzone] button[kind=secondary]:after{content:'选择人脸照片'}
.st-key-fingerprint [data-testid=stFileUploaderDropzone] button[kind=secondary]:after{content:'选择指纹图像'}
[data-testid=stFileUploaderDropzone] button[kind=borderlessIcon]:after{content:'更换';white-space:nowrap}
.stApp [data-testid=stFileChip]{background:#e9eef4;color:#1f3248}
.stApp [data-testid=stFileChip] *{color:#1f3248!important}
.stApp label p,.stApp [data-testid=stRadio] p,.stApp [data-testid=stText]{color:#354559}
.stApp [data-baseweb=select]>div,.stApp [data-baseweb=input],.stApp input:not([type=file]){
background:#f5f7fa!important;color:#233d61!important;-webkit-text-fill-color:#233d61;border-color:#d8e3f5}
.stApp [data-baseweb=select] *{color:#233d61!important;fill:#233d61;background:#f5f7fa}
.stApp hr{border-color:#dde4eb}
.rowline{display:flex;justify-content:space-between;gap:10px;font-size:14px;color:#405268}
.identity{display:flex;justify-content:center;align-items:center;gap:20px;padding:6px 0 14px}
.identity img{width:88px;height:104px;object-fit:contain;background:#f1f3f6}
.identity b{font-size:18px;display:block;margin-bottom:6px;color:#1d6550}
.problem b{color:#91441e}
@media(max-width:680px){.stMainBlockContainer{padding:14px}.brand{font-size:18px}
.st-key-inputs,.st-key-output,.st-key-reg,.st-key-library{padding:14px}.emptyImage{height:105px}}
.brand{border-color:#087e77;color:#163a44}
.st-key-top button[kind=primary]{color:#076b65;border-color:#087e77}
.stApp :is(.st-key-inputs,.st-key-reg,.st-key-library) button:is([kind=primary],[kind=primaryFormSubmit]):enabled{background:#086e66;border-color:#086e66}
.st-key-face,.compare.face{--ink:#00766b;--tint:#ecf7f5}
.st-key-fingerprint,.compare.fingerprint{--ink:#a65621;--tint:#fff4e8}
:is(.st-key-face,.st-key-fingerprint) .sectionTitle{display:flex;align-items:center;gap:9px}
:is(.st-key-face,.st-key-fingerprint) .sectionTitle:before{content:"";height:14px;width:4px;background:var(--ink)}
.emptyImage,.sample{border-radius:6px;background:var(--tint);position:relative;color:var(--ink);
border-color:color-mix(in srgb,var(--ink) 18%,white)}
.emptyImage img{width:56px;height:56px;filter:none;opacity:.88}
.emptyImage:before,.emptyImage:after{content:"";position:absolute;width:15px;height:15px;opacity:.5}
.emptyImage:before{left:12px;top:12px;border-left:2px solid;border-top:2px solid}
.emptyImage:after{right:12px;bottom:12px;border-bottom:2px solid;border-right:2px solid}
:is(.st-key-face,.st-key-fingerprint) [data-testid=stFileUploaderDropzone] button[kind=secondary]{color:var(--ink)}
.compare{display:flex;align-items:center;gap:12px;margin:8px 0 14px;color:#51616e;font-size:13px}
.query,.candidate{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:4px}
.query{min-width:68px;font-weight:600;color:var(--ink)}
.query img{height:50px;width:58px;object-fit:contain;border-radius:4px;background:var(--tint)}
.queue{display:grid;grid-auto-flow:column;grid-auto-columns:1fr;flex:1;gap:8px}
.candidate{background:#f4f6f8;min-height:73px;border:1px solid #dde4e8;border-radius:6px;
font:14px Consolas,monospace;position:relative;transition:background .15s}
.candidate img{width:38px;height:38px;object-fit:contain;opacity:.58;filter:grayscale(1)}
.candidate.on{color:var(--ink);border:2px solid var(--ink);background:var(--tint);font-weight:bold}
.candidate.on img{filter:none;opacity:1}
.candidate.on:after{content:"";position:absolute;top:38%;width:72%;height:2px;background:var(--ink);
box-shadow:0 0 6px var(--ink);animation:lineScan .35s ease-in-out alternate infinite}
@keyframes lineScan{from{top:12%}to{top:65%}}
.compare strong{color:var(--ink);font-size:20px}
.identity{padding:15px;gap:22px;background:#e8f6f1;border:1px solid #99cdbb;border-radius:7px;
margin-bottom:6px;animation:arrive .3s ease-out}
@keyframes arrive{from{opacity:.25;transform:translateY(5px)}to{opacity:1;transform:translateY(0)}}
.identity .portrait{width:96px;height:108px;object-fit:contain;background:#fff;border-radius:5px;border:2px solid white}
.identity b{color:#036453;font-size:15px;margin:0}
.identity strong{display:block;color:#0c3535;font-size:27px;line-height:1.4;margin:5px 0}
.identity span{font-size:14px;color:#34545b}
.identity.problem{background:#fff5e9;border-color:#e9ceab}
.problem b{color:#91441e;font-size:18px}
.resultHead{font-size:16px;font-weight:600;color:#153c48}
.st-key-example button{background:none!important;border:none!important;color:#316585!important;padding:0}
@media(prefers-reduced-motion:reduce){.candidate.on:after,.identity{animation:none}}
@media(max-width:680px){.compare{gap:4px}.queue{gap:3px}.query{min-width:42px}.query img,.candidate img{width:30px;height:32px}
.candidate{min-height:59px;font-size:11px}.identity strong{font-size:21px}.identity{gap:12px}}
</style>""")


def report(exc):
    if isinstance(exc, NotImplementedError):
        st.info("接口尚未实现，请等待模块接入。")
    else:
        st.error(f"操作未完成：{exc}")


def stage_file(folder, file, index):
    # 一些源图的完整文件名就是 .jpg，Path.suffix 对这种名字返回空串。
    suffix = Path(file.name).suffix.lower() or file.name.lower()
    if suffix[1:] not in FORMATS:
        raise ValueError("不支持的图片格式")
    path = Path(folder) / f"sample_{index}{suffix}"
    path.write_bytes(file.getvalue())
    return path


def decode(file):
    UPLOADS.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=UPLOADS) as tmp:
        return read_bgr(stage_file(tmp, file, 1))


def enroll_files(mode, files, member_id):
    UPLOADS.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=UPLOADS) as tmp:
        paths = [stage_file(tmp, f, i) for i, f in enumerate(files, 1)]
        names = {p.name: f.name for p, f in zip(paths, files)}
        result = integration.enroll(mode, member_id, paths)
        rejected = [{**r, "path": names.get(Path(r["path"]).name, Path(r["path"]).name)}
                    for r in result["rejected"]]
        return {**result, "rejected": rejected}


def title(text):
    st.html(f'<div class="sectionTitle">{escape(text)}</div>')


def row(label, value):
    st.html(f'<div class="rowline strip">{label}<b>{escape(str(value))}</b></div>')


def uploader(label, key, many=False):
    return st.file_uploader(label, type=FORMATS, key=key, accept_multiple_files=many,
                            max_upload_size=10, label_visibility="collapsed")


def reset():
    state["revision"] = state.get("revision", 0) + 1
    state.pop("last", None)


def summary(results):
    """只比较接口已经返回的身份，不改变单项判定或计算融合分数。"""
    if len(results) == 1:
        mode, result = next(iter(results.items()))
        label = "人脸" if mode == "face" else "指纹"
        if result["status"] == "matched" and result.get("member_id"):
            return label+"识别成功", f'{result["name"]} · 编号 {result["member_id"]}', False
        if result["status"] == "unknown":
            return "组外成员", f"未匹配到已登记的{label}样本。", True
        return "输入无效，请重新上传" if result["status"] == "invalid" else "识别服务异常", result.get("message") or "请检查输入或算法接口。", True
    first, second = results.values()
    statuses = {first["status"], second["status"]}
    if "error" in statuses:
        return "识别服务异常", "请检查下方失败模块及原因。", True
    if "invalid" in statuses:
        return "输入无效，请重新上传", "请检查下方无效项。", True
    if statuses == {"matched"}:
        if not first.get("member_id") or not second.get("member_id"):
            return "缺少成员编号", "请检查识别接口的返回值。", True
        if first["member_id"] == second["member_id"]:
            return "综合识别通过", f'均匹配到 {first["name"]} · 编号 {first["member_id"]}', False
        return "人脸与指纹结果不一致，请重新上传", "", True
    if statuses == {"unknown"}:
        return "组外成员", "两项均未匹配到已登记成员。", True
    return "综合验证未通过，请重新上传或检查登记样本", "", True


def reference_photo(mode, mid):
    """根据匹配编号取一张可读取的登记样本。"""
    try:
        for template in member_store.list_templates(mode):
            if template["member_id"] != mid:
                continue
            path = Path(template["source_image_path"]).resolve()
            if not path.is_relative_to((DATA / "enrollment").resolve()) or not path.is_file():
                continue
            try:
                img = read_bgr(path)
            except (ValueError, OSError):
                continue
            ratio = 210 / max(img.shape[:2])
            small = cv2.resize(img, None, fx=ratio, fy=ratio)
            return "data:image/png;base64," + base64.b64encode(cv2.imencode(".png",small)[1]).decode()
    except Exception:
        # 缩略图不可用时仍可展示算法返回的成员编号。
        return None
    return None


def timed_query(mode, path):
    """工作线程只处理本路查询，不访问 Streamlit 状态。"""
    start = perf_counter()
    try:
        result = integration.identify(mode, path)
    except Exception as exc:
        message = "算法未接入" if isinstance(exc, NotImplementedError) else str(exc)
        result = {"status": "error", "message": message}
    elapsed = perf_counter() - start
    return result, elapsed * 1000


def svg_uri(svg):
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()


def channel_icon(mode):
    if mode == "face":
        path = ("M4 14V5h9M35 5h9v9M4 34v9h9M44 34v9h-9 "
                "M12 23C10 4 38 4 36 23L34 31Q24 45 14 31Z "
                "M16 21h4m8 0h4M24 22l-1 5h2M20 31q4 3 8 0")
        ink = "#007669"
    else:
        path = ("M7 16Q22 -5 40 14M5 27C4 3 43 3 43 26 "
                "M6 35C12 27 5 16 22 14Q39 12 38 29L40 36 "
                "M11 40C18 32 10 19 23 19Q33 18 33 28Q33 35 36 41 "
                "M17 42C24 32 16 24 24 24Q28 24 28 30Q28 37 31 44M24 30Q25 38 22 44")
        ink = "#a55723"
    return svg_uri(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">'
                   f'<path d="{path}" fill="none" stroke="{ink}" stroke-width="2" '
                   'stroke-linecap="round" stroke-linejoin="round"/></svg>')


def image_input(mode, label, hint):
    with st.container(key=mode):
        title(label)
        screen = st.empty()
        file = uploader(label, f"{mode}_{state.get('revision', 0)}")
        if file is None:
            screen.html(f'<div class="emptyImage"><img src="{channel_icon(mode)}" alt="">{hint}</div>')
            return None, None
        try:
            img = decode(file)
        except (ValueError, cv2.error):
            screen.error("图片无法读取，请更换文件。")
            return file, None
        h, w = img.shape[:2]
        scale = min(1, 900/max(h, w))
        img = cv2.resize(img, (max(1, round(w*scale)), max(1, round(h*scale))))
        uri = "data:image/png;base64," + base64.b64encode(cv2.imencode(".png", img)[1]).decode()
        screen.html(f'<div class="sample"><img alt="{label}" src="{uri}"></div>')
        return file, uri


def example_portrait(index):
    hair = ["M13 28Q9 4 31 6Q55 2 50 29L41 15L19 23Z",
            "M10 48V24Q10 4 32 4Q54 4 54 25V48L46 46V22L31 12L17 22V46Z",
            "M14 27Q7 4 33 5Q56 3 49 28L44 17H20Z"][index % 3]
    color = ["#578f9b", "#6d83a6", "#318977", "#886e93", "#9a714e"][index % 5]
    return svg_uri(f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
      <rect width="64" height="64" fill="#edf3f5"/>
      <path d="M2 65Q6 48 32 49Q58 48 62 65" fill="{color}"/>
      <rect x="26" y="39" width="12" height="15" rx="4" fill="#e0ae8e"/>
      <ellipse cx="32" cy="29" rx="16" ry="20" fill="#f4cdb1"/>
      <path d="{hair}" fill="#29424c"/><g fill="#193544">
      <circle cx="24" cy="29" r="1.5"/><circle cx="40" cy="29" r="1.5"/></g>
      <path d="M27 38q5 4 10 0" stroke="#995d53" fill="none"/></svg>""")


def gallery_ids(modes):
    """界面只取有模板的成员编号，不向浏览器发送未匹配成员的登记图。"""
    return {mode: sorted({r["member_id"] for r in member_store.list_templates(mode)})
            for mode in modes}


def show_gallery(slot, galleries, previews, demo=False):
    """轮播登记编号，不假定算法的内部遍历顺序或逐人得分。"""
    total = max((len(ids) for ids in galleries.values()), default=0)
    if not total:
        slot.info("正在查询成员库…")
        return
    rows = []
    for mode, ids in galleries.items():
        if not ids:
            continue
        label = "人脸" if mode == "face" else "指纹"
        icon = channel_icon(mode)
        source = previews.get(mode) or icon
        tiles = []
        for i, mid in enumerate(ids):
            img = example_portrait(i) if demo and mode == "face" else icon
            tiles.append(f'<img src="{img}" alt="">{escape(str(mid))}')
        rows.append((mode, label, source, tiles))
    for step in range(total):
        parts = ['<div class="resultHead">' + ("比对示例" if demo else "资料库比对") + '</div>']
        for mode, label, source, tiles in rows:
            items = "".join(f'<div class="candidate {"on" if i == step else ""}">{tile}</div>'
                            for i, tile in enumerate(tiles))
            parts.append(f'<div class="compare {mode}"><div class="query"><img src="{source}" alt="待测图">'
                         f'{label}样本</div><strong>→</strong><div class="queue">{items}</div></div>')
        slot.html("".join(parts))
        sleep((.32 if demo else .19) + .18 * (step / max(1, total-1))**2)


def matched_card(name, mid, photo, source, heading):
    picture = f'<img class="portrait" src="{photo}" alt="{source}" title="{source}">' if photo else ""
    st.html(f'<div class="identity matched">{picture}<div><b>✓　{escape(heading)}</b>'
            f'<strong>{escape(str(name))}</strong><span>成员编号　{escape(str(mid))}</span></div></div>')


def show_example(slot, modes):
    ids = [f"{i:03d}" for i in range(1, 6)]
    show_gallery(slot, {mode: ids for mode in modes}, {}, demo=True)
    slot.empty()
    matched_card("示例成员", "003", example_portrait(2), "示例头像", "匹配成功 · 演示")
    st.caption("示例数据，不使用上传的图片。")


def query_files(files):
    """优先使用约定的统一入口；集成层尚未提供时仅通过单路转发入口调用。"""
    UPLOADS.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=UPLOADS) as tmp:
        paths = {m: stage_file(tmp, f, i) for i, (m, f) in enumerate(files.items(), 1)}
        dispatch = getattr(integration, "identify_inputs", None)
        if callable(dispatch):
            start = perf_counter()
            final = dispatch(face_image_path=paths.get("face"),
                             fingerprint_image_path=paths.get("fingerprint"))
            timings = {"total": (perf_counter() - start) * 1000}
            results = {}
            for m in paths:
                results[m] = final.get(m + "_result") or {
                    "status": "error", "message": final["errors"].get(m, "未返回单项结果")}
            return results, timings, final
        with ThreadPoolExecutor(max_workers=len(paths)) as workers:
            jobs = {m: workers.submit(timed_query, m, path) for m, path in paths.items()}
            pairs = {m: job.result() for m, job in jobs.items()}
        return {m: v[0] for m, v in pairs.items()}, {m: v[1] for m, v in pairs.items()}, None


def result_panel(results, timings, final, previews):
    heading, message, warn = summary(results)
    member = next(iter(results.values()))
    if final is not None:
        warn = final["status"] != "matched"
        member = final
        heading = {
            "matched": "综合识别通过" if len(results)==2 else "识别成功",
            "unknown": "组外成员", "invalid": "输入无效，请重新上传",
            "conflict": "人脸与指纹结果不一致，请重新上传",
            "unconfirmed": "综合验证未通过，请重新上传或检查登记样本",
            "error": "识别服务异常",
        }[final["status"]]
        message = final["message"] if final["message"] != heading else ""
        row("识别总耗时", f'{timings["total"]:.0f} ms')
    if not warn:
        mid = member["member_id"]
        member = member_store.get_member(mid)
        if not member:
            st.error("该成员已不存在，请重新识别。")
            return
        src = reference_photo("face", mid)
        source = "登记照" if src else "本次上传"
        matched_card(member["name"], mid, src or previews.get("face"), source, heading)
    else:
        st.html(f'<div class="identity problem"><div><b>{escape(heading)}</b>'
                f'{escape(message)}</div></div>')
    cols = st.columns(len(results))
    for col, (mode, result) in zip(cols, results.items()):
        with col:
            kind = "人脸" if mode == "face" else "指纹"
            detail = result.get("message", "")
            if result["status"] == "matched":
                detail = f'{result["name"]}（{result["member_id"]}）'
            elif result["status"] == "unknown":
                detail = "组外成员"
            row(kind+"识别", detail)
            if result.get("score") is not None:
                metric = {"cosine_similarity": "余弦相似度", "inlier_ratio": "内点比例"}
                row(metric.get(result.get("metric"), "匹配分数"), f'{result["score"]:.4f}')
            if mode in timings:
                row(kind+"处理耗时", f"{timings[mode]:.0f} ms")
            if result.get("visualization_path"):
                try:
                    image = read_bgr(result["visualization_path"])
                    st.image(image, channels="BGR", caption=kind+"匹配图", width="stretch")
                except (ValueError, OSError):
                    st.warning("匹配图无法读取。")


def request_query():
    state["pending_query"] = True


def recognition():
    files, previews = {}, {}
    modules = integration.get_algorithm_status()
    with st.container(key="inputs"):
        st.html('<div class="helpText">上传人脸或指纹即可识别，同时上传可核对是否为同一人。</div>')
        inputs = [("face", "人脸照片", "单人正面照"), ("fingerprint", "指纹图像", "与登记时相同的手指")]
        for col, (mode, label, hint) in zip(st.columns(2, gap="medium"), inputs):
            with col:
                file, preview = image_input(mode, label, hint)
                if file is not None:
                    files[mode] = file
                    previews[mode] = preview
        token = tuple((m, hashlib.sha256(f.getvalue()).digest()) for m, f in files.items())
        if state.get("last", (None,))[0] != token:
            state.pop("last", None)
        ready = bool(files) and all(previews.values())
        mode_label = "综合识别" if len(files)==2 else next((k for k,v in MODES.items() if v in files), "请至少上传一种图片")
        run = state.pop("pending_query", False) and ready
        with st.container(horizontal=True, vertical_alignment="center"):
            with st.container(width="stretch"):
                st.caption(mode_label + "　｜　JPG、PNG、BMP，单张不超过 10 MB。")
            st.button("重置", on_click=reset)
            st.button("开始识别", type="primary", disabled=not ready or run, on_click=request_query)
    with st.container(key="output"):
        with st.container(horizontal=True, vertical_alignment="center"):
            with st.container(width="stretch"):
                title("识别结果")
            example = st.button("查看比对示例", key="example", icon=":material/play_circle:")
        gallery = st.empty()
        if example:
            state.pop("last", None)
            show_example(gallery, tuple(files) or tuple(MODES.values()))
            return
        if run:
            state.pop("last", None)
            try:
                galleries = gallery_ids(files)
                with st.spinner("正在识别…"), ThreadPoolExecutor(max_workers=1) as pool:
                    job = pool.submit(query_files, files)
                    show_gallery(gallery, galleries, previews)
                    if not job.done():
                        gallery.info("正在获取识别结果…")
                    state["last"] = (token, *job.result())
                    gallery.empty()
            except Exception as exc:
                errors = {m: {"status": "error", "message": str(exc)} for m in files}
                state["last"] = (token, errors, {}, None)
            st.rerun()
        if "last" in state:
            _, results, timings, final = state["last"]
            result_panel(results, timings, final, previews)
        else:
            unavailable = [label[:2] for label,m in MODES.items()
                           if not modules[m]["source_present"] and (not files or m in files)]
            if unavailable:
                st.caption("、".join(unavailable)+"识别模块尚未接入。")
            elif not files:
                st.caption("请至少上传一种图片。")
            elif ready:
                st.caption("图片已载入，点击「开始识别」。")
            else:
                st.caption("请更换或移除无法读取的图片。")


def members(store):
    records = store.list_members()
    if flash := state.pop("flash", None):
        st.success(flash)
    left, right = st.columns([1,1.25], gap="medium")
    with left, st.container(key="library"):
        title("成员档案")
        ids = [f"{n:03d}" for n in range(1,6) if all(m["member_id"] != f"{n:03d}" for m in records)]
        with st.form("create", border=False, clear_on_submit=True):
            mid = st.selectbox("成员编号", ids, placeholder="编号已用完")
            name = st.text_input("姓名", placeholder="请输入成员姓名")
            if st.form_submit_button("新建成员", type="primary", width="stretch",
                                     disabled=not ids):
                if name.strip():
                    store.create_member(mid, name.strip())
                    state.flash = f"已创建成员 {mid}"
                    st.rerun()
                else:
                    st.warning("姓名不能为空。")
        st.divider()
        if not records:
            st.caption("暂无成员，请先创建第一份档案。")
        else:
            st.caption(f"已建档 {len(records)} / 5")
            for m in records:
                row(escape(m["member_id"]), m["name"])
    with right, st.container(key="reg"):
        title("登记样本")
        names = {m["member_id"]: m["name"] for m in records}
        target = st.selectbox("选择成员", list(names), format_func=lambda n:f"{n} · {names[n]}",
                              placeholder="请先新建成员")
        choice = st.radio("样本类型", ["人脸","指纹"], horizontal=True)
        mode = MODES[choice+"识别"]
        available = integration.get_algorithm_status()[mode]["source_present"]
        st.caption("建议每人登记 3–5 张不同次采集的图片。" + ("请使用同一根手指。" if mode=="fingerprint" else "每张图片只包含一人。"))
        files = uploader("批量选择样本", f"batch_{target}_{mode}_{state.get('batch',0)}", True)
        valid, skipped = [], []
        if files:
            cols = st.columns(3)
            for i, file in enumerate(files):
                try:
                    img = decode(file)
                    valid.append(file)
                    cols[i%3].image(img, channels="BGR", caption=file.name, width="stretch")
                except (ValueError, cv2.error):
                    skipped.append({"path": file.name, "reason": "文件无法解码"})
            if skipped:
                st.warning(f"可登记 {len(valid)} 张，已跳过 {len(skipped)} 张损坏图片。")
                for item in skipped:
                    st.text(f'{item["path"]}：{item["reason"]}')
        if not available:
            st.caption(f"{choice}算法未接入，目前仅支持预览。")
        if st.button("追加登记", type="primary", width="stretch", icon=":material/add_photo_alternate:",
                     disabled=not (target and files and available and valid)):
            with st.spinner("正在登记…"):
                res = enroll_files(mode, valid, target)
            count = res["saved_count"]
            if count:
                state.batch = state.get("batch",0)+1
                state["receipt"] = (target, choice, {**res, "rejected": skipped + res["rejected"]})
                st.rerun()
            st.error("登记未成功：" + res["message"])
            for item in res["rejected"]:
                st.text(f'{Path(item["path"]).name}：{item["reason"]}')
        if receipt := state.pop("receipt",None):
            mid, modality, res = receipt
            st.success(f'{mid} 已登记 {res["saved_count"]} 张{modality}样本，跳过 {len(res["rejected"])} 张。')
            for item in res["rejected"]:
                st.text(f'{Path(item["path"]).name}：{item["reason"]}')


def navigate(page):
    state.page = page
    reset()


if state.page not in ("身份识别","成员管理"):
    navigate("身份识别")

with st.container(key="top", horizontal=True, vertical_alignment="center"):
    with st.container(width="stretch"):
        st.html('<div class="brand">人脸与指纹识别系统</div>')
    for page in ("身份识别", "成员管理"):
        st.button(page, type="primary" if state.page == page else "secondary",
                  on_click=navigate, args=(page,))

try:
    member_store.init_db()
    if state.page == "身份识别":
        recognition()
    else:
        members(member_store)
except Exception as exc:
    report(exc)
