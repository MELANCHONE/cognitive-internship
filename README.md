# 小组成员人脸与指纹识别

本目录已完成 Python 环境准备、成员资料与模板索引管理，以及摄像头、ZKFinger 指纹仪的采集封装和独立调试页面。人脸/指纹身份识别算法和最终业务界面仍待小组成员实现。

开发前请先阅读：[接口设计与五人分工](docs/接口设计与五人分工.md)。其中统一了登记与识别接口、返回格式、成员库、模板保存格式、分工和验收要求。

你负责的成员管理、摄像头和指纹仪接入，请阅读：[成员管理与设备调试](docs/成员管理与设备调试.md)。

## 启动成员管理与设备调试

```powershell
.\.venv\Scripts\python.exe -m streamlit run device_debug.py
```

未连接硬件时可以先创建成员和验证数据持久化。指纹仪需要厂商的原生运行库与驱动；当前系统 DLL 可加载，但 SDK 初始化返回 `-1`，需要在设备连接后继续排查并验收。保存源图片后，还需要算法模块登记特征模板。

## 环境

- Python 3.11（64 位）
- OpenCV：图片读取、解码、缩放、颜色转换、人脸识别及指纹图像处理
- NumPy：图片数组和特征计算
- Streamlit：操作界面
- SQLite：使用 Python 自带的 `sqlite3`，无需额外安装

项目代码统一使用 OpenCV 和 NumPy 处理图片，不直接使用 Pillow。当前 Streamlit 1.69.0 必须依赖 `pillow>=9.2.0,<14`，因此环境中保留 Pillow 供 Streamlit 使用，不能在保留 Streamlit 的同时直接卸载它。

`requirements.in` 只列出项目主动使用的三个第三方库；`requirements.txt` 固定本次安装的直接依赖及间接依赖版本，供全组统一安装，因此仍包含 Pillow。

## 其他成员首次安装（Windows PowerShell）

先安装 Python 3.11，再进入项目目录执行：

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

无需激活虚拟环境，直接使用 `.venv` 内的 Python 即可。VS Code 中将解释器选择为 `.venv\Scripts\python.exe`。

## 检查环境

```powershell
.\.venv\Scripts\python.exe -c "import cv2, numpy, streamlit, sqlite3; print('Environment OK')"
.\.venv\Scripts\python.exe -m pip check
```

## 后续开发

人脸模块需要另外下载 YuNet 和 SFace 的 ONNX 模型。当前安装不包含模型文件，也不包含成员的人脸、指纹数据。

界面代码 `app.py` 完成后，可通过以下命令启动：

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

成员共享代码和 `requirements.txt`，各自在本机创建 `.venv`，不要复制或提交虚拟环境。

本地成员图片、指纹和生成的成员文件统一放在 `data/` 中，该目录已加入 `.gitignore`。
