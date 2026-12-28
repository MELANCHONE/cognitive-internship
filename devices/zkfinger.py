"""ctypes binding to the supplied ZKFinger C SDK (stdcall, native DLL)."""

import ctypes
import math
import os
from pathlib import Path
import struct
import threading
import time

import numpy as np

import config
from contracts import (DeviceBusyError, DeviceError, DeviceNotFoundError,
                       DeviceTimeoutError)

_SDK_LOCK = threading.Lock()  # SDK init/terminate is global within this process.
_BYTE_POINTER = ctypes.POINTER(ctypes.c_ubyte)
_ERRORS = {
    -1: "算法库初始化失败，请检查完整运行库及其依赖",
    -2: "采集器初始化失败，请检查驱动和设备连接",
    -3: "没有检测到指纹仪，请连接设备并安装对应驱动",
    -4: "当前 SDK 或设备不支持此接口",
    -5: "SDK 参数无效", -6: "设备打开失败，可能被其他程序占用",
    -7: "设备句柄无效", -8: "尚未取得指纹图像",
    -9: "指纹特征提取失败", -12: "设备正在忙",
    -18: "采集已取消", -23: "设备未打开",
    -24: "SDK 未初始化", -28: "SDK 采集超时",
}


def resolve_dll_path(dll_path: str | Path | None = None) -> Path:
    configured = dll_path or config.ZKFP_DLL_PATH
    if configured:
        return Path(configured).expanduser().resolve()
    bits = struct.calcsize("P") * 8
    architecture = "x64" if bits == 64 else "x86"
    local = config.PROJECT_ROOT / "SDK" / "runtime" / architecture / "libzkfp.dll"
    if local.is_file():
        return local
    system = Path(os.environ.get("WINDIR", "C:/Windows"))
    directory = "System32" if bits == 64 else "SysWOW64"
    return (system / directory / "libzkfp.dll").resolve()


def _load_library(path: Path):
    if os.name != "nt":
        raise DeviceError("当前 ZKFinger 接入使用 Windows 原生 SDK。")
    if not path.is_file():
        raise DeviceError(
            f"未找到原生运行库：{path}。请安装厂商运行库/驱动，或设置 ZKFP_DLL_PATH。"
        )
    directory_cookie = os.add_dll_directory(str(path.parent))
    try:
        return ctypes.WinDLL(str(path)), directory_cookie
    except OSError as error:
        directory_cookie.close()
        raise DeviceError(
            f"无法加载 {path}。DLL 位数必须与 Python 一致（当前 {struct.calcsize('P') * 8} 位），"
            "并需要完整的厂商依赖；C# 的 libzkfpcsharp.dll 不能替代 C 原生库。"
        ) from error


def _bind_api(library) -> None:
    signatures = {
        "ZKFPM_Init": ([], ctypes.c_int),
        "ZKFPM_Terminate": ([], ctypes.c_int),
        "ZKFPM_GetDeviceCount": ([], ctypes.c_int),
        "ZKFPM_OpenDevice": ([ctypes.c_int], ctypes.c_void_p),
        "ZKFPM_CloseDevice": ([ctypes.c_void_p], ctypes.c_int),
        "ZKFPM_GetParameters": ([ctypes.c_void_p, ctypes.c_int, _BYTE_POINTER,
                                   ctypes.POINTER(ctypes.c_uint)], ctypes.c_int),
        "ZKFPM_AcquireFingerprintImage": ([ctypes.c_void_p, _BYTE_POINTER, ctypes.c_uint], ctypes.c_int),
    }
    try:
        for name, (arguments, result) in signatures.items():
            function = getattr(library, name)
            function.argtypes, function.restype = arguments, result
    except AttributeError as error:
        raise DeviceError("原生 DLL 缺少所需的 ZKFPM_* 导出，请检查是否匹配本项目的 C SDK。") from error


def _check(result: int, operation: str) -> None:
    if result != 0:
        error_type = DeviceNotFoundError if result == -3 else DeviceError
        raise error_type(f"{operation}失败（SDK {result}）：{_ERRORS.get(result, '请查阅厂商错误码说明')}。")


