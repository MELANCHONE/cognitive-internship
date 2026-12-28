"""Member-management workbench: streamlit run member_debug.py."""

import streamlit as st

from contracts import RecognitionError
from integration import get_algorithm_status
import member_store


def _finish(message):
    st.session_state["member_notice"] = message
    st.rerun()


def main():
    st.set_page_config(page_title="成员管理", layout="wide")
    st.title("成员管理")
    st.caption("维护成员资料、算法模板索引，并检查模块联调状态。")
    try:
        member_store.init_db()
        members = member_store.list_members()
        statistics = member_store.get_statistics()
    except RecognitionError as error:
        st.error(str(error))
        return
    if "member_notice" in st.session_state:
        st.success(st.session_state.pop("member_notice"))
    columns = st.columns(3)
    columns[0].metric("成员数量", statistics["member_count"])
    columns[1].metric("人脸模板索引", statistics["face_template_count"])
    columns[2].metric("指纹模板索引", statistics["fingerprint_template_count"])
    names = {member["member_id"]: member["name"] for member in members}
    member_tab, template_tab, check_tab = st.tabs(["成员资料", "模板索引", "联调检查"])

    with member_tab:
        with st.form("create_member", clear_on_submit=True):
            st.subheader("新建成员")
            first, second = st.columns(2)
            member_id = first.text_input("成员编号", placeholder="例如 001", key="new_member_id")
            name = second.text_input("姓名", key="new_member_name")
            submitted = st.form_submit_button("创建成员", key="create_member_button")
        if submitted:
            try:
                member_store.create_member(member_id.strip(), name)
                _finish("成员创建成功。")
            except (ValueError, RecognitionError) as error:
                st.error(str(error))
        keyword = st.text_input("按编号或姓名搜索", key="member_search")
        try:
            st.dataframe(member_store.list_members(keyword), hide_index=True)
        except (ValueError, RecognitionError) as error:
            st.error(str(error))
        if members:
            selected = st.selectbox(
                "选择要维护的成员", list(names), key="edit_member",
                format_func=lambda value: f"{value} · {names[value]}",
            )
            with st.form("rename_member"):
                new_name = st.text_input("修改姓名", value=names[selected], key=f"rename_{selected}")
                renamed = st.form_submit_button("保存姓名", key="rename_member_button")
            if renamed:
                try:
                    member_store.update_member(selected, new_name)
                    _finish("姓名已更新。")
                except (ValueError, RecognitionError) as error:
                    st.error(str(error))
            confirmed = st.checkbox("确认删除该成员及其模板索引，保留源图片和特征文件",
                                    key=f"confirm_member_{selected}")
            if st.button("删除成员", disabled=not confirmed, key="delete_member_button"):
                try:
                    member_store.delete_member(selected, cascade=True)
                    _finish("成员及其模板索引已删除，原文件保留。")
                except (ValueError, RecognitionError) as error:
                    st.error(str(error))
        else:
            st.info("还没有成员，请先创建成员。")

    with template_tab:
        modality = st.selectbox("模板类型", ["face", "fingerprint"], key="template_modality")
        template_member = st.selectbox(
            "按成员筛选", [None, *names], key="template_member",
            format_func=lambda value: "全部成员" if value is None else f"{value} · {names[value]}",
        )
        try:
            templates = member_store.list_templates(modality, template_member)
            if templates:
                st.dataframe([{key: record[key] for key in
                               ("template_id", "member_id", "name", "template_path", "source_image_path")}
                              for record in templates], hide_index=True)
                template_id = st.selectbox("选择模板索引", [item["template_id"] for item in templates],
                                           key="template_id")
                record = next(item for item in templates if item["template_id"] == template_id)
                st.json(record["metadata"])
                confirmed = st.checkbox("确认移除所选模板索引，保留源图片和特征文件",
                                        key=f"confirm_template_{template_id}")
                if st.button("移除模板索引", disabled=not confirmed, key="delete_template_button"):
                    member_store.delete_template(template_id)
                    _finish("模板索引已移除，原文件保留。")
            else:
                st.caption("暂无符合条件的模板索引，等待算法模块完成登记。")
        except (ValueError, RecognitionError) as error:
            st.error(str(error))

    with check_tab:
        st.subheader("算法代码接入状态")
        st.caption("这里只检查算法源文件是否存在；模型能否加载、识别效果如何，需要与算法负责人另行验证。")
        st.json(get_algorithm_status())
        if st.button("运行数据完整性检查", key="integrity_button"):
            st.session_state["integrity_report"] = member_store.check_integrity()
        if "integrity_report" in st.session_state:
            report = st.session_state["integrity_report"]
            st.caption("下方为上次检查结果，修改数据后可重新运行检查。")
            if report["ok"]:
                st.success("数据完整性检查通过。")
            else:
                st.error("发现需要处理的数据问题。")
            st.json(report)


if __name__ == "__main__":
    main()
