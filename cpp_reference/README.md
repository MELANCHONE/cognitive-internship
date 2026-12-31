# 用 C++ 对照理解你负责的 Python 代码

这里是教学源码，不是替换现有系统的 C++ 发布版本。依据当前成员管理与集成代码整理，保留主要函数名、输入输出和业务顺序，便于你边读 Python 边读 C++。

按本次要求：**只编写对照源码，没有编译、运行、自检或测试；只保留在 integration 分支，不推送到 main。** 当前 Python 程序、正式界面、模型、数据库、原图及现有本地注释均不修改。本目录也没有加入 Python 的启动流程。

请先阅读核心模块。进阶验收脚本是控制流讲义，一些 Python 框架能力用抽象接口表示，不是全部完成的可运行移植。不要把 Python 原有测试结论套用到这些未经测试的 C++ 文件。

编号规则更新（2026-12-30）：正式 Python 已改用 `member_ids.py` 和直接目录编号，取消旧映射。本目录的 `member_mapping.cpp` 及部分验收流程保留为早期教学快照，不接入当前系统，也不能用于重命名当前数据。

## 1. 从哪里开始读

推荐顺序：

1. [contracts.hpp](contracts.hpp)：从字段和异常开始，认识 struct、继承和 optional。
2. [config.hpp](config.hpp)：认识配置对象、路径和嵌套 JSON。
3. [member_store.hpp](member_store.hpp) 配合 [member_store.cpp](member_store.cpp)：先看 create_member、get_member、update_member。
4. [sqlite_raii.hpp](sqlite_raii.hpp)：再理解连接、语句、事务为什么要分成三个资源对象。
5. [integration.hpp](integration.hpp) 配合 [integration.cpp](integration.cpp)：看函数对象、多态接口及单输入／双输入判定。
6. [image_utils.cpp](image_utils.cpp)、[template_utils.cpp](template_utils.cpp)、[member_mapping.cpp](member_mapping.cpp)：看辅助数据处理。
7. [member_debug.cpp](member_debug.cpp)：看 Qt 按钮、lambda 与 Python 页面回调的关系。
8. 最后读 [scripts/debug_members.cpp](scripts/debug_members.cpp) 及其他验收流程讲义。

这些文件没有全局 main 入口；main_as_reference 只是供阅读的普通函数，不会因为文件存在就执行。没有新增 CMake 构建、测试目标或自动启动程序。

## 2. 逐文件对应表

