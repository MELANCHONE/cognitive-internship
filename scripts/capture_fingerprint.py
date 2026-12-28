"""Local, optional Live20R image collection; independent of the project UI."""

from __future__ import annotations

import argparse
import base64
import ctypes as ct
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import queue
import re
import sys
import threading
import time
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cv2
import numpy as np

import config


class CaptureError(RuntimeError):
    """Driver, device or acquisition failure."""


def capture_image(cancel: threading.Event, timeout: float = 20) -> np.ndarray:
    """Read one raw grayscale image using the vendor's stdcall C API.

    The official combined acquisition API also fills a temporary vendor
    template, which is discarded. No vendor matching is used. All handles
    belong to this thread and are closed before returning or cancelling.
    """
    if sys.platform != "win32":
        raise CaptureError("Live20R 采集仅支持已安装厂商驱动的 Windows。")
    system = "System32" if ct.sizeof(ct.c_void_p) == 8 else "SysWOW64"
    dll = Path(os.environ.get("SystemRoot", r"C:\Windows")) / system / "libzkfp.dll"
    try:
        sdk = ct.WinDLL(str(dll))
    except OSError as error:
        raise CaptureError("无法加载 ZKFinger SDK，请检查驱动及 Python 位数。") from error
    signatures = {
        "ZKFPM_Init": ([], ct.c_int),
        "ZKFPM_Terminate": ([], ct.c_int),
        "ZKFPM_GetDeviceCount": ([], ct.c_int),
        "ZKFPM_OpenDevice": ([ct.c_int], ct.c_void_p),
        "ZKFPM_CloseDevice": ([ct.c_void_p], ct.c_int),
        "ZKFPM_DBInit": ([], ct.c_void_p),
        "ZKFPM_DBFree": ([ct.c_void_p], ct.c_int),
        "ZKFPM_SetParameters": ([ct.c_void_p, ct.c_int, ct.POINTER(ct.c_ubyte),
                                  ct.c_uint], ct.c_int),
        "ZKFPM_GetParameters": ([ct.c_void_p, ct.c_int, ct.POINTER(ct.c_ubyte),
                                  ct.POINTER(ct.c_uint)], ct.c_int),
        "ZKFPM_AcquireFingerprint": ([ct.c_void_p, ct.POINTER(ct.c_ubyte), ct.c_uint,
                                       ct.POINTER(ct.c_ubyte), ct.POINTER(ct.c_uint)], ct.c_int),
    }
    for name, (args, result) in signatures.items():
        try:
            function = getattr(sdk, name)
        except AttributeError as error:
            raise CaptureError(f"SDK 缺少接口 {name}，请检查安装版本。") from error
        function.argtypes, function.restype = args, result
    code = sdk.ZKFPM_Init()
    if code != 0:
        if code == 1:
            raise CaptureError("SDK 已被初始化，请关闭其他采集程序后重试。")
        raise CaptureError(f"设备初始化失败（{code}），请检查 USB 连接和驱动。")
    device = database = None
    try:
        if sdk.ZKFPM_GetDeviceCount() < 1:
            raise CaptureError("未发现指纹采集器，请接入 USB。")
        device = sdk.ZKFPM_OpenDevice(0)
        if not device:
            raise CaptureError("无法打开设备，请关闭其他采集软件。")
        # Follow the supplied C demo: initialise the algorithm and enable the
        # sensor's anti-fake acquisition, rather than assuming image-only mode.
        database = sdk.ZKFPM_DBInit()
        if not database:
            raise CaptureError("厂商采集算法初始化失败。")
        enabled = (ct.c_ubyte * 4)(1, 0, 0, 0)
        code = sdk.ZKFPM_SetParameters(device, 2002, enabled, 4)
        if code != 0:
            raise CaptureError(f"设备防伪采集初始化失败（{code}）。")
        dimensions = []
        for param in (1, 2):
            value, size = (ct.c_ubyte * 4)(), ct.c_uint(4)
            code = sdk.ZKFPM_GetParameters(device, param, value, ct.byref(size))
            if code != 0 or size.value != 4:
                raise CaptureError(f"读取图像尺寸失败（{code}）。")
            dimensions.append(int.from_bytes(bytes(value), "little"))
        width, height = dimensions
        if not (32 <= width <= 4096 and 32 <= height <= 4096):
            raise CaptureError(f"设备返回异常图像尺寸：{width}×{height}。")
        buffer = (ct.c_ubyte * (width * height))()
        template = (ct.c_ubyte * 2048)()
        deadline = time.monotonic() + timeout
        while not cancel.is_set() and time.monotonic() < deadline:
            template_size = ct.c_uint(len(template))
            code = sdk.ZKFPM_AcquireFingerprint(device, buffer, len(buffer), template, ct.byref(template_size))
            if code == 0:
                value, size = (ct.c_ubyte * 4)(), ct.c_uint(4)
                status = sdk.ZKFPM_GetParameters(device, 2004, value, ct.byref(size))
                if status != 0 or size.value != 4:
                    raise CaptureError(f"读取设备防伪状态失败（{status}）。")
                if int.from_bytes(bytes(value), "little") & 31 != 31:
                    raise CaptureError("设备防伪检查未通过，请抬起并重新放置手指。")
                return np.ctypeslib.as_array(buffer).reshape(height, width).copy()
            if code == -9:
                raise CaptureError("已取图但厂商特征提取失败，请清洁采集面并重新放置手指。")
            if code != -8:  # SDK: ZKFP_ERR_CAPTURE (no usable frame yet).
                raise CaptureError(f"指纹取图失败（{code}），请检查设备。")
            cancel.wait(0.15)
        raise CaptureError("采集已取消。" if cancel.is_set() else "采集超时，请抬起手指后重新采集。")
    finally:
        if database:
            sdk.ZKFPM_DBFree(database)
        if device:
            sdk.ZKFPM_CloseDevice(device)
        sdk.ZKFPM_Terminate()


