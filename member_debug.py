"""Member-management workbench: streamlit run member_debug.py."""

import streamlit as st

from contracts import RecognitionError
import member_store


def main():
    st.set_page_config(page_title="成员管理", layout="wide")
    st.title("成员管理")
    st.caption("维护小组成员资料，查看已登记的算法模板索引。")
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

    st.subheader("成员列表")
    if not members:
        st.info("还没有成员，请先创建成员。")
        return
    st.dataframe(members, hide_index=True)
    names = {member["member_id"]: member["name"] for member in members}
    selected_id = st.selectbox(
        "查看成员模板索引", list(names),
        format_func=lambda value: f"{value} · {names[value]}",
    )
    try:
        templates = [
            record
            for modality in ("face", "fingerprint")
            for record in member_store.list_templates(modality)
            if record["member_id"] == selected_id
        ]
        if templates:
            st.dataframe([{key: record[key] for key in
                           ("template_id", "modality", "template_path", "source_image_path")}
                          for record in templates], hide_index=True)
        else:
            st.caption("该成员暂无算法模板，请与算法负责人完成登记接口联调。")
    except RecognitionError as error:
        st.error(str(error))


if __name__ == "__main__":
    main()
