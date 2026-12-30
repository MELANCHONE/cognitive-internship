"""人脸调试页。正式库只读查询，个人测试库与正式库隔离。"""

from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
import streamlit as st

import config
import integration
import member_store
from contracts import RecognitionError
from demos.camera_input import camera_input
from face import DEFAULT_MARGIN, DEFAULT_THRESHOLD, extract_face_feature, parameters, recognize_face
from face_core.engine import decode_image

SAMPLES = Path(__file__).resolve().parents[1] / "data" / "face_demo" / "samples"
A = SAMPLES / "astronaut.png"
B = SAMPLES / "grace_hopper.jpg"
EXTENSIONS = ["png", "jpg", "jpeg", "bmp", "webp"]


def show_images(result):
    if result.get("annotated") is None:
        return
    left, right = st.columns([3, 2])
    left.image(result["annotated"], channels="BGR", width="stretch",
               caption=f"检测到 {result['face_count']} 张脸 · 绿框为人脸，橙点为关键点")
    if result.get("aligned") is not None:
        right.image(result["aligned"], channels="BGR", width=224,
                    caption="对齐后的输入图 · 112 × 112")
        right.metric("人脸检测分数", f"{result['faces'][0]['score']:.3f}")


def show_match(result, threshold):
    if result["success"]:
        st.success(f"识别成功 · 成员 {result['member_id']}")
    elif result["status"] == "unknown":
        st.warning("非组内成员 · 最高相似度低于阈值")
    else:
        st.warning(result["message"])
    score = result["similarity"]
    if score is not None:
        cols = st.columns(3)
        cols[0].metric("最高余弦相似度", f"{score:.4f}")
        cols[1].metric("识别阈值", f"{threshold:.3f}")
        gap = result["gap"]
        cols[2].metric("前两名分差", "仅一名成员" if gap is None else f"{gap:.4f}")
    show_images(result)


def example(threshold, margin):
    st.subheader("用两张样例图检查识别流程")
    st.write("样例 A 已作为唯一成员。选择待测图片，查看检测、对齐和匹配结果。")
    if not A.is_file() or not B.is_file():
        st.info("本机没有演示照片。请选择侧栏的「个人测试」上传已获授权的照片。")
        return
    enrolled = extract_face_feature(A)
    if not enrolled["success"]:
        st.error(enrolled["message"])
        return
    case = st.radio("待测图片", ["样例 A 的镜像", "样例 B", "双人合照", "空白图片"], horizontal=True)
    a = decode_image(A)
    if case == "样例 A 的镜像":
        query = cv2.flip(a, 1)
    elif case == "样例 B":
        query = B
    elif case == "双人合照":
        query = cv2.hconcat([a, cv2.resize(decode_image(B), a.shape[1::-1])])
    else:
        query = a * 0
    result = recognize_face(query, {"A": [enrolled["feature"]]}, threshold=threshold,
                            margin=margin, return_images=True)
    show_match(result, threshold)
    st.caption("镜像图与录入图来自同一照片，只用于检查流程。两张样例来自 scikit-image 和 Matplotlib。")


def query_photo(key):
    mode = st.radio("图片来源", ["本地上传", "摄像头拍照"], horizontal=True, key=f"source{key}")
    if mode == "摄像头拍照":
        return camera_input(key=f"camera{key}")
    return st.file_uploader("待识别照片", type=EXTENSIONS, key=f"query{key}", max_upload_size=16)