FINGER_CODES = {
    "右手食指": "right_index", "左手食指": "left_index",
    "右手拇指": "right_thumb", "左手拇指": "left_thumb",
    "右手中指": "right_middle", "左手中指": "left_middle",
    "右手无名指": "right_ring", "左手无名指": "left_ring",
    "右手小指": "right_little", "左手小指": "left_little",
    "其他（见样本记录）": "other",
}


def capture_directory(member_id: str, purpose: str, batch_id: str | None = None,
                      finger: str | None = None) -> Path:
    if member_id not in {"001", "002", "003", "004", "005", "outside"}:
        raise ValueError("请选择 001～005 或 outside。")
    if purpose not in POSE_PLAN:
        raise ValueError("采集用途无效。")
    if batch_id is not None and not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", batch_id):
        raise ValueError("批次编号仅允许字母、数字、下划线和短横线。")
    root = config.DATA_DIR / "captures"
    member_root = (root / batch_id if batch_id else root) / member_id
    if finger is None:
        return member_root / purpose  # Legacy layout, read for safe organisation.
    if finger not in FINGER_CODES:
        raise ValueError("请选择明确的手指名称。")
    return member_root / FINGER_CODES[finger] / purpose


POSE_PLAN = {
    "enrollment": ("正放", "抬起后正放", "平面轻微左转约 5°", "平面轻微右转约 5°", "抬起后正放"),
    "development": ("正放", "平面左转约 10°", "平面右转约 10°"),
    "evaluation": ("重新独立正放", "重新独立正放", "平面左转约 5～10°", "平面右转约 5～10°", "抬起后重新居中正放，不要求平移"),
    "rotation_evaluation": ("平贴转约 45°", "平贴转约 90°", "反向平贴转约 90°", "平贴转约 180°"),
}


def organize_legacy_batch(batch_id: str) -> int:
    """Copy labelled old images into finger folders, retaining every original.

    Read only direct legacy-purpose folders. Already separated files cannot be
    copied recursively or counted twice, and existing destinations are checked.
    """
    copied = 0
    for member_id in ("001", "002", "003", "004", "005", "outside"):
        for purpose in POSE_PLAN:
            legacy = capture_directory(member_id, purpose, batch_id)
            for sidecar in legacy.glob("*.json"):
                try:
                    metadata = json.loads(sidecar.read_text(encoding="utf-8"))
                    if metadata.get("member_id") != member_id or metadata.get("purpose") != purpose:
                        raise ValueError("原目录与记录中的成员或用途不一致")
                    destination = capture_directory(member_id, purpose, batch_id, metadata["finger"])
                    source = sidecar.with_suffix(".png")
                    raw = source.read_bytes()
                    destination.mkdir(parents=True, exist_ok=True)
                    image_path = destination / source.name
                    if image_path.exists():
                        if image_path.read_bytes() != raw:
                            raise ValueError("目标图片与原图存在同名冲突")
                    else:
                        with image_path.open("xb") as stream:
                            stream.write(raw)
                        copied += 1
                    metadata["copied_from"] = source.relative_to(config.PROJECT_ROOT).as_posix()
                    metadata["image_path"] = image_path.relative_to(config.PROJECT_ROOT).as_posix()
                    new_sidecar = image_path.with_suffix(".json")
                    if not new_sidecar.exists():
                        with new_sidecar.open("x", encoding="utf-8") as stream:
                            json.dump(metadata, stream, ensure_ascii=False, indent=2)
                except (OSError, ValueError, KeyError) as error:
                    raise CaptureError(f"旧样本归类未完成，原文件保留：{sidecar}；{error}") from error
    return copied