class FingerprintReader:
    def __init__(self, index: int = config.FINGERPRINT_INDEX, dll_path: str | Path | None = None):
        if index < 0:
            raise ValueError("指纹仪索引不能为负数。")
        self.index = index
        self.dll_path = resolve_dll_path(dll_path)
        self.width = self.height = self.device_count = 0
        self._library = self._directory_cookie = self._handle = None
        self._initialized = self._locked = False

    def open(self):
        if self._handle is not None:
            return self
        if not _SDK_LOCK.acquire(blocking=False):
            raise DeviceBusyError("当前程序已有指纹仪操作，请等待该操作完成。")
        self._locked = True
        try:
            self._library, self._directory_cookie = _load_library(self.dll_path)
            _bind_api(self._library)
            result = self._library.ZKFPM_Init()
            if result == 1:
                raise DeviceBusyError("SDK 已被当前进程的其他调用初始化，请先关闭其他指纹会话。")
            _check(result, "初始化指纹仪")
            self._initialized = True
            self.device_count = self._library.ZKFPM_GetDeviceCount()
            if self.device_count < 0:
                _check(self.device_count, "枚举指纹仪")
            if self.index >= self.device_count:
                raise DeviceNotFoundError(
                    f"检测到 {self.device_count} 台指纹仪，无法打开索引 {self.index}。请连接设备并检查驱动。"
                )
            self._handle = self._library.ZKFPM_OpenDevice(self.index)
            if not self._handle:
                self._handle = None
                raise DeviceError("指纹仪打开失败，请关闭厂商 Demo 或其他占用设备的软件。")
            self.width, self.height = self._get_int_parameter(1), self._get_int_parameter(2)
            if not (1 <= self.width <= 4096 and 1 <= self.height <= 4096):
                raise DeviceError("SDK 返回了无效的图像尺寸。")
            return self
        except BaseException:
            try:
                self.close()
            except DeviceError:
                pass
            raise

    def _get_int_parameter(self, code: int) -> int:
        buffer = (ctypes.c_ubyte * 4)()
        size = ctypes.c_uint(4)
        _check(self._library.ZKFPM_GetParameters(self._handle, code, buffer, ctypes.byref(size)),
               f"读取参数 {code}")
        if size.value != 4:
            raise DeviceError("SDK 返回的图像参数长度不是 4 字节。")
        return int.from_bytes(bytes(buffer), byteorder="little", signed=True)

    def capture(self, timeout_seconds: float = config.FINGERPRINT_TIMEOUT_SECONDS) -> np.ndarray:
        if self._handle is None:
            raise DeviceError("请先打开指纹仪。")
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("采集超时必须是正数。")
        buffer = (ctypes.c_ubyte * (self.width * self.height))()
        deadline = time.monotonic() + timeout_seconds
        while time.monotonic() < deadline:
            result = self._library.ZKFPM_AcquireFingerprintImage(self._handle, buffer, len(buffer))
            if result == 0:
                return np.ctypeslib.as_array(buffer).reshape(self.height, self.width).copy()
            if result not in {-8, -12, -28}:
                _check(result, "采集指纹图片")
            time.sleep(0.05)
        raise DeviceTimeoutError("指纹采集超时，请重新按下手指并检查采集区域。")

    def close(self) -> None:
        errors = []
        try:
            if self._handle is not None:
                result = self._library.ZKFPM_CloseDevice(self._handle)
                if result != 0:
                    errors.append(f"关闭设备返回 {result}")
            if self._initialized:
                result = self._library.ZKFPM_Terminate()
                if result != 0:
                    errors.append(f"释放 SDK 返回 {result}")
        finally:
            self._handle = None
            self._initialized = False
            self._library = None
            if self._directory_cookie is not None:
                self._directory_cookie.close()
                self._directory_cookie = None
            if self._locked:
                self._locked = False
                _SDK_LOCK.release()
        if errors:
            raise DeviceError("；".join(errors))

    def __enter__(self):
        return self.open()

    def __exit__(self, exc_type, exc_value, traceback):
        try:
            self.close()
        except DeviceError:
            if exc_type is None:
                raise
        return False
