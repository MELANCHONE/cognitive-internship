# 共享项目数据

用户已允许将本目录中的项目数据上传 GitHub，用于组内协同开发与复测。

## 当前共享内容

| 路径 | 内容 |
| --- | --- |
| `members.db` | 成员库快照；本次首次提交时成员、模板和历史采集记录均为 0 条 |
| `face_demo/samples/astronaut.png` | scikit-image 公开样例，供功能测试使用 |
| `face_demo/samples/grace_hopper.jpg` | Matplotlib 公开样例，供功能测试使用 |
| `demo_result.png` | OpenCV 与 NumPy 实验生成的彩色/灰度对照图 |
| `outputs/member_debug_report.json` | 合成数据的成员管理自检报告，不代表真实识别准确率 |

两张公开图片的下载来源见 `scripts/run_integration_tests.py`。模型权重仍由 `.gitignore` 排除，按项目说明在本机准备。

## 后续数据协作

- 登记图片、特征模板和数据库之间的成员编号、相对路径需保持一致；共享时提交互相对应的数据。
- `members.db` 是二进制数据库，建议由成员管理与集成负责人统一维护共享快照，避免多人同时修改产生难以合并的冲突。
- 登记、调参和最终测试数据保持分离，保留样本编号和用途清单。
- 数据提交仍需遵守项目的当前任务范围，不自动把无关输出加入每次代码提交。

## 保留在本机的内容

以下内容仍不上传：

- `uploads/`：界面上传及查询期间使用的临时文件。
- `outputs/git_backups/`：本机未提交修改的补丁备份。
- SQLite 的 `-wal`、`-shm`、`-journal` 临时文件。
- 密钥、`.env`、虚拟环境、厂商 SDK 和模型权重继续使用原有忽略规则。
