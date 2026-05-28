import os
import streamlit as st
import requests
from datetime import datetime, date, timedelta

import config

# 绕过系统代理，直连本地后端
os.environ["NO_PROXY"] = "127.0.0.1,localhost," + os.environ.get("NO_PROXY", "")

st.set_page_config(page_title="RAG 知识库助手", page_icon="", layout="wide")

TEXT_EXTS = config.TEXT_EXTS
UPLOAD_DIR = config.DATA_DIR
API_BASE = config.API_BASE

st.html("""
<style>
    [data-testid="stSidebar"] button {
        min-height: 0 !important;
        padding: 0.15rem 0.35rem !important;
        font-size: 0.85rem !important;
        line-height: 1 !important;
        display: inline-flex !important;
        align-items: center !important;
        justify-content: center !important;
    }
    [data-testid="stSidebarContent"] {
        display: flex !important;
        flex-direction: column !important;
    }
</style>
""")


def format_size(size_bytes):
    for unit in ("B", "KB", "MB", "GB"):
        if size_bytes < 1024:
            return f"{size_bytes:.1f} {unit}"
        size_bytes /= 1024
    return f"{size_bytes:.1f} TB"


def read_docx(file_path):
    from docx import Document

    doc = Document(file_path)
    paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
    return "\n\n".join(paragraphs)


def read_file_content(file_path):
    ext = os.path.splitext(file_path)[1].lower()
    try:
        if ext == ".docx":
            return read_docx(file_path)
        if ext == ".pdf":
            import fitz
            doc = fitz.open(file_path)
            text = "\n\n".join(page.get_text() for page in doc)
            doc.close()
            return text if text.strip() else "(PDF 无可提取文本)"
        if ext in TEXT_EXTS:
            with open(file_path, "r", encoding="utf-8") as f:
                return f.read()
        return f"[不支持预览] 文件类型 {ext} 暂不支持文本预览"
    except UnicodeDecodeError:
        with open(file_path, "rb") as f:
            return f"[编码错误] 无法以 UTF-8 解码\n前 200 字节:\n{f.read(200)}"
    except Exception as e:
        return f"[读取失败] {e}"


