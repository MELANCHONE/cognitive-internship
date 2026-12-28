"""Integration-owner workbench; launch with streamlit run device_debug.py."""

import streamlit as st

from contracts import RecognitionError
from devices.camera import Camera
from devices.diagnostics import probe_camera, probe_fingerprint
from devices.zkfinger import FingerprintReader, resolve_dll_path
import member_store


def _show_image(image, caption):
    if image.ndim == 2:
        st.image(image, caption=caption)
    else:
        st.image(image, caption=caption, channels="BGR")


def main():
    st.set_page_config(page_title="成员管理与设备调试", layout="wide")
    st.title("成员管理与设备调试")
    st.caption("采集原始图片并关联成员，供后续人脸、指纹算法登记使用。")
    st.info("保存采集图片后，还需要算法模块提取特征并登记模板，才能进行身份识别。")
    try:
        member_store.init_db()
        members = member_store.list_members()
    except RecognitionError as error:
        st.error(str(error))
        return

    with st.form("create_member", clear_on_submit=True):
        st.subheader("新建成员")
        first, second = st.columns(2)
        member_id = first.text_input("成员编号", placeholder="例如 001")
        name = second.text_input("姓名")
        submitted = st.form_submit_button("创建成员")
    if submitted:
        try:
            member_store.create_member(member_id.strip(), name)
            members = member_store.list_members()
            st.success("成员创建成功。")
        except (ValueError, RecognitionError) as error:
            st.error(str(error))

    if members:
        st.dataframe(members, hide_index=True)
    else:
        st.info("还没有成员，可先创建成员，也可以直接测试设备采集。")
    names = {member["member_id"]: member["name"] for member in members}
    selected_id = st.selectbox(
        "采集图片关联成员", [None, *names],
        format_func=lambda value: "仅采集测试，不关联成员" if value is None else f"{value} · {names[value]}",
    )

    camera_tab, finger_tab = st.tabs(["摄像头", "指纹仪"])
    with camera_tab:
        camera_index = int(st.number_input("摄像头索引", min_value=0, value=0, step=1))
        st.caption("使用运行本程序的电脑上的摄像头；一次采集一张图片。")
        if st.button("检测摄像头"):
            with st.spinner("正在检查摄像头……"):
                st.json(probe_camera(camera_index))
        if st.button("采集并保存人脸源图"):
            try:
                with st.spinner("正在采集……"):
                    with Camera(index=camera_index) as camera:
                        image = camera.capture()
                    record = member_store.save_capture(
                        selected_id, "face", image, "camera",
                        {"device_index": camera_index, "width": image.shape[1], "height": image.shape[0]},
                    )
                st.session_state["camera_capture"] = (image, record)
                st.success("图片已保存。")
            except (ValueError, RecognitionError) as error:
                st.error(str(error))
        if "camera_capture" in st.session_state:
            image, record = st.session_state["camera_capture"]
            _show_image(image, f"采集时关联成员：{record['member_id'] or '无'}")
            st.code(record["image_path"], language=None)

    with finger_tab:
        dll_path = st.text_input("ZKFinger 原生 DLL 路径", value=str(resolve_dll_path()))
        finger_index = int(st.number_input("指纹仪索引", min_value=0, value=0, step=1))
        timeout = float(st.number_input("等待按指时间（秒）", min_value=1, max_value=60, value=10))
        if st.button("检测指纹仪"):
            with st.spinner("正在检查运行库、驱动和设备……"):
                st.json(probe_fingerprint(finger_index, dll_path))
        if st.button("采集并保存指纹源图"):
            try:
                with st.spinner("请将手指放在指纹仪上，等待采集……"):
                    with FingerprintReader(index=finger_index, dll_path=dll_path) as reader:
                        image = reader.capture(timeout_seconds=timeout)
                    record = member_store.save_capture(
                        selected_id, "fingerprint", image, "zkfinger",
                        {"device_index": finger_index, "width": image.shape[1], "height": image.shape[0]},
                    )
                st.session_state["fingerprint_capture"] = (image, record)
                st.success("图片已保存。")
            except (ValueError, RecognitionError) as error:
                st.error(str(error))
        if "fingerprint_capture" in st.session_state:
            image, record = st.session_state["fingerprint_capture"]
            _show_image(image, f"采集时关联成员：{record['member_id'] or '无'}")
            st.code(record["image_path"], language=None)

    st.subheader("最近的采集记录")
    try:
        captures = member_store.list_captures()[:20]
        if captures:
            st.dataframe([{key: row[key] for key in ("member_id", "modality", "source", "image_path", "created_at")}
                          for row in captures], hide_index=True)
        else:
            st.caption("还没有采集记录。")
    except RecognitionError as error:
        st.error(str(error))


if __name__ == "__main__":
    main()
