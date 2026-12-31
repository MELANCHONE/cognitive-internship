# 小组成员人脸与指纹识别

本联调版本已合并成员管理、人脸算法、指纹算法和最终 GUI，并接通统一单/双输入调度。可通过图片登记及识别人脸或指纹，无需连接采集硬件。

GUI 支持人脸图片与指纹图片分别上传、预览：输入一种时独立调度，输入两种时展示单项结果并综合判断。首个正式版已按用户确认关系统一五人成员编号与姓名，配套 27 个人脸模板和 50 个指纹模板，真实同人及错配测试见[正式版测试报告](docs/首个正式版测试报告.md)。规则见分工文档第 7 节。

后续联调固定使用 `integration`，不再创建每轮测试分支。当前人脸原图、指纹原图、归档、模板及成员库已统一使用指纹编号：**001 雷铠荣、002 杨星晨、003 赵亿、004 李天硕、005 王艺琳**。`face_experiment.py` 直接使用目录编号，已移除旧映射文件和运行时编号转换。数据目录要求见[统一编号要求](docs/接口设计与五人分工.md#11-统一成员编号要求)。历史报告中的旧人脸编号仅供追溯，不能用于当前数据配对。

2026-12-29 功能验收时，90 项回归、五人姓名头像展示及 50 张留出未登记指纹拒识检查通过。当时的正式库包含 27 个人脸模板和 50 个指纹模板。完整结果、拒识样本和复测命令见[项目目标验收与 main 发布说明](docs/项目目标验收与main发布_20261229.md)。

2026-12-31，`feature/face` 按统一编号整合了 121 个人脸模板和 50 个指纹模板。人脸验证集 35 张、测试集 31 张的结果均符合预期，详见[人脸复测报告](data/outputs/face/report.html)。

## 跨分支联调

首个正式版 82 项回归全部通过，0 失败、0 错误、0 跳过。完整真实数据及正式 GUI 验收命令：

```powershell
.\.venv\Scripts\python.exe -X utf8 scripts/verify_release_v1.py
```

默认只操作隔离副本，不改变正式成员库。`--apply` 会在验证通过后更新统一成员库，并在被忽略的本机备份目录保存旧库；正常复测不需要该参数。人脸组外最终测试仅 3 张，指纹尚无组外样本，报告中的观测结果不能代表总体误接受率。首次补齐官方模型及公开测试图片并执行回归：

```powershell
.\.venv\Scripts\python.exe -X utf8 scripts/run_integration_tests.py --prepare-assets
```

资源准备后可省略 `--prepare-assets`。JSON 报告输出到 `data/outputs/integration/test_results.json`。用户已允许共享 `data/` 中的图片、模板、数据库快照和报告；模型权重仍在本机准备。测试使用临时成员库，公开图片仅验证功能流程，不代表组员识别准确率。

完整真实指纹批次测试另行运行，结果保存到 `data/outputs/fingerprint_integration/批次编号/`，不修改正式成员库：

```powershell
.\.venv\Scripts\python.exe -X utf8 scripts/verify_fingerprint_api.py --batch batch_20261228_152734_restart
```

启动合并后的正式界面：

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

开发前请先阅读：[接口设计与五人分工](docs/接口设计与五人分工.md)。其中统一了登记与识别接口、返回格式、成员库、模板保存格式、分工和验收要求。

AI 开发任务会在修改前同步当前分支，完成验证后自动提交和推送，执行约定见 [AGENTS.md](AGENTS.md)。

你负责的成员管理与系统集成，请阅读：[成员管理与集成](docs/成员管理与集成.md)。

Python 入门与源码学习：[用 C++ 基础读懂成员管理与集成代码](docs/成员管理与集成Python代码讲解_Cpp对照.md)，包含功能、语法、关键字、类／多态／lambda 对照和临时数据库练习。

## 启动成员管理调试页面

```powershell
.\.venv\Scripts\python.exe -m streamlit run member_debug.py
```

页面支持成员增删改查、筛选和移除模板索引、查看算法文件接入状态及执行数据完整性检查。你的工作范围为公共接口、成员库、模板索引和模块集成；摄像头及指纹仪采集功能已移除。

## Debug 测试脚本

默认在临时目录验证完整流程，不修改真实成员库：

```powershell
.\.venv\Scripts\python.exe scripts/debug_members.py
```

只读检查实际数据，或执行自动回归测试：

```powershell
.\.venv\Scripts\python.exe scripts/debug_members.py --inspect
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

JSON 报告导出与对接示例见[成员管理与集成](docs/成员管理与集成.md)。

## 人脸识别

首次运行请参考[模型目录、接口约定与测试说明](docs/face_api.md)。模型准备好后，在 Windows 下双击 `scripts\start_face_demo.cmd` 或从仓库根目录执行：

```powershell
.\scripts\start_face_demo.cmd
```

「正式库识别」通过 `integration.identify("face", image_path)` 查询持久化人脸库。另有独立的「个人测试」临时库和样例演示。按说明准备照片后，在项目根目录按顺序执行以下命令。

```powershell
.\.venv\Scripts\python.exe scripts/face_experiment.py enroll
.\.venv\Scripts\python.exe scripts/face_experiment.py validate
.\.venv\Scripts\python.exe scripts/face_experiment.py test
.\.venv\Scripts\python.exe scripts/face_report.py
```

入库前请确认编号与姓名对应。验证与测试明细保存在 `data/outputs/face/`，需要协同时可与对应数据和版本一同提交。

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

成员图片、指纹、特征模板及数据库统一放在 `data/` 中，已允许通过 GitHub 共享。临时上传目录、SQLite 日志和本地补丁备份仍被忽略，具体清单见 [data/README.md](data/README.md)。
