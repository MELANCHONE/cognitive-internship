"""在浏览器端选择和预览摄像头，只把用户拍摄的单张 JPEG 交给识别流程。"""

from base64 import b64decode
from io import BytesIO
from pathlib import Path

import streamlit as st


_camera = st.components.v2.component(
    "face_camera",
    html="""
    <label for="device">选择摄像头</label>
    <div class="row">
        <select id="device" disabled><option value="">系统默认摄像头</option></select>
        <button type="button" id="refresh">刷新设备</button>
    </div>
    <video muted autoplay playsinline hidden aria-label="摄像头实时预览"></video>
    <div class="row">
        <button type="button" id="action" disabled>拍照</button>
        <button type="button" id="stop" hidden>关闭摄像头</button>
        <span role="status" aria-live="polite"></span>
    </div>
    """,
    css="""
    label, span { font-size: .875rem; }
    .row { display: flex; align-items: center; flex-wrap: wrap; gap: .5rem; margin: .4rem 0; }
    select, button {
        font: inherit; color: var(--st-text-color); background: var(--st-background-color);
        border: 1px solid var(--st-border-color); border-radius: .5rem;
        padding: .45rem .75rem; min-height: 2.5rem;
    }
    select { flex: 1; min-width: 0; background: var(--st-secondary-background-color); }
    button:enabled, select:enabled { cursor: pointer; }
    button:disabled { opacity: .55; }
    button:enabled:hover, button:focus-visible, select:focus-visible { border-color: var(--st-primary-color); }
    video { width: 100%; max-height: 46vh; object-fit: contain; border-radius: .5rem; background: #111; }
    """,
    js=Path(__file__).with_suffix(".js").read_text(encoding="utf-8"),
)


def camera_input(key: str) -> BytesIO | None:
    captured = bool(st.session_state.get(key, {}).get("photo"))
    result = _camera(key=key, data={"captured": captured}, on_photo_change=lambda: None)
    encoded = result.get("photo")
    if not encoded:
        return None
    try:
        if not isinstance(encoded, str) or len(encoded) > 16 * 1024 * 1024:
            raise ValueError
        photo = b64decode(encoded, validate=True)
        if not photo.startswith(b"\xff\xd8"):
            raise ValueError
    except ValueError:
        st.warning("未收到有效的摄像头照片，请重拍。")
        return None
    return BytesIO(photo)
