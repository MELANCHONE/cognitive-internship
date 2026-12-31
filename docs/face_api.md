# 人脸识别模块与实验操作

## 打开已登记的成员库

双击 `scripts\start_face_demo.cmd`，保持终端打开。浏览器默认进入「正式库识别」，核对成员数和模板数，选择「本地上传」或「摄像头拍照」，提供一张单人照后点击「开始识别」。展开「查看检测框和对齐图」可检查人脸框、关键点和检测分数。切换输入会清空旧结果。查询结束后自动清理临时文件，查询照片不会加入成员库。更新代码后，用 Ctrl+C 停止旧服务，再双击脚本启动。

### 选择摄像头

1. 在「正式库识别」或「个人测试」中选择「摄像头拍照」。首次使用时，允许浏览器访问摄像头。
2. 从「选择摄像头」下拉框选中内置或外接设备，确认预览画面后点「拍照」。如果刚插入的设备没出现，点「刷新设备」。
3. 正式库需要再点「开始识别」，个人测试会自动比对。点「重拍」可继续用同一台摄像头拍摄，直接切换设备则会清空旧照片和结果。

预览视频仅在浏览器中显示，点击「拍照」才会将一张照片发送到识别程序。拍照、切换设备或离开拍照页面时会释放原摄像头。若权限被拒绝，在浏览器的站点权限中允许摄像头，再点「打开摄像头」。请使用启动脚本打开的本机地址，远程访问需要 HTTPS。

### 近距离拍摄时的漏检

有些摄像头拍出的脸占画面比例较大。YuNet 首次检测时将长边限制在 1280 像素。如果没有检测到人脸，会依次尝试长边 640 和 320 像素，跳过需要放大或重复的尺寸。每次检测的分数门限都是 0.85。任一尺寸检测到多人就会提示重拍，避免只选取其中一张脸。

2026 年 12 月 30 日复测的 3 张近照在原尺寸策略下全部漏检，缩小重试后检测分数分别为 0.942、0.919 和 0.948。三张均通过正式库匹配，仅用于本地复测。训练目录新增的 94 张照片中有 92 张登记成功，另 2 张检测到多人。旧库保留了 27 个模板，补录了先前漏检的 2 张单人照，合计 121 个模板。

如需维护成员，在仓库根目录运行 `.\.venv\Scripts\python.exe -m streamlit run member_debug.py`。编号与指纹共用，改名后下一次识别会显示最新姓名。移除索引后不再使用对应模板。仅使用已获授权的照片和成员资料。

## 核对识别阈值

当前五人库的识别阈值是 **0.50**，最小分差是 **0.03**。原验证集上，组外最高分约为 0.3472，组内正确匹配的最低分约为 0.6345。两者中点约为 0.4908，最近的候选阈值为 0.50。阈值提高会减少低分误认，也可能拒绝更多拍摄条件较差的组员照片。换库后应使用当地采集的组内和组外验证照片重新评估。

正式界面每次查询时优先读取 `data/face_parameters.json`，没有该文件时才用代码默认值。可在项目根目录执行 `.\.venv\Scripts\python.exe -c "import face; print(face.parameters())"` 核对实际参数。仅调整身份阈值无需重新登记。不同电脑若使用不同的成员编号或数据库，先核对编号、登记照和模板关联，避免直接覆盖另一台电脑的成员库。

本次现场复测与原有 31 张测试集分开统计。原先误认的 1 张组外照片在阈值提高后被正确拒绝。随后固定阈值，另测 4 张组外照片，旧版和新版均拒绝了这 4 张。新版通过正式界面逐张复测，均未返回成员姓名或编号。上述数量按照片计，未将现场照片或其特征纳入仓库。

## 首次部署