def save_capture(image: np.ndarray, member_id: str, purpose: str, finger: str,
                 batch_id: str | None = None, planned_pose: str = "") -> Path:
    """Append a lossless raw image and its sample metadata under ignored data/."""
    if member_id not in {"001", "002", "003", "004", "005", "outside"}:
        raise ValueError("请选择 001～005 或 outside。")
    if purpose not in POSE_PLAN:
        raise ValueError("采集用途无效。")
    if not isinstance(image, np.ndarray) or image.dtype != np.uint8 or image.ndim != 2:
        raise ValueError("设备图像必须是 uint8 灰度图。")
    now = datetime.now(timezone.utc)
    sample_id = now.strftime("%Y%m%dT%H%M%S%fZ_") + uuid4().hex[:8]
    directory = capture_directory(member_id, purpose, batch_id, finger)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{sample_id}.png"
    success, encoded = cv2.imencode(".png", image)
    if not success:
        raise CaptureError("指纹图片编码失败，未保存。")
    # Exclusive writes prevent overwriting any existing sample.
    with path.open("xb") as stream:
        stream.write(encoded.tobytes())
    metadata = {
        "sample_id": sample_id, "member_id": member_id, "purpose": purpose,
        "finger": finger, "captured_at_utc": now.isoformat(),
        "image_path": path.relative_to(config.PROJECT_ROOT).as_posix(),
        "width": int(image.shape[1]), "height": int(image.shape[0]),
        "source": "ZKFinger SDK 5 / raw grayscale", "preprocessed": False,
        "batch_id": batch_id, "planned_pose": planned_pose,
    }
    with path.with_suffix(".json").open("x", encoding="utf-8") as stream:
        json.dump(metadata, stream, ensure_ascii=False, indent=2)
    return path.resolve()