| 原 Python 文件 | C++ 对照 | 展开程度 |
| --- | --- | --- |
| [config.py](../config.py) | [config.hpp](config.hpp) | 配置字段、路径和指纹参数 |
| [contracts.py](../contracts.py) | [contracts.hpp](contracts.hpp) | 结果／记录结构、枚举、可空值及全部异常类 |
| [member_store.py](../member_store.py) | [member_store.hpp](member_store.hpp)、[member_store.cpp](member_store.cpp) | 成员维护、归档、模板索引与完整性检查 |
| [integration.py](../integration.py) | [integration.hpp](integration.hpp)、[integration.cpp](integration.cpp) | 算法加载边界、调用、返回值校验、登记核对和综合判定 |
| [image_utils.py](../image_utils.py) | [image_utils.hpp](image_utils.hpp)、[image_utils.cpp](image_utils.cpp) | 图片字节读取、OpenCV 编解码和保存 |
| [template_utils.py](../template_utils.py) | [template_utils.hpp](template_utils.hpp)、[template_utils.cpp](template_utils.cpp) | 数组 dtype、shape、有限值和归一化校验 |
| [旧版 member_mapping.py](https://github.com/MELANCHONE/cognitive-internship/blob/ee53f3f/member_mapping.py) | [member_mapping.hpp](member_mapping.hpp)、[member_mapping.cpp](member_mapping.cpp) | JSON 映射、恒等回退、用户确认及五人一一对应 |
| [member_debug.py](../member_debug.py) | [member_debug.hpp](member_debug.hpp)、[member_debug.cpp](member_debug.cpp) | 独立 Qt 教学页，包含成员、模板、检查三个区域 |
| [scripts/debug_members.py](../scripts/debug_members.py) | [scripts/debug_members.cpp](scripts/debug_members.cpp) | 原 Debug 流程、异常检查、沙盒作用域及参数解析的阅读表示 |
| [scripts/verify_fingerprint_api.py](../scripts/verify_fingerprint_api.py) | [scripts/verify_fingerprint_api.cpp](scripts/verify_fingerprint_api.cpp) | 批次读取、仅登记 enrollment、独立查询及统计的主要流程 |
| [scripts/run_integration_tests.py](../scripts/run_integration_tests.py) | [scripts/run_integration_tests.cpp](scripts/run_integration_tests.cpp) | 资源检查、版本信息与测试执行器边界 |
| [scripts/verify_release_v1.py](../scripts/verify_release_v1.py) | [scripts/verify_release_v1.cpp](scripts/verify_release_v1.cpp) | 正式库副本、单路、固定顺序配对及 GUI 适配流程 |
| [scripts/verify_module_updates.py](../scripts/verify_module_updates.py) | [scripts/verify_module_updates.cpp](scripts/verify_module_updates.cpp) | 补采格式检查、去重登记与前后对比的主要流程 |
| [scripts/verify_project_goals.py](../scripts/verify_project_goals.py) | [scripts/verify_project_goals.cpp](scripts/verify_project_goals.cpp) | 成员目标、留一成员拒识与页面检查的控制流示例，未移植检查显式列出 |

未改写人脸／指纹算法负责人的模块、正式 app.py，也不重建 Python 单元测试工程。上表的 Debug／验收源码只是阅读对照，没有执行其中的测试步骤。

额外的 C++ 桥接文件：

- [support.hpp](support.hpp)：对应 Python 标准库中的路径、时间、UUID、JSON 等便利函数。
- [sqlite_raii.hpp](sqlite_raii.hpp)：用析构函数管理 SQLite 句柄、预编译语句和事务。
- [npz_io.hpp](npz_io.hpp)、[npz_io.cpp](npz_io.cpp)：用 libzip 展示 np.load／np.savez_compressed 的底层适配。
- [scripts/verification_support.hpp](scripts/verification_support.hpp)：集中展示验收脚本共用的数据集、查询、统计与外部环境接口。

## 3. 一段 Python 可以怎样对应着看

Python 的成员创建：

~~~python
member = member_store.create_member("001", "示例成员")
print(member["name"])
~~~

C++ 的对应使用方式：

~~~cpp
// 仅阅读示例，本次未运行。
learning::Config config(std::filesystem::current_path() / "cpp_reference/sandbox");
learning::MemberStore store(config);
auto member = store.create_member("001", "示例成员");
std::cout << member.name;
~~~

对应关系：

| Python | 本目录 C++ 形式 | 注意点 |
| --- | --- | --- |
| member_store 模块函数 | store 对象的成员函数 | 代码通过对象持有 Config 引用 |
| TypedDict 字典 | struct MemberRecord 等 | 访问字段从 member["name"] 变为 member.name |
| None | std::nullopt／std::optional | 查询不到时 optional 没有值 |
| list[T] | std::vector<T> | 元素类型在 C++ 中明确固定 |
| dict[str,T] | std::map<std::string,T> 或 Json | 固定业务类型和原始 JSON 分开表示 |
| with _connection() | Database + Transaction | 正常路径显式 commit；析构负责关闭或回滚 |
| import_module + getattr | IAlgorithm 抽象接口和注册表 | 展示相同的可替换实现思想，不假装 C++ 能 import Python 模块 |
| lambda: ... | [&] { ...; } | 捕获列表明确指出读取外层对象的方式 |
| raise Error(...) | throw Error(...) | 按基类或具体类型 catch |
| *arguments | C++ 参数包 Arguments... | 在 Integration::invoke 中转发给可调用对象 |
| st.session_state + rerun | Qt 窗口对象和 refresh | 两种界面的生命周期不同，不能机械逐行替换 |

## 4. member_store.py 的逐函数索引

| Python 名称 | C++ 对应位置／名称 |
| --- | --- |
| _connection | MemberStore::connection，配合 Database 和 Transaction |
| _now | support.hpp 中的 utc_now |
| _check_id | MemberStore::check_id |
| _check_modality | Modality 枚举及 contracts.hpp 的 modality／text 转换 |
| _metadata_json | MemberStore::metadata_json |
| _relative | MemberStore::relative_path |
| _absolute | MemberStore::absolute_path |
| _require_member | MemberStore::require_member |
| init_db | MemberStore::init_db |
| create_member | MemberStore::create_member |
| get_member | MemberStore::get_member |
| list_members | MemberStore::list_members |
| update_member | MemberStore::update_member |
| delete_member | MemberStore::delete_member |
| archive_source_image | MemberStore::archive_source_image |
| new_template_path | MemberStore::new_template_path |
| add_template | MemberStore::add_template |
| list_templates | MemberStore::list_templates |
| delete_template | MemberStore::delete_template |
| get_statistics | MemberStore::get_statistics |
| check_integrity | MemberStore::check_integrity |

读 create_member 时按以下顺序展开：

1. 检查编号、裁剪和检查姓名。
2. 创建 MemberRecord 结构体。
3. connection 创建 SQLite 连接，Transaction 开启事务。
4. prepare + bind + step 对应 execute(sql, parameters)。
5. 约束错误转换为更容易理解的参数异常。
6. commit 提交，离开作用域自动释放语句和连接。
7. 返回记录。

不要把 Transaction 的析构理解成自动提交。这个教学封装只有显式 commit 成功才提交；异常退出会回滚。SQL 事务也不会自动撤销图片和 NPZ 文件的写入，这一点与 Python 原程序相同。

## 5. integration.py 的逐函数索引

| Python 名称 | C++ 对应 |
| --- | --- |
| _check_modality | Modality 与字符串转换，必要时 text 检查非法枚举值 |
| get_algorithm_status | Integration::get_algorithm_status |
| _load | Integration::load |
| _invoke | Integration::invoke 模板成员函数 |
| validate_recognition_result | Integration::validate_recognition_result |
| identify | Integration::identify |
| enroll | Integration::enroll |
| identify_inputs | Integration::identify_inputs |

### 算法多态为什么这样写

Python 允许两个模块分别提供同名函数。这里用 IAlgorithm 规定同一组虚函数，再让 Integration 持有实现对象。注册表中的 shared_ptr 保持实现对象存活，lambda 捕获这个指针后调用真正实现。

人脸和指纹的具体 C++ 实现不属于你负责的模块，因此本目录没有提供它们。没有注册对象时，会抛 AlgorithmNotReadyError，不会生成假的成员匹配结果。get_algorithm_status 只看教学算法源码目录，依然不能代表模型已就绪。

### 综合逻辑与现有 Python 保持同样的阅读顺序

1. 没输入：参数错误。
2. 只有一路：只调用这一路。
3. 两路：分别调用，并保留各自结果。
4. 任一路系统异常优先形成 error。
5. 没有系统异常但有无效项：invalid。
6. 两路均匹配且编号相同：matched；编号不同：conflict。
7. 两路均未知：unknown；仅一路匹配：unconfirmed。
8. 最终 matched 时再次读当前姓名和编号。

外层没有总分，也不把人脸余弦分数与指纹内点比例平均。

## 6. 模板、图片及编号部分怎样读

image_utils.cpp 对照 Python 的“先读文件字节，再由 OpenCV 解码”。cv::Mat 是图像／矩阵对象；它的 depth、channels、rows、cols 与 NumPy 的 dtype／shape 可以对应理解，但表达方式不同。例如彩色图片在 cv::Mat 中通常仍是二维矩阵、每个位置有三个通道。

template_utils.cpp 对照原有 NPZ 字段约定：

- 人脸 embedding：非空一维 float32，有限值，L2 范数接近 1。
- 指纹 points：非空 N×2 float32，有限值。
- 指纹 descriptors：对应 N×32 uint8。

npz_io 是外部库适配的教学补充，第一次阅读可以先跳过。它只展示本项目使用的普通小端 float32／uint8、C 顺序、扁平具名数组，不是通用 NumPy 格式实现，不加载 Python 对象，也没有做与现有 NPZ 的实际兼容性测试。

member_mapping.cpp 保留早期 JSON 编号转换的教学示例。当前项目已实际统一目录编号，该示例不再对应正式 Python 运行流程；请勿将旧转换再次应用到现有数据。

## 7. Qt 教学页与真实界面的区别

member_debug.cpp 只是你负责的成员调试页的 C++ 表达，不是重新设计正式识别界面。它将成员、模板和检查三个区域放进 Qt 标签页，并用 QObject::connect 绑定 lambda。

Python Streamlit 会在交互后重新执行页面代码；Qt 页面对象通常长期存在，点击按钮后更新控件即可。因此 _finish 对应 refresh 加提示，而不是在 C++ 中虚构一个 st.rerun。

make_member_debug 只创建页面对象，没有 QApplication 主事件循环。本文没有安装 Qt、启动窗口或操作正式数据库。

## 8. 进阶脚本为什么会有 Environment 接口

Python 脚本已经依赖一些现成能力：导入真实算法、复制并隔离成员库、AppTest 驱动 Streamlit、unittest 发现与运行用例、Git 查询和官方模型下载。C++ 标准库不能直接完成所有这些工作。

因此进阶文件用 verification::Environment 的纯虚函数明确表达外部边界。没有提供实现时，不能创建完整环境对象，也就不会产生假的“已验收成功”。这些文件用于对照控制流、RAII、循环、参数和结果统计，不是完整的 C++ 测试／发布工具。

具体简化：

- verify_release_v1.cpp 展示主要查询及配对流程；publish_snapshot 明确阻止教学版正式库发布，没有 --apply。
- verify_module_updates.cpp 保留补采校验、去重及主要前后对比；报告组织和部分负向循环作了简化，可结合 Python 原文件继续阅读。
- verify_project_goals.cpp 明确列出尚未移植的候选 AST、Git 跟踪检查和完整头像断言，functional_goals_met 为 null，不输出正式验收通过。
- run_integration_tests.cpp 不提供一个假装通过的测试执行器；实际框架和下载适配由纯虚函数表示。

原 Python 验收脚本和结论不受影响。本次没有执行这些 C++ Debug／验收函数，也没有重新运行 Python 测试。

## 9. 阅读时要知道的 C++ 差异

- Config、MemberStore 和 Integration 的引用关系有生命期要求。先创建 Config，再创建 Store，最后创建 Integration；依赖对象必须活得更久。
- C++ 参数类型和结构体能在编译阶段排除部分错误，所以不需要逐字复制每个 Python isinstance；原始 JSON 的内容仍要校验。
- C++ 没有 Python 的仅关键字参数，delete_member 中的 cascade 用显式布尔参数及注释解释。
- strip 示例只处理 ASCII 空白；UTF-8 字符数辅助函数假设输入是有效 UTF-8。它们不是 Python 完整 Unicode 行为的替代。
- 路径大小写、中文路径、NPZ 格式细节和浮点容差都没有实测；不能承诺逐字节或逐结果兼容。
- 进阶 pixel_digest 用自己的形状文本表示，适用于讲解“内容摘要”思路，不宣称与 Python 的摘要文本序列化完全相同。

## 10. 仅供以后真正移植时参考的依赖

本次没有安装任何库，也没有配置或构建工程。若未来要把这些阅读材料变为真正的 C++ 实现，需要另外准备同一工具链的依赖，并编译、验证：

| 用途 | 对照代码使用 |
| --- | --- |
| 基础语言 | C++17，filesystem、optional、智能指针、lambda、参数包 |
| JSON | nlohmann/json |
| 数据库 | SQLite3 C 接口 |
| 图片 | OpenCV C++ 的 core、imgcodecs |
| NPZ 教学桥接 | libzip，底层压缩由其依赖提供 |
| 教学调试页、摘要 | Qt Widgets、Qt Core |

这些依赖只是让你知道各个 include 代表什么，不要求现在配置。正式项目仍按原来的 Python 环境运行。

## 11. 本次边界

本目录只进入 integration 分支，不合并、不推送到 main。没有增加 Python 调用 C++ 的连接，没有替换生产模块，没有生成可执行文件，没有修改正式数据。审阅仅限源码阅读、文件对应和 Git 差异／格式；没有编译、运行或测试结论。