def personal(threshold, margin):
    db = st.session_state.setdefault("templates", {})
    if "generation" not in st.session_state:
        st.session_state.generation = 0
    epoch = st.session_state.generation
    st.caption("仅使用本人或已获同意的照片。特征只保留在当前会话，刷新页面后可能丢失。")
    st.subheader("1　录入成员")
    with st.form("enroll" + str(epoch), clear_on_submit=True):
        member_id = st.text_input("成员编号", placeholder="例如 001，同一编号可追加多张照片").strip()
        photos = st.file_uploader("选择一张或多张单人照", type=EXTENSIONS,
                                  accept_multiple_files=True, max_upload_size=16)
        submit = st.form_submit_button("录入当前成员", type="primary")
    if submit:
        if not member_id or not photos:
            st.warning("请输入成员编号并选择至少一张照片。")
        else:
            added = 0
            preview = None
            for photo in photos:
                item = extract_face_feature(photo, return_images=True)
                if not item["success"]:
                    st.warning(f"{photo.name} · {item['message']}")
                    continue
                db.setdefault(member_id, []).append(item["feature"])
                preview = item
                added += 1
            if added:
                st.success(f"成员 {member_id} 已新增 {added} 张样本。")
                with st.expander("查看本次最后一张成功录入的照片"):
                    show_images(preview)

    if not db:
        st.info("录入一名成员后即可开始识别。")
        return
    st.table([{"成员编号": mid, "已录入样本数": len(samples)} for mid, samples in db.items()])
    if st.button("清空本次测试库"):
        st.session_state.templates = {}
        st.session_state.generation += 1
        st.rerun()
    st.subheader("2　识别一张新照片")
    photo = query_photo(epoch)
    if photo is not None:
        result = recognize_face(photo, db, threshold=threshold, margin=margin, return_images=True)
        show_match(result, threshold)


def persistent():
    st.subheader("正式库识别")
    if not config.DB_PATH.is_file():
        st.info("还没有正式成员库。请按接口说明运行批量登记。")
        return
    records = member_store.list_templates("face")
    if not records:
        st.info("成员库中还没有人脸模板。")
        return
    counts = Counter(r["member_id"] for r in records)
    threshold, margin = parameters()
    st.caption(f"{len(counts)} 名成员 · {len(records)} 个模板 · 识别阈值 {threshold:.3f} · 最小分差 {margin:.3f}")
    with st.expander("查看已登记样本数"):
        st.table([{"成员编号": m, "模板数": n} for m, n in sorted(counts.items())])
    photo = query_photo("official")
    if photo is None:
        return
    try:
        image = decode_image(photo)
    except (ValueError, cv2.error):
        st.warning("无法解码图片，请更换文件。")
        return
    st.image(image, channels="BGR", width=320, alt="本次待识别的单人照片")
    if not st.button("开始识别", type="primary"):
        return
    uploads = config.DATA_DIR / "uploads"
    uploads.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=uploads) as folder:
        path = Path(folder) / "query.img"
        path.write_bytes(photo.getvalue())
        result = integration.identify("face", path)
    if result["status"] == "matched":
        st.success(f"识别成功 · 编号 {result['member_id']}")
        st.text(result["name"])
    elif result["status"] == "unknown":
        st.warning("组外成员")
    else:
        st.warning(result["message"])
    if result["score"] is not None:
        st.metric("最高余弦相似度", f"{result['score']:.4f}")
    with st.expander("查看检测框和对齐图"):
        show_images(extract_face_feature(image, return_images=True))


def main():
    st.set_page_config(page_title="人脸识别测试", page_icon="🔎", layout="centered")
    st.title("人脸识别测试")
    st.caption("YuNet 人脸检测　/　SFace 128 维特征　/　余弦匹配")
    with st.sidebar:
        st.header("测试模式")
        mode = st.radio("选择测试库", ["正式库识别", "样例演示", "个人测试"], label_visibility="collapsed")
    if mode == "正式库识别":
        try:
            persistent()
        except (RecognitionError, OSError) as exc:
            st.error(f"识别服务异常 · {exc}")
        return
    with st.sidebar:
        st.divider()
        st.subheader("判定参数")
        threshold = st.slider("识别阈值", 0.0, 1.0, DEFAULT_THRESHOLD, 0.001, format="%.3f")
        margin = st.slider("最小分差", 0.0, 1.0, DEFAULT_MARGIN, 0.001, format="%.3f")
        st.caption("相似度越高越接近。调高识别阈值会让通过条件更严格。两名成员分差过小时会提示重拍。")
        st.caption("相似度不是识别概率。默认值需用实际采集的照片校准。")
    if mode == "样例演示":
        example(threshold, margin)
    else:
        personal(threshold, margin)


if __name__ == "__main__":
    main()
