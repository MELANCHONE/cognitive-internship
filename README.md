# 部署与启动：人脸和指纹识别系统

本项目使用 Python、Streamlit、OpenCV、NumPy 和 SQLite，在本机通过上传图片完成人脸、指纹及双输入识别。成员编号、接口和分工要求见[接口设计与五人分工](docs/接口设计与五人分工.md)。

## 1. 环境与首次安装

使用 Windows 64 位和 Python 3.11。首次下载：

```powershell
git clone -b integration https://github.com/MELANCHONE/cognitive-internship.git cognitive_internship
cd cognitive_internship
```

已有项目直接进入自己的项目目录，然后创建环境并安装固定版本依赖：

```powershell
py -3.11 -m venv .venv
./.venv/Scripts/python.exe -m pip install -r requirements.txt
```

无需激活虚拟环境。编辑器选择 `.venv/Scripts/python.exe` 作为解释器。SQLite 随 Python 自带；Pillow 是 Streamlit 的间接依赖，项目图片处理使用 OpenCV 和 NumPy。

## 2. 模型和成员数据

从 OpenCV Zoo 下载 [YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) 和 [SFace](https://github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface) 的实际 ONNX 权重，不能使用 Git LFS 文本指针。放在项目根目录：

```text
models/
├── face_detection_yunet_2026may.onnx
└── face_recognition_sface_2021dec.onnx
```

也可通过 `FACE_MODEL_DIR` 指定两个权重所在目录。模型不随 Git 或 pip 安装，每台电脑需单独准备。

随仓库同步完整 `data/`，至少保证 `members.db`、`member_names.json`、`face_parameters.json`、`enrollment/` 和 `templates/` 相互配套。正式库为五人、27 个人脸模板、50 个指纹模板。人脸、指纹和成员库统一采用指纹编号，不再使用编号映射；其他归档图片不自动进入特征库。

## 3. 检查并启动

在项目根目录执行：

```powershell
./.venv/Scripts/python.exe -m pip check
./.venv/Scripts/python.exe -c "import cv2, numpy, streamlit, sqlite3; print('Environment OK')"
./.venv/Scripts/python.exe -X utf8 scripts/debug_members.py --inspect
./.venv/Scripts/python.exe -m streamlit run app.py
```

浏览器打开 `http://localhost:8501`。人脸或指纹可单独上传，两种图片同时上传时综合判断；共用一个“开始识别”按钮。识别通过显示姓名、学号、专业班级和登记头像。

成员管理页可编辑学号和专业，学号按字符串保留前导零。修改保存在本机根目录 `student_profiles.sqlite3`，不随 Git 同步；内置五人成员的默认学籍信息由界面提供。

独立启动成员管理调试页：

```powershell
./.venv/Scripts/python.exe -m streamlit run member_debug.py
```

停止服务时在终端按 Ctrl+C。

## 4. 离线安装

联网电脑使用与目标电脑相同的 Windows 64 位、Python 3.11 环境下载全部依赖：

```powershell
py -3.11 -m pip download --only-binary=:all: -r requirements.txt -d offline_packages
```

将项目、`offline_packages/`、`data/` 和 `models/` 复制到离线电脑。未安装 Python 时，另外准备 Python 3.11 64 位完整安装程序。目标电脑重新创建环境：

```powershell
py -3.11 -m venv .venv
./.venv/Scripts/python.exe -m pip install --no-index --find-links=./offline_packages -r requirements.txt
./.venv/Scripts/python.exe -m streamlit run app.py
```

不要复制其他电脑的 `.venv/`。

## 5. 更新与调试

开发前检查本地修改，再同步当前分支：

```powershell
git status
git pull --ff-only
```

保留唯一联调分支 `integration`。代码与数据更新后可运行隔离回归：

```powershell
./.venv/Scripts/python.exe -X utf8 scripts/run_integration_tests.py --report data/outputs/integration/test_results.json
```

首次缺少公开测试资源时，可加 `--prepare-assets` 联网准备；正常运行和后续复测可离线进行。测试通过表示功能与调度符合约定，不代表每张困难图片都能识别成功。

## 6. 仓库文档范围

Markdown 仅跟踪本文件和分工文档。PPT、Word、PDF、Visio 等文档及其他说明材料仅在本机保留，不再提交。`requirements.txt` 继续跟踪；成员数据和 JSON、CSV 测试结果按项目约定共享，临时上传、虚拟环境、模型、SDK、离线安装包和本机备份继续忽略。