def init_session():
    defaults = {
        "messages": [],
        "session_id": None,
        "upload_key": 0,
        "dialog_view": None,
        "dialog_delete": None,
        "dialog_kb": False,
        "dialog_help": False,
        "dialog_about": False,
        "session_to_delete": None,
        "session_list": [],
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v

    if st.session_state.session_id is None:
        import uuid

        st.session_state.session_id = str(uuid.uuid4())


def load_sessions():
    try:
        resp = requests.get(f"{API_BASE}/sessions", timeout=5)
        if resp.ok:
            st.session_state.session_list = resp.json().get("sessions", [])
    except Exception:
        pass


def switch_session(sid):
    st.session_state.session_id = sid
    try:
        resp = requests.get(f"{API_BASE}/session/{sid}/messages", timeout=5)
        if resp.ok:
            msgs = resp.json().get("messages", [])
            st.session_state.messages = [
                {"role": m["role"], "content": m["content"]} for m in msgs
            ]
    except Exception:
        st.session_state.messages = []


def group_sessions(sessions):
    today = date.today()
    yesterday = today - timedelta(days=1)

    groups = {"today": [], "yesterday": [], "earlier": []}
    for s in sessions:
        try:
            created = datetime.fromisoformat(s["created_at"]).date()
        except Exception:
            groups["earlier"].append(s)
            continue
        if created == today:
            groups["today"].append(s)
        elif created == yesterday:
            groups["yesterday"].append(s)
        else:
            groups["earlier"].append(s)

    result = []
    if groups["today"]:
        result.append(("今天", groups["today"]))
    if groups["yesterday"]:
        result.append(("昨天", groups["yesterday"]))
    if groups["earlier"]:
        result.append(("更早", groups["earlier"]))
    return result


# ======================== Dialogs ========================


@st.dialog("文件内容", width="large")
def show_content_dialog(file_path, file_name):
    st.caption(f"文件: **{file_name}**  |  大小: {format_size(os.path.getsize(file_path))}")
    st.divider()
    content = read_file_content(file_path)
    st.code(content if content else "(空文件)", language=None)


@st.dialog("确认删除文件")
def confirm_delete_dialog(file_path, file_name):
    st.warning(f"确认删除 **{file_name}**？此操作不可撤销，将从向量库中一并移除。")
    c1, c2 = st.columns(2)
    with c1:
        if st.button("确认删除", use_container_width=True):
            try:
                requests.delete(f"{API_BASE}/files/{file_name}", timeout=10)
            except Exception:
                pass
            if os.path.exists(file_path):
                os.remove(file_path)
            st.rerun()
    with c2:
        if st.button("取消", use_container_width=True):
            st.rerun()


@st.dialog("确认删除会话")
def session_delete_dialog(sid, title):
    st.warning(f"确认删除会话「**{title}**」？")
    c1, c2 = st.columns(2)
    with c1:
        if st.button("确认删除", use_container_width=True, key="confirm_del_session"):
            try:
                requests.delete(f"{API_BASE}/session/{sid}", timeout=5)
            except Exception:
                pass
            if st.session_state.session_id == sid:
                import uuid

                st.session_state.session_id = str(uuid.uuid4())
                st.session_state.messages = []
            st.session_state.session_to_delete = None
            st.rerun()
    with c2:
        if st.button("取消", use_container_width=True):
            st.session_state.session_to_delete = None
            st.rerun()


@st.dialog("知识库管理", width="large")
def kb_management_dialog():
    st.subheader("上传文档")
    uploaded_files = st.file_uploader(
        "选择文件上传到知识库",
        type=config.ALLOWED_UPLOAD_TYPES,
        accept_multiple_files=True,
        key=f"kb_uploader_{st.session_state.upload_key}",
    )
    if uploaded_files:
        os.makedirs(UPLOAD_DIR, exist_ok=True)
        for f in uploaded_files:
            file_path = os.path.join(UPLOAD_DIR, f.name)
            with open(file_path, "wb") as fh:
                fh.write(f.getbuffer())
        st.session_state.upload_key += 1
        st.rerun()

    st.divider()

    st.subheader("已上传文档")
    if os.path.isdir(UPLOAD_DIR):
        docs = sorted(
            d
            for d in os.listdir(UPLOAD_DIR)
            if os.path.isfile(os.path.join(UPLOAD_DIR, d)) and not d.endswith(".db")
        )
        if docs:
            st.caption(f"共 {len(docs)} 个文件")
            for i, doc in enumerate(docs):
                fp = os.path.join(UPLOAD_DIR, doc)
                size = os.path.getsize(fp)
                c1, c2, c3 = st.columns([5, 0.7, 0.7])
                with c1:
                    st.text(f"{doc}  ({format_size(size)})")
                with c2:
                    if st.button("查看", key=f"kb_view_{i}", help=f"查看 {doc}"):
                        st.session_state.dialog_view = fp
                        st.rerun()
                with c3:
                    if st.button("删除", key=f"kb_del_{i}", help=f"删除 {doc}"):
                        st.session_state.dialog_delete = fp
                        st.rerun()
        else:
            st.info("暂无文档，请上传")
    else:
        st.info("暂无文档，请上传")

    st.divider()
    if st.button("重建知识库索引", use_container_width=True):
        with st.spinner("正在重建索引..."):
            try:
                resp = requests.post(f"{API_BASE}/index/rebuild", timeout=60)
                st.success("索引重建完成" if resp.ok else f"失败: {resp.text}")
            except requests.ConnectionError:
                st.error("无法连接后端服务")
            except Exception as e:
                st.error(str(e))


@st.dialog("帮助与反馈", width="medium")
def help_dialog():
    st.markdown("""
    ### 使用说明

    - **新对话**：点击左侧「新对话」开始一个新的对话
    - **知识库**：通过左侧用户菜单 - 知识库管理，上传文档到知识库
    - **问答**：在对话框中输入问题，AI 将基于知识库内容回答
    - **切换对话**：点击左侧历史对话即可切换

    ### 反馈与建议

    如有问题或建议，请联系管理员。
    """)


@st.dialog("关于", width="medium")
def about_dialog():
    st.markdown(f"""
    ### RAG 知识库助手

    基于 RAG（检索增强生成）技术的智能知识库问答系统。

    - **LLM**：{config.LLM_MODEL}
    - **Embedding**：{config.EMBEDDING_MODEL}
    - **Reranker**：{config.RERANKER_MODEL}
    """)


# ======================== Sidebar ========================


def render_sidebar():
    with st.sidebar:
        st.markdown("### RAG 知识库助手")

        if st.button("新对话", use_container_width=True, type="primary"):
            import uuid

            st.session_state.session_id = str(uuid.uuid4())
            st.session_state.messages = []
            st.rerun()

        st.divider()

        load_sessions()
        st.caption("对话历史")

        sessions = st.session_state.get("session_list", [])
        if not sessions:
            st.info("暂无历史对话，开始一个新对话吧")
        else:
            for group_name, group in group_sessions(sessions):
                st.caption(group_name)
                for s in group:
                    c1, c2 = st.columns([5, 0.8])
                    is_active = s["id"] == st.session_state.session_id
                    with c1:
                        label = s["title"]
                        btn_type = "primary" if is_active else "secondary"
                        if st.button(
                            label,
                            key=f"session_{s['id']}",
                            use_container_width=True,
                            type=btn_type,
                            help=f"{s.get('message_count', 0)} 条消息 | {s.get('created_at', '')}",
                        ):
                            switch_session(s["id"])
                            st.rerun()
                    with c2:
                        if st.button("刪", key=f"dels_{s['id']}", help="删除此会话"):
                            st.session_state.session_to_delete = s["id"]
                            st.rerun()

        # 弹性空白区域 — 把用户按钮推到底部
        st.markdown(
            '<div style="flex: 1; min-height: 1rem;"></div>',
            unsafe_allow_html=True,
        )

        st.divider()

        with st.popover("用户", use_container_width=True):
            if st.button("知识库管理", use_container_width=True):
                st.session_state.dialog_kb = True
                st.rerun()
            if st.button("帮助与反馈", use_container_width=True):
                st.session_state.dialog_help = True
                st.rerun()
            if st.button("关于", use_container_width=True):
                st.session_state.dialog_about = True
                st.rerun()


# ======================== Chat Area ========================


def render_chat():
    st.title("🤖 RAG知识库助手")

    if not st.session_state.messages and st.session_state.session_id:
        try:
            resp = requests.get(
                f"{API_BASE}/session/{st.session_state.session_id}/messages",
                timeout=5,
            )
            if resp.ok:
                msgs = resp.json().get("messages", [])
                st.session_state.messages = [
                    {"role": m["role"], "content": m["content"]} for m in msgs
                ]
        except Exception:
            pass

    for msg in st.session_state.messages:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

    if prompt := st.chat_input("请输入你的问题..."):
        st.session_state.messages.append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)

        with st.chat_message("assistant"):
            with st.spinner("思考中..."):
                placeholder = st.empty()
                try:
                    resp = requests.post(
                        f"{API_BASE}/chat/rag",
                        json={
                            "query": prompt,
                            "session_id": st.session_state.session_id,
                        },
                        timeout=120,
                    )
                    if resp.ok:
                        answer = resp.json().get("answer", "未获取到回答")
                    else:
                        answer = f"❌ 请求失败: {resp.status_code}"
                except requests.ConnectionError:
                    answer = "⚠️ 无法连接到后端服务，请确保后端已启动。"
                except Exception as e:
                    answer = f"⚠️ 出错了: {e}"

            placeholder.markdown(answer)
        st.session_state.messages.append({"role": "assistant", "content": answer})
        st.rerun()


# ======================== Main ========================


def main():
    init_session()

    delete_sid = st.session_state.get("session_to_delete")
    if delete_sid:
        title = "未知会话"
        for s in st.session_state.get("session_list", []):
            if s["id"] == delete_sid:
                title = s["title"]
                break
        session_delete_dialog(delete_sid, title)

    view_target = st.session_state.get("dialog_view")
    delete_target = st.session_state.get("dialog_delete")
    if view_target:
        st.session_state.dialog_view = None
        show_content_dialog(view_target, os.path.basename(view_target))
    if delete_target:
        st.session_state.dialog_delete = None
        confirm_delete_dialog(delete_target, os.path.basename(delete_target))

    if st.session_state.get("dialog_kb"):
        st.session_state.dialog_kb = False
        kb_management_dialog()
    if st.session_state.get("dialog_help"):
        st.session_state.dialog_help = False
        help_dialog()
    if st.session_state.get("dialog_about"):
        st.session_state.dialog_about = False
        about_dialog()

    render_sidebar()
    render_chat()


if __name__ == "__main__":
    main()