def main(batch_id: str | None = None, initial_finger: str = "右手食指") -> None:
    import tkinter as tk
    from tkinter import ttk, messagebox

    batch_id = batch_id or datetime.now(timezone.utc).strftime("batch_%Y%m%dT%H%M%SZ_") + uuid4().hex[:6]
    batch_root = capture_directory("001", "enrollment", batch_id).parents[1]
    organized = organize_legacy_batch(batch_id)
    root = tk.Tk()
    root.title("Live20R 指纹图片采集（本地）")
    height = min(780, root.winfo_screenheight() - 90)
    root.geometry(f"800x{height}")
    root.minsize(760, min(690, height))
    frame = ttk.Frame(root, padding=18)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text="Live20R 指纹图片采集", font=("Microsoft YaHei", 17)).pack(anchor="w")
    ttk.Label(frame, text="每次按下“采集一张”后放好手指；保存后先抬起，再进行下一次独立采集。").pack(anchor="w", pady=8)
    ttk.Label(frame, text="采集工具 v3 · 按手指分目录计数；请先断开厂商 Demo。").pack(anchor="w")
    ttk.Label(frame, text=f"本轮批次：{batch_id}（旧图片保留，不计入本轮）").pack(anchor="w", pady=4)
    row = ttk.Frame(frame)
    row.pack(fill="x", pady=8)
    member, purpose, finger = tk.StringVar(value="001"), tk.StringVar(value="登记"), tk.StringVar(value=initial_finger)
    selectors = []
    ttk.Label(row, text="成员编号").pack(side="left")
    selectors.append(ttk.Combobox(row, textvariable=member, values=("001", "002", "003", "004", "005", "outside"), state="readonly", width=9))
    selectors[-1].pack(side="left", padx=8)
    ttk.Label(row, text="用途").pack(side="left")
    selectors.append(ttk.Combobox(row, textvariable=purpose, values=("登记", "调参", "最终测试", "旋转验证"), state="readonly", width=10))
    selectors[-1].pack(side="left", padx=8)
    ttk.Label(row, text="手指").pack(side="left")
    selectors.append(ttk.Combobox(row, textvariable=finger, values=tuple(FINGER_CODES), state="readonly", width=18))
    selectors[-1].pack(side="left", padx=8)
    guide = tk.StringVar()
    ttk.Label(frame, textvariable=guide, font=("Microsoft YaHei", 11), wraplength=740).pack(fill="x", pady=6)
    preview = tk.Label(frame, text="等待采集\n指纹预览（保存原始尺寸）", bg="#eeeeee", width=36, height=18)
    preview.pack(pady=6, expand=True)
    status = tk.StringVar(value=f"已从旧目录按记录复制归类 {organized} 张，原图保留。常规 5+3+5 张；另选“旋转验证”补 4 张。")
    ttk.Label(frame, textvariable=status, wraplength=700).pack(fill="x", pady=8)
    last_path = tk.StringVar(value=str(batch_root.resolve()))
    ttk.Entry(frame, textvariable=last_path, state="readonly").pack(fill="x")
    events, cancel = queue.Queue(), threading.Event()
    running = False
    closing = False
    purpose_codes = {"登记": "enrollment", "调参": "development", "最终测试": "evaluation", "旋转验证": "rotation_evaluation"}

    def update_guide(*unused):
        code = purpose_codes[purpose.get()]
        count = len(list(capture_directory(member.get(), code, batch_id, finger.get()).glob("*.png")))
        plan = POSE_PLAN[code]
        hint = plan[count] if count < len(plan) else "本组建议数量已完成，可切换用途或成员"
        guide.set(f"{member.get()} · {finger.get()} · {purpose.get()}：{count}/{len(plan)} 张；下一张：{hint}。指腹始终平贴。")

    member.trace_add("write", update_guide)
    purpose.trace_add("write", update_guide)
    finger.trace_add("write", update_guide)
    update_guide()

    def start():
        nonlocal running
        if running:
            return
        selected = (member.get(), purpose_codes[purpose.get()], finger.get())
        count = len(list(capture_directory(selected[0], selected[1], batch_id, selected[2]).glob("*.png")))
        plan = POSE_PLAN[selected[1]]
        planned_pose = plan[count] if count < len(plan) else "额外样本"
        running = True
        cancel.clear()
        button.config(state="disabled")
        for selector in selectors:
            selector.config(state="disabled")
        status.set(f"正在采集 {selected[0]} / {selected[2]} / {purpose.get()}，请放好手指，最多等待 20 秒……")

        def worker():
            try:
                image = capture_image(cancel)
                if cancel.is_set():
                    raise CaptureError("采集已取消。")
                path = save_capture(image, *selected, batch_id=batch_id, planned_pose=planned_pose)
                events.put(("saved", (image, path, selected)))
            except Exception as error:
                events.put(("error", str(error)))
        threading.Thread(target=worker, daemon=True).start()

    def poll():
        nonlocal running
        try:
            kind, result = events.get_nowait()
        except queue.Empty:
            pass
        else:
            running = False
            button.config(state="normal")
            for selector in selectors:
                selector.config(state="readonly")
            if kind == "saved":
                image, path, selected = result
                scale = min(1.0, 300 / image.shape[0])
                display = cv2.resize(image, (round(image.shape[1] * scale), round(image.shape[0] * scale)), interpolation=cv2.INTER_AREA)
                ok, png = cv2.imencode(".png", display)
                if ok:
                    photo = tk.PhotoImage(data=base64.b64encode(png.tobytes()).decode("ascii"))
                    preview.configure(image=photo, text="", width=display.shape[1], height=display.shape[0])
                    preview.image = photo
                count = len(list(capture_directory(selected[0], selected[1], batch_id, selected[2]).glob("*.png")))
                status.set(f"已保存！{selected[0]} / {selected[2]} / {selected[1]} 已采 {count} 张。请完全抬起手指，再采下一张，并检查纹路是否清晰。")
                last_path.set(str(path))
                update_guide()
            else:
                status.set(result)
                if not closing:
                    messagebox.showerror("采集未完成", result, parent=root)
        if closing and not running:
            root.destroy()
        else:
            root.after(100, poll)

    def close():
        nonlocal closing
        closing = True
        cancel.set()
        status.set("正在关闭设备，请稍候……")

    buttons = ttk.Frame(frame)
    buttons.pack(fill="x", pady=10)
    button = ttk.Button(buttons, text="采集一张并保存", command=start)
    button.pack(side="left")
    ttk.Button(buttons, text="取消当前采集", command=cancel.set).pack(side="left", padx=10)
    ttk.Button(buttons, text="打开本轮目录", command=lambda: os.startfile(str(batch_root))).pack(side="left")
    batch_root.mkdir(parents=True, exist_ok=True)
    root.protocol("WM_DELETE_WINDOW", close)
    root.after(100, poll)
    root.mainloop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", help="继续一个已有批次；省略则每次启动创建新批次")
    parser.add_argument("--finger", choices=tuple(FINGER_CODES), default="右手食指", help="窗口启动时选中的手指")
    arguments = parser.parse_args()
    main(arguments.batch, arguments.finger)