先按 README 安装 Python 3.11 及项目依赖。从 OpenCV Zoo 下载 [YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) 和 [SFace](https://github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface) 的原始 ONNX 文件，避免 Git LFS 文本指针。默认按 `config.py` 放置在仓库根目录的 `models/` 中。

```text
models/
├── face_detection_yunet_2026may.onnx
└── face_recognition_sface_2021dec.onnx
```

也可设置环境变量 `FACE_MODEL_DIR` 指定模型根目录。显式设置优先，其次使用项目模型目录。如两个项目模型都不存在，兼容原工作区的 `work/models/cognitive-internship/`，前提是仓库在 `work/program/` 下。外部目录支持两个权重平放，或分别保存在 `face_detection_yunet/` 和 `face_recognition_sface/` 下。模型权重仍不上传；用户已允许 `data/` 中的数据库快照、照片、模板及报告按项目需要共享。

## 批量登记与实验

`data/raw_faces/` 的登记、验证及测试目录统一使用指纹编号。五位成员分别为 **001 雷铠荣、002 杨星晨、003 赵亿、004 李天硕、005 王艺琳**。目录标签就是正式 `member_id`，`face_experiment.py` 直接使用该编号。GUI 登记时按相同编号及姓名选择成员。

`data/outputs/face/` 中的登记记录和 2026-12-31 复测结果已使用统一编号。统一编号前的历史报告保留了旧人脸编号，请勿用旧编号配对指纹。当前目录要求见[分工文档第 1.1 节](接口设计与五人分工.md#11-统一成员编号要求)。

在 `data/raw_faces/` 下按用途建目录。文件夹名必须保留编号前导零。每张图只放一个集合，不用同一张图的复制、镜像或连拍近重复图跨集合。组外人员不登记。

| 子目录 | 存放内容 |
|---|---|
| `enrollment/001/` 至 `005/` | 每名成员的单人登记照 |
| `validation/001/` 至 `005/` 和 `validation/unknown/` | 新拍的组内验证照及已获授权的组外验证照 |
| `test/001/` 至 `005/` 和 `test/unknown/` | 独立采集的最终测试照 |

在项目根目录依次运行以下命令。

```powershell
.\.venv\Scripts\python.exe scripts/face_experiment.py enroll
.\.venv\Scripts\python.exe scripts/face_experiment.py validate
.\.venv\Scripts\python.exe scripts/face_experiment.py test
.\.venv\Scripts\python.exe scripts/face_report.py
.\.venv\Scripts\python.exe scripts/debug_members.py --inspect
```

1. `enroll` 自动为有登记照片、尚未建档的编号新建成员，显示名暂用“成员001”等，已有姓名保持不变。每张通过检测的源图单独归档，保存一份 NPZ 并新增一条 SQLite 索引。重复运行时按源文件 SHA-256 跳过已登记的相同文件。会追加新图，移走原始文件不会删除已登记模板。
2. `validate` 固定最小分差 0.03，在验证集比较 10 个候选阈值。最小化组内未正确识别比例与组外误接受比例之和。并列时先选组外误接受率低者，再选最接近默认值 0.50 者。参数写入 `data/face_parameters.json`。验证集和测试集会检查文件内容重复，不能发现同一人的不同图片或重新编码的副本。
3. `test` 用固定参数通过公共接口测量每张图，核对模板快照及验证集清单。组内、组外指标分别以各自有效输入为分母，无效输入单独统计。不要根据最终测试结果反复调参。若要迭代，请准备新一轮独立测试集。
4. `face_report.py` 生成 `data/outputs/face/report.html`，含阈值对比、每人结果及需复查样本。该目录还有 enrollment.csv、validate.csv、test.csv、thresholds.csv 和两份 JSON 摘要。再次运行同一阶段会更新对应文件，需要保留多轮结果时请先归档。
5. `--inspect` 只读检查实际数据库、索引和文件。成员可同步代码和已提交的 `data/` 项目数据；模型权重仍需在各自电脑准备，数据库与源图、模板路径需配套。

## 成员 3 和成员 4 的调用方式

界面将图片保存到独立的临时路径，调用后清理。组内单路识别使用公共入口，双路综合结论由集成层处理。编号应已在成员库存在。

```python
import integration
from contracts import RecognitionError

def register(member_id, image_paths):
    return integration.enroll("face", member_id, image_paths)

def query(image_path):
    try:
        result = integration.identify("face", image_path)
    except RecognitionError as error:
        return f"识别服务异常 · {error}"
    if result["status"] == "matched":
        return f"{result['member_id']} · {result['name']}"
    if result["status"] == "unknown":
        return "组外成员"
    return result["message"]
```

- `face.enroll(member_id, image_paths)` 返回 member_id、modality、saved_count、rejected、message。每个失败项含 path 与 reason。空列表或成员不存在抛出 ValueError。系统异常前已成功登记的模板仍保留，重新运行跳过重复项。
- `face.identify(image_path)` 返回 status、member_id、name、score、metric、message、visualization_path。仅 matched 返回身份。低分或候选不明确返回 unknown。坏图、无人脸和多人脸返回 invalid，不给分。分数采用 cosine_similarity，未计算时分数与指标为 None。默认不写待查照片和标注图，visualization_path 为 None。
- 模型缺失、空库和模板损坏分别抛出 ModelLoadError、GalleryEmptyError、StorageError。公共基类为 RecognitionError。单张登记生成归一化的 128 维 float32 数组 embedding，使用 `allow_pickle=False` 读取。模板元数据记录模型、预处理版本、维度和源图摘要。版本不兼容时请重新登记。

单独联调可在 PowerShell 中运行以下示例，将路径替换为本机文件。手工登记前需先创建成员。

```powershell
.\.venv\Scripts\python.exe scripts/demo_face.py enroll 001 "待登记照片.jpg"
.\.venv\Scripts\python.exe scripts/demo_face.py identify "待识别照片.jpg"
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## 独立测试与算法

各尺寸的检测框和关键点都还原至原图坐标。SFace 从原图对齐得到 112×112 的人脸图，再提取单位特征向量。新版兼容同一模型下按原单尺寸流程生成的模板。比较所有模板时，每名成员取最高分。低于识别阈值、前两名并列或不同成员的分差小于最小分差时拒识。分数不等于身份概率。本项目未实现活体检测。

「个人测试」使用当前会话的临时库，可手动调参，不改动正式登记或正式参数。「样例演示」可使用本地 `data/face_demo/samples/` 下的 scikit-image astronaut.png 和 Matplotlib grace_hopper.jpg。缺少样例时相应用例会跳过。低层调试函数 extract_face_feature、match_feature 和 recognize_face 仅用于内存实验，它们的详细状态与正式接口不同。
