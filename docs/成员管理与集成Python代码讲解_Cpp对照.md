# 成员管理与集成：用 C++ 基础读懂 Python 代码

本文按“已经接触 C++ 的类、对象、多态和 lambda，Python 从基础开始学习”组织。Python 示例围绕当前项目；C++ 示例用于对照概念，标注为示意的代码不要求直接编译。

项目使用 Python 3.11，以下内容以正式版 `fd4edec` 的代码结构为依据。除第 13 节明确标注的完整练习外，其余短代码主要用于对照源文件阅读，可能依赖所在模块的导入和局部变量。

阅读对象是你负责的成员管理与系统集成代码。建议先读第 1～5 节，再沿着第 6～10 节读源文件，最后用第 13 节的隔离例子练习。

## 1. 你负责的代码到底在做什么

你的任务是让成员资料、两种算法、文件和界面按同一套约定协作。具体包括保存“谁是成员”、管理“这个特征属于谁”、检查算法结果、决定双输入是否确认身份，以及提供自检工具。人脸特征怎样提取、指纹怎样匹配，由算法模块实现。

| 文件 | 主要功能 | 建议优先看什么 |
| --- | --- | --- |
| [config.py](../config.py) | 统一项目目录、数据库路径、模型路径和指纹配置 | `Path`、模块变量、字典 |
| [contracts.py](../contracts.py) | 规定结果字段、成员记录及公共异常 | `TypedDict`、类型注解、继承 |
| [member_store.py](../member_store.py) | SQLite 成员维护、模板索引、归档及完整性检查 | `create_member()`、`get_member()`、`_connection()` |
| [integration.py](../integration.py) | 调用算法、检查返回值、执行综合判断 | `identify()`、`_load()`、`identify_inputs()` |
| [image_utils.py](../image_utils.py) | 用 OpenCV 读写图片，支持中文路径 | `read_bgr()`、`write_image()` |
| [template_utils.py](../template_utils.py) | 检查 NPZ 特征文件是否符合约定 | 数组类型、形状、有限数值和归一化 |
| [member_debug.py](../member_debug.py) | 你自己的成员管理与联调调试页面 | 表单、lambda、状态、刷新 |
| [member_mapping.py](../member_mapping.py) | 把人脸原目录编号转换为统一成员编号 | JSON、集合、一一对应检查 |
| [scripts/debug_members.py](../scripts/debug_members.py) | 临时库自检、真实库只读检查、导出报告 | 嵌套函数、lambda、`try/finally`、命令行参数 |
| [scripts/verify_release_v1.py](../scripts/verify_release_v1.py) | 用真实数据验证正式版，并可准备统一成员库 | 上下文管理器、数据库备份、`patch`、固定参数测试 |
| [tests/test_member_store.py](../tests/test_member_store.py) | 检查成员、模板、接口和调试页面 | 测试类、`self`、`setUp()`、模拟模块 |
| [tests/test_member_mapping.py](../tests/test_member_mapping.py) | 检查编号映射不能漏项、重复或未经确认 | 测试方法与预期异常 |

正式识别页面是 [app.py](../app.py)，属于与界面负责人交接的部分。它通过 `integration.py` 调用算法，通过 `member_store.py` 读取姓名和登记图片。

```mermaid
flowchart TD
    UI[正式界面 app.py] --> INT[集成层 integration.py]
    DEBUG[你的调试页 member_debug.py] --> STORE[成员与索引 member_store.py]
    INT --> FACE[人脸模块 face.py]
    INT --> FP[指纹模块 fingerprint.py]
    INT --> STORE
    FACE --> STORE
    FP --> STORE
    STORE --> DB[(SQLite 成员与模板索引)]
    STORE --> FILES[归档图片与 NPZ 特征文件]
```

数据库主要保存关联：成员编号、姓名、模板编号、文件路径和元数据。图片及特征数组保存在磁盘文件中，不是把图片直接塞进姓名字段。

## 2. 先认识一个 Python 文件怎么运行

### 2.1 缩进相当于 C++ 的代码块边界

```python
def readable_name(member):
    if member is None:
        return "未找到成员"
    return member["name"]
```

这里的 `def` 定义函数，行末 `:` 表示接下来有一个代码块。缩进属于语法，一般每级 4 个空格。第二个 `return` 只在函数内部，不在 `if` 内部。普通语句通常不写分号，注释使用 `#`。

用 C++ 的控制流程理解，上面接近“如果记录不存在，就提前返回；否则读取姓名”。无需把每个 Python 函数先改写成类。

文件开头或函数开头的 `"""说明文字"""` 是文档字符串。它也是字符串表达式；放在这些位置时，可以通过 `__doc__` 或 `help()` 查看。

### 2.2 `import` 不是简单地复制头文件

```python
import member_store
from pathlib import Path
import numpy as np
```

| 写法 | 作用 | C++ 对照时要注意 |
| --- | --- | --- |
| `import member_store` | 导入模块，用 `member_store.get_member()` 访问内容 | 可以类比命名空间，但模块是在运行时加载的对象 |
| `from pathlib import Path` | 把模块里的 `Path` 名字引入当前作用域 | 接近只引入某个名称，不等同于预处理 `#include` |
| `import numpy as np` | 给导入的模块绑定一个短名字 | `np` 只是项目约定的别名 |

首次正常导入模块时，会执行其顶层语句。函数体先被定义，调用函数时才执行里面的操作。同一进程中的后续普通 `import` 通常复用缓存的模块，不是每次调用都重新读取整个文件。

项目使用 `import config` 再访问 `config.DB_PATH`，便于调试脚本临时替换配置。若写成 `from config import DB_PATH`，当前文件绑定的名字不会随 `config.DB_PATH` 的重新赋值自动更新。

### 2.3 Python 不要求固定的 `main()`

项目脚本末尾常见：

```python
if __name__ == "__main__":
    raise SystemExit(main())
```

直接运行脚本时，`__name__` 通常是 `"__main__"`，于是执行 `main()`。被其他文件导入时，`__name__` 是模块名，不会执行这个分支。`main` 是程序员取的函数名，不是 Python 关键字。`SystemExit(0)` 表示正常结束，非零退出码用于表示失败。

## 3. 变量、容器、函数：与 C++ 最容易混淆的地方

### 3.1 名字绑定对象，不等于 C++ 的静态变量类型

```python
value = 3
value = "001"
```

两行都合法：名字 `value` 先绑定整数对象，再绑定字符串对象。对象有类型，变量名不要求永远绑定同一种类型。C++ 的 `auto value = 3;` 会在编译时确定变量类型，后续不能因此改成字符串，这一点不同。

成员编号使用 `"001"` 字符串，因为它是标识符，不是用于计算的数字；转成整数 `1` 会丢失前导零。

### 3.2 本项目常用的容器

| Python | 项目里的例子 | C++ 概念对照 |
| --- | --- | --- |
| `list` 列表 | `["face", "fingerprint"]` | 可变长序列，接近 `std::vector`；元素类型不由解释器强制统一 |
| `tuple` 元组 | `(member_id, name)` | 固定位置的一组值，接近 `std::tuple`；元组自身的元素绑定不可修改 |
| `dict` 字典 | `{"member_id": "001", "name": "示例成员"}` | 按键查值，接近映射容器；不同键的值可为不同类型 |
| `set` 集合 | `{"matched", "unknown", "invalid"}` | 去重集合，适合检查某项是否属于允许范围 |
| `None` | 未找到成员、未提供某路输入 | 表示缺少值；有时作用接近空指针或空的 `std::optional`，但它不是指针 |

字典取值 `member["name"]` 与对象属性 `member.name` 是两种操作。当前成员记录是字典，应使用前者。

```python
record = {"name": "示例成员"}
name = record["name"]
score = record.get("score", 0.0)
```

`[]` 取不存在的键会抛出 `KeyError`；`.get()` 可以提供缺省值。`{}` 是空字典，空集合要写 `set()`。`(member_id,)` 才是一个元素的元组，逗号不能省略。

### 3.3 赋值与浅拷贝

```python
first = {"name": "甲", "details": {"count": 1}}
second = first
second["name"] = "乙"
print(first["name"])  # 乙

third = dict(first)
third["name"] = "丙"
print(first["name"])  # 乙
```

`second = first` 没有复制字典，两者绑定同一个对象。`dict(first)` 创建新的外层字典，但里面的 `details` 仍是共享的嵌套对象，这叫浅拷贝。它不等于 C++ 中普通 `std::map` 赋值默认复制整个映射元素的语义。

Python 函数传参也遵循这种对象共享方式：在函数内修改传入的可变字典，调用者可以看到；仅把局部参数重新赋值到另一个对象，不会重新绑定调用者的变量名。不要机械地把所有参数都理解成 C++ 的 `T&`。

### 3.4 类型注解描述约定，不自动检查或转换

源代码里有：

```python
def get_member(member_id: str) -> MemberRecord | None:
    ...
```

- `member_id: str`：希望参数是字符串。
- `->`：后面写返回值类型。
- `MemberRecord | None`：可能返回成员字典，也可能返回 `None`。这里的 `|` 表示联合类型。
- `list[str | Path]`：希望是一个列表，其中元素是字符串或 `Path`。
- `-> None`：函数正常结束时不提供业务结果，作用常接近 C++ 的 `void`；运行时实际返回 `None`。

这些注解可以帮助编辑器和类型检查工具，但 Python 不会仅因为有注解就阻止错误类型。项目中 `isinstance()`、字段检查和异常处理才是实际的运行时检查。上面的 `...` 只表示文档省略函数体；它不是 C++ 的函数声明，也不会自动抛出“未实现”异常。

### 3.5 三种与 `*` 有关的写法

```python
def remove(member_id, *, cascade=False):
    return member_id, cascade

def call(function, *arguments):
    return function(*arguments)

settings = {"mode": "face"}
copied = {**settings, "enabled": True}
```

| 位置 | 意义 |
| --- | --- |
| 参数列表里的单独 `*` | 后面的参数必须按名字传；`remove("001", cascade=True)` 合法，`remove("001", True)` 不合法 |
| 定义里的 `*arguments` | 收集额外的位置参数，得到元组；不是 C++ 指针声明 |
| 调用里的 `function(*arguments)` | 把元组逐项展开为位置参数 |
| 字典里的 `**settings` | 把另一个字典的键值展开到新字典，后面的同名键覆盖前面的 |
| 调用里的 `function(**options)` | 把字典展开为按名称传递的参数 |

## 4. 用类、对象、多态和 lambda 理解本项目

### 4.1 Python 类里的 `self` 对应实例本身

下面是教学示例，不是项目对成员记录的实际存储实现：

```python
class Member:
    def __init__(self, member_id, name):
        self.member_id = member_id
        self.name = name

    def rename(self, new_name):
        self.name = new_name

member = Member("001", "示例成员")
member.rename("新姓名")
```

可以把 `self` 类比 C++ 的 `this`，但 Python 的方法通常把它显式写进参数表。`member.rename(...)` 调用时会自动把实例传给 `self`。`__init__` 是实例初始化方法，不等于负责分配对象的全部构造过程；创建实例时不用写 `new`。

你的业务代码主要组织为模块和函数。测试代码使用类较多，例如 `class StoreTests(IsolatedStore)` 表示继承测试基类，`self.assertEqual(...)` 调用测试对象的方法。

### 4.2 `TypedDict` 外观像类，结果仍是字典

[contracts.py](../contracts.py) 中的实际结构：

```python
class MemberRecord(TypedDict):
    member_id: str
    name: str
    created_at: str
```

在表达字段的目的上，可以对照 C++：

```cpp
// 字段作用的示意；不表示 Python 会采用相同的内存布局或检查方式。
struct MemberRecord {
    std::string member_id;
    std::string name;
    std::string created_at;
};
```

关键区别：C++ 的结构体字段由编译器约束；Python 的 `TypedDict` 主要给类型检查工具使用。项目返回的是 `dict`，用 `record["name"]`，不是 `record.name`。缺失字段、错误类型仍需要集成层检查，不能用 `isinstance(value, MemberRecord)` 来验证 TypedDict 字段。

`Literal["face", "fingerprint"]` 表示类型约定只允许两个字符串，作用近似于限定枚举取值，但不会自动把运行时字符串转换成 C++ 式枚举。`Any` 表示类型检查器暂不限制该位置的具体类型，不是 C++ 的 `void*`。

### 4.3 异常继承是真正的类继承

```python
class RecognitionError(RuntimeError):
    """识别系统异常的公共基类。"""

class StorageError(RecognitionError):
    pass
```

`pass` 是占位语句，表示此处不执行额外操作；子类仍继承父类功能。只有文档字符串的类也有合法的类体，所以第一个类不需要再写 `pass`。

```python
try:
    report = member_store.check_integrity()
except RecognitionError as error:
    print(str(error))
```

按异常基类捕获时，也能捕获其子类，这与 C++ 按异常基类处理派生异常的思路相近。不过 `check_integrity()` 的常规检查失败主要放在返回报告里；并非所有“检查不通过”都会抛异常。

### 4.4 算法切换使用“统一函数约定”的运行时多态

两种模块都提供：

```python
enroll(member_id, image_paths)
identify(image_path)
```

集成层只关心入口能否调用、参数和结果是否符合约定。用 C++ 理解，作用接近通过统一接口选择不同实现：

```cpp
// 仅示意接口思想，Result 在此代表约定好的结果类型。
struct Algorithm {
    virtual Result identify(const std::string& path) = 0;
    virtual ~Algorithm() = default;
};
```

当前 Python 实现没有要求 `face.py` 和 `fingerprint.py` 继承同一个类，也没有写 C++ 的 `virtual`。它在运行时从模块取出函数，并检查是否 `callable`；这是一种按能力和约定使用对象的方式，常称为鸭子类型。不要把它理解成代码里存在一张 C++ 虚函数表。

### 4.5 lambda 是可以传来传去的小函数

你在 [member_debug.py](../member_debug.py) 会看到：

```python
format_func=lambda value: f"{value} · {names[value]}"
```

它等价于先写：

```python
def display_member(value):
    return f"{value} · {names[value]}"
```

再把 `display_member` 传给组件。`value` 是输入参数，冒号后面是一个表达式，表达式的值就是返回值。这里的 `names` 来自外层作用域。Python 没有要求写出 C++ lambda 的捕获列表；外层局部变量通常在调用时通过闭包读取，不要默认它已经按值拍了快照。

在调试脚本中还有：

```python
expect_error(lambda: member_store.create_member("001", "Duplicate"), ValueError)
```

`lambda:` 表示没有参数。传入的是“稍后执行这次创建”的函数对象；若去掉 lambda 直接调用 `create_member(...)`，创建会先发生，辅助函数便来不及包住这次调用并检查异常。用 C++ 类比，就是传入一个可调用对象，而不是提前调用后把返回值传进去。

## 5. 先记住这些语法和关键字

| 写法 | 意思 | 项目中的用途 |
| --- | --- | --- |
| `def`、`return` | 定义函数、返回结果 | 成员操作与公共识别入口 |
| `class` | 定义类 | 公共异常、TypedDict、测试类 |
| `if / elif / else` | 条件分支 | 综合状态判定 |
| `for ... in ...` | 遍历可迭代对象 | 遍历模板、图片和成员 |
| `in / not in` | 成员关系检查 | 白名单、字典键、状态集合 |
| `and / or / not` | 短路逻辑运算 | 输入检查；`and/or` 可能返回某个操作数本身，不总是布尔值 |
| `is / is not` | 比较是否同一个对象 | `value is None`、`type(saved) is int` |
| `== / !=` | 比较值是否相等 | 编号、状态字符串和数组形状 |
| `None / True / False` | 缺少值、真假值 | 无输入、操作是否成功 |
| `try / except` | 执行可能失败的操作并处理异常 | 读文件、访问 SQLite、调用算法 |
| `raise` | 抛出异常；单独写时重新抛出当前异常 | 参数或接口约定不符合要求 |
| `finally` | 离开 try 结构时执行清理 | 关闭连接、恢复临时配置 |
| `with ... as ...` | 管理进入和退出某个上下文 | 事务、文件、临时目录、测试替换 |
| `yield` | 暂停生成器并交出值；恢复后继续执行 | `_connection()` 与 `prepared_snapshot()` |
| `pass` | 占位，不增加行为 | 异常子类、初始化块 |
| `lambda` | 创建只含一个表达式的匿名函数 | 页面格式化及延迟调用 |
| `import / from / as` | 导入模块、名称或绑定别名 | 调用公共模块 |
| `assert` | 调试断言，失败抛 `AssertionError` | 验收与自检；优化运行可能禁用它，不用它替代生产参数校验 |
| `continue` | 跳过本轮，继续下一个元素 | 跳过无关的样本或模板 |

`Path`、`TypedDict`、`isinstance`、`len`、`dict`、`getattr`、`callable`、`print`、`self`、`main` 都不是 Python 的保留关键字；其中有内置名字、库提供的类型，也有程序员约定的名字。`@contextmanager` 中的 `@` 是装饰器语法。

### 5.1 真值与短路判断

`None`、`False`、数值零、空字符串及空容器通常都是假值。所以 `if not paths:` 表示路径集合为空。它比 `paths is None` 的范围更广。

```python
if not isinstance(member_id, str) or not member_id.strip():
    raise ValueError("编号需要是非空字符串。")
```

如果第一项已为真，`or` 后面的表达式不执行，因此不会对错误类型直接调用 `.strip()`。成员编号最终还有正则校验，允许字符的范围由 `_check_id()` 决定。

### 5.2 推导式：把常用循环写成表达式

```python
names = {member["member_id"]: member["name"] for member in members}
```

等价展开：

```python
names = {}
for member in members:
    names[member["member_id"]] = member["name"]
```

方括号版本生成列表；花括号加 `键: 值` 生成字典；花括号只有表达式生成集合；圆括号的相似形式通常是生成器表达式，按需产生元素。

```python
before = {item["template_id"] for item in templates}
valid = all(isinstance(path, (str, Path)) for path in image_paths)
```

`all()` 要求每项为真，遇到假值即可停止；`any()` 遇到真值即可停止。它们对空输入分别返回 `True`、`False`，因此需要非空输入时还应单独检查长度。

## 6. `config.py` 与 `contracts.py`：统一配置和接口

### 6.1 `config.py` 的路径表达式

实际代码：

```python
PROJECT_ROOT = Path(__file__).resolve().parent
DATA_DIR = PROJECT_ROOT / "data"
DB_PATH = DATA_DIR / "members.db"
```

逐项理解：`__file__` 是当前模块文件路径；`Path(...)` 创建路径对象；`.resolve()` 解析为绝对路径并处理路径组成；`.parent` 取父目录；`/` 在 `Path` 对象上被重载为拼接路径。这里不是算术除法。C++ 中也可以通过运算符重载让对象支持类似写法。

大写 `PROJECT_ROOT` 是“按约定当作配置常量”的名字，不像 C++ `const` 那样由语言禁止重新赋值。调试脚本正是通过临时重新赋值来隔离数据。

`FINGERPRINT` 是嵌套字典，例如 `config.FINGERPRINT["orb"]["nfeatures"]` 逐层读取配置值。配置声明路径和参数，并不等于已经加载模型或创建数据库。

### 6.2 `contracts.py` 规定哪些信息必须一起返回

| 结构 | 作用 | 需要记住的约定 |
| --- | --- | --- |
| `RecognitionResult` | 一路算法结果 | 只有 `matched` 提供编号和姓名；分数带指标名称 |
| `InputRecognitionResult` | 单输入或双输入的最终结果 | 保留两路结果和异常，不提供平均后的总分 |
| `RejectedSample` | 某张登记图失败的记录 | `path` 和 `reason` 都是字符串 |
| `EnrollmentResult` | 一次登记的统计 | 成功数与拒绝数之和等于输入图片数 |
| `MemberRecord` | 成员资料 | 编号稳定，姓名可以改 |
| `TemplateRecord` | 模板及成员的关联记录 | 含模板路径、源图路径和元数据 |

`metadata` 是“描述这份特征的信息”，例如模型名、预处理版本、维数；不是成员照片本身。`score` 是某种匹配指标，不是“这个身份正确的概率”。

## 7. `member_store.py`：成员库、模板与资源管理

### 7.1 先理解两张业务表

| 表 | 重要字段 | 含义 |
| --- | --- | --- |
| `members` | `member_id`、`name`、`created_at` | 一条记录代表一个成员 |
| `templates` | `template_id`、`member_id`、`modality`、文件路径、`metadata` | 一条记录代表一份已登记特征的索引 |

`member_id` 是成员主键，模板通过它关联成员。一个人可以有多张登记图、多个模板。`modality` 是识别方式，值为 `face` 或 `fingerprint`。成员数和模板数不相同。

`_SCHEMA` 是三引号包住的 SQL 字符串；SQL 的 `CREATE TABLE`、`PRIMARY KEY`、`REFERENCES`、`SELECT` 等属于 SQL，不是 Python 关键字。`IF NOT EXISTS` 让重复初始化保留已有表。

### 7.2 完整读懂 `create_member()`

下面摘录当前函数的主体，省略说明性注释：

```python
def create_member(member_id: str, name: str) -> MemberRecord:
    _check_id(member_id)
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 64:
        raise ValueError("姓名必须为 1～64 个字符。")
    member = {"member_id": member_id, "name": name.strip(), "created_at": _now()}
    with _connection() as connection:
        try:
            connection.execute(
                "INSERT INTO members(member_id, name, created_at) VALUES (?, ?, ?)",
                (member_id, member["name"], member["created_at"]),
            )
        except sqlite3.IntegrityError as error:
            raise ValueError(f"成员编号已存在：{member_id}") from error
    return member
```

执行顺序：

1. `_check_id()` 检查编号类型、长度及允许字符，防止把任意目录片段当成成员编号。单下划线前缀表示内部辅助函数的命名约定，不是强制的 C++ `private`。
2. `.strip()` 去掉姓名两端空白。`1 <= x <= 64` 是 Python 的连续比较，等价于同时满足两个范围条件；不要按 C++ 的连续比较规则理解。
3. 创建成员字典，`_now()` 生成带 UTC 时区的时间字符串。
4. 进入连接上下文，执行参数化 SQL。三个 `?` 是 SQLite 的参数占位符，实际数据由第二个参数元组传入，不是 f-string 拼接 SQL。
5. 唯一性等约束冲突会产生 `IntegrityError`，这里转换为更容易理解的 `ValueError`。`from error` 保留原始异常作为原因，便于追踪。
6. 正常离开上下文，事务处理完成，返回成员字典。若抛异常，`return member` 不会执行。

`connection.execute(...)` 是对象的方法调用；`member["name"]` 是字典下标访问。最后一个参数后的逗号是允许的尾逗号，便于多行维护。

### 7.3 `_connection()`、`with` 与 C++ RAII

核心结构如下，省略初始化 SQL 等步骤：

```python
@contextmanager
def _connection():
    connection = None
    try:
        connection = sqlite3.connect(config.DB_PATH, timeout=10)
        with connection:
            yield connection
    except (sqlite3.Error, OSError) as error:
        raise StorageError(f"成员数据库操作失败：{error}") from error
    finally:
        if connection is not None:
            connection.close()
```

从 `with _connection() as connection:` 的使用方看：

```text
进入 with → 执行 yield 之前的初始化
          → yield 把连接交给使用方
          → 使用方执行 INSERT / SELECT 等
离开 with → 生成器恢复，处理事务、异常及 finally 关闭
```

`yield` 不是普通 `return`：它暂停并保留执行位置，之后还能恢复。`@contextmanager` 把这种只交出一次资源的生成器函数包装成可供 `with` 使用的上下文管理器；调用装饰后的函数时，不会立刻把整个函数体跑完。

它在资源作用域上可以类比 C++ RAII，但实际通过上下文管理协议控制。尤其注意：**`with sqlite3.Connection` 主要管理事务，正常退出提交、异常退出回滚；它不会因此自动关闭连接。** 本项目用 `finally: connection.close()` 明确关闭。正式版脚本中另外使用 `closing(...)` 达到退出时关闭的目的。

数据库事务也不等于“所有文件操作都能回滚”。SQL 回滚不会自动删掉已经写入磁盘的图片或 NPZ，文件清理由负责写文件的流程单独处理。

### 7.4 查询、条件表达式及 SQL 单参数元组

```python
def get_member(member_id: str) -> MemberRecord | None:
    _check_id(member_id)
    with _connection() as connection:
        row = connection.execute("SELECT * FROM members WHERE member_id = ?", (member_id,)).fetchone()
    return dict(row) if row else None
```

`.fetchone()` 取一条结果，没有结果时返回 `None`。连接设置了 `sqlite3.Row`，因此 `dict(row)` 可以转换成按列名访问的字典。`A if 条件 else B` 是条件表达式，对照 C++ 的 `条件 ? A : B`；顺序不同。

`(member_id,)` 是只含一个参数的元组。`(member_id)` 只是加括号的原值，不能用它替代 SQL 所要求的参数序列。

### 7.5 全部函数的功能速查

| 函数 | 功能或返回值 | 读代码时的重点 |
| --- | --- | --- |
| `_connection()` | 提供连接与事务作用域 | 装饰器、yield、finally |
| `_now()` | UTC 时间文本 | `datetime.now(timezone.utc).isoformat()` |
| `_check_id()` | 检查编号格式 | `isinstance`、正则 `re.fullmatch()` |
| `_check_modality()` | 限制两种识别方式 | 集合、`not in` |
| `_metadata_json()` | 字典编码为 JSON 文本 | `json.dumps()`、`allow_nan=False` |
| `_relative()` | 校验数据目录边界，保存为项目相对路径 | `.resolve()`、`.is_relative_to()`、`.relative_to()` |
| `_absolute()` | 恢复对外使用的绝对路径并检查边界 | `Path /` 拼接与异常 |
| `_require_member()` | 确认成员存在 | SQL 查询与 `is None` |
| `init_db()` | 初始化目录和表，可重复调用 | `with` 内的 `pass` 仍会触发上下文进入和退出 |
| `create_member()` | 创建成员，返回成员字典 | 字段校验、参数化 INSERT |
| `get_member()` | 查询单人或返回 None | 单元素元组、条件表达式 |
| `list_members()` | 按编号／姓名包含搜索，返回列表 | SQL `instr`、列表推导式 |
| `update_member()` | 改姓名，保留编号和创建时间 | UPDATE 后重新 SELECT |
| `delete_member()` | 有模板时默认阻止；显式级联可移除关联索引 | 仅关键字参数、事务、兼容旧历史表 |
| `archive_source_image()` | 原图读出后另存 PNG，返回新路径 | 不修改原图；不提取特征、不写模板索引 |
| `new_template_path()` | 分配唯一 NPZ 路径并建目录 | `uuid4().hex`，此时还没有特征文件和索引 |
| `add_template()` | 检查已存在的特征与源图，保存索引，返回模板编号 | 路径归属、模板校验、JSON、INSERT |
| `list_templates()` | 查某类或某成员模板，返回记录列表 | SQL JOIN、当前姓名、相对／绝对路径转换 |
| `delete_template()` | 删除一个索引，有记录时返回 True | 不删除图片和 NPZ |
| `get_statistics()` | 返回成员及两类模板数量 | `COUNT`、`GROUP BY`、`sum`、`.get(..., 0)` |
| `check_integrity()` | 只读检查 DB、关联、路径、文件及 NPZ | 数据库不存在不会自动新建；问题汇总到 `issues` |

`new_template_path()` 中的“模板”指算法特征文件，不是 C++ 的 `template<typename T>`。`uuid4().hex` 用于生成唯一命名，不是成员编号，也不是识别分数。

`list_templates()` 使用成员表 JOIN 获取当前姓名，因此改名后不需要手工修改每份特征文件。完整性检查通过只说明数据结构及关联满足要求，不等于识别准确率已经达标。

## 8. `integration.py`：把两种算法接成统一接口

### 8.1 `get_algorithm_status()` 只检查代码文件

该函数遍历 `_MODULES`，返回每个算法源文件是否存在。字典推导式相当于逐个填结果表。它不导入模型，不执行推理；`source_present=True` 不能解释成“算法已经可用”。

### 8.2 `_load()`：按名字取出模块里的函数

核心片段：

```python
module_name = _MODULES[modality]
module = import_module(module_name)
function = getattr(module, operation, None)
if not callable(function):
    raise AlgorithmNotReadyError("算法入口尚未提供。")
```

这段可以作为阅读片段理解，完整异常转换见源文件：

- `_MODULES` 把 `face`／`fingerprint` 对应到模块名。
- `import_module("face")` 按字符串导入模块，与字面量 `import face` 的目的相近。
- `getattr(module, "identify", None)` 获取模块的 `identify` 属性，缺少时返回 None。
- `callable(function)` 检查取出的对象是否能被调用，但不保证函数签名及返回值正确，所以还要后续校验。

模块本身缺失，与模块内部依赖缺失，会得到不同提示。例如已有 `face.py` 但其内部某依赖无法导入，不能把它简单报告成“人脸源码没有提交”。

### 8.3 `_invoke()`：函数对象和参数展开

```python
def _invoke(function, *arguments):
    try:
        return function(*arguments)
    except NotImplementedError as error:
        raise AlgorithmNotReadyError("该算法接口仍是占位实现，请联系对应负责人完成接入。") from error
```

`function` 像 C++ 的函数指针或 `std::function` 一样，是可以作为参数传入的可调用对象。`*arguments` 先收集参数，再在调用位置展开，因此同一辅助函数能转发一参数的查询，也能转发两参数的登记。

### 8.4 `validate_recognition_result()`：类型注解之外的真正检查

此函数核对字段、状态、成员身份、分数、指标及可视化路径，并返回外层浅拷贝。关键语法包括：

```python
fields = {"status", "member_id", "name", "score", "metric", "message", "visualization_path"}
complete = fields.issubset(result)
```

`issubset()` 检查所需字段是不是结果字典键的子集。实际源代码会先确认 `result` 是字典，再检查字段，避免对错误对象继续操作。

| 检查点 | 为什么需要 |
| --- | --- |
| 状态只允许 matched／unknown／invalid | 单路不能擅自返回综合状态 |
| 只有 matched 提供编号与姓名 | 未确认身份时不能泄露或误展示成员身份 |
| 分数必须是有限实数 | NaN、无穷大不能用于有效结果 |
| 明确排除布尔分数 | Python 中 `bool` 是 `int` 的子类，`isinstance(True, int)` 为真 |
| 人脸与指纹各有分数范围和 metric | 不能把不同指标混用 |
| invalid 的 score 和 metric 都为 None | 无效图像没有完成有效打分 |
| `result = dict(result)` | 转换外层字段时不直接修改算法返回的原字典 |

`isinstance(value, Real)` 接受符合实数类型层次的对象；`type(saved) is int` 则是严格要求内置 int。两种写法有不同目的。

### 8.5 `identify()` 的完整调用链

```python
function = _load(modality, "identify")
result = validate_recognition_result(_invoke(function, image_path), modality)
```

可以按由内到外的顺序阅读第二行：先调用算法，取得字典；再校验字典，得到规范化结果。匹配成功后，还会用 `member_store.get_member()` 检查成员仍存在且姓名与当前库一致，避免过期姓名或已经删除的身份继续被确认。

```mermaid
sequenceDiagram
    participant UI as 调用方
    participant I as integration.py
    participant A as 单路算法
    participant S as member_store.py
    UI->>I: identify(modality, image_path)
    I->>A: identify(image_path)
    A-->>I: RecognitionResult 字典
    I->>I: 检查字段、状态和分数
    opt 匹配成功
        I->>S: get_member(member_id)
        S-->>I: 当前成员资料
    end
    I-->>UI: 规范化结果或异常
```

### 8.6 `enroll()` 为什么比较登记前后集合

```python
before = {item["template_id"] for item in before_records}
after = {item["template_id"] for item in after_records}
added_count = len(after - before)
```

这是对源代码集合逻辑的展开示意。`after - before` 是新增编号的集合；`before.issubset(after)` 表示旧索引没有消失。项目把新增数与算法返回的 `saved_count` 比较，防止算法仅返回“成功”却没有写索引。

还会检查成功数加拒绝数等于输入数。这个核对不是一个跨文件、跨算法的自动回滚事务：若算法中途发生系统故障，先前已成功写入的部分可能保留，应查询实际索引后再决定重试。

### 8.7 `identify_inputs()` 如何综合判断

实际函数签名中的单独 `*` 要求调用者明确写参数名：

```python
result = integration.identify_inputs(
    face_image_path="人脸查询图.jpg",
    fingerprint_image_path="指纹查询图.png",
)
```

只提供人脸时，不调用指纹；只提供指纹时，不调用人脸。两个参数都是 None 时，直接抛 `ValueError`。

| 条件 | 外层状态 | 身份是否确认 |
| --- | --- | --- |
| 任何一路发生系统异常 | `error` | 不确认，尽量保留另一项的结果 |
| 没有系统异常，但有一路输入无效 | `invalid` | 不确认 |
| 只有一路输入 | 沿用该路 matched／unknown／invalid | 仅 matched 确认 |
| 两路 matched 且编号相同 | `matched` | 确认该成员，并重新读取当前姓名 |
| 两路 matched 但编号不同 | `conflict` | 不确认 |
| 两路都是 unknown | `unknown` | 不确认，显示组外成员 |
| 一路 matched、另一路 unknown | `unconfirmed` | 不确认 |

源代码用 `.update(status=..., message=...)` 批量更新字典；这里的名称参数由 `dict.update()` 当作键值合并。`errors[channel] = ...` 把具体通道异常记录下来。业务上的“未知成员”与“系统坏了”必须分开，不能把异常直接转成组外成员。

## 9. 图片、特征和编号映射

### 9.1 `image_utils.py`：字节与图片数组是两层东西

`read_bgr()` 的核心顺序：

```python
encoded = np.fromfile(Path(path), dtype=np.uint8)
image = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
```

第一行读的是文件的压缩字节，第二行才解码成像素数组。这样由 NumPy 处理文件路径、由 OpenCV 解码，有助于处理 Windows 中文路径。成功后返回 `H×W×3` 的 `uint8` 数组，三个颜色通道顺序是 BGR。灰度输入在这里也统一解码为三通道。

`write_image()` 反过来先用 `cv2.imencode()` 得到编码字节，再用 `Path.write_bytes()` 写入磁盘。`success, encoded = ...` 是序列解包，作用类似 C++ 结构化绑定的使用体验。保存函数返回 Path；调用者给出相同已有文件名时会覆盖，所以归档流程使用新生成的 UUID 文件名。

### 9.2 `template_utils.py`：检查结构，不提取特征

```python
with np.load(path, allow_pickle=False) as arrays:
    vector = arrays["embedding"]
```

NPZ 可以保存多个具名 NumPy 数组，类似一个装着若干数组的压缩文件。`with` 负责退出时释放所加载文件的相关资源；`allow_pickle=False` 表示不通过 pickle 还原任意 Python 对象。

| 属性或函数 | 意思 | 本项目的检查 |
| --- | --- | --- |
| `.dtype` | 每个元素的数值类型 | 人脸向量及指纹坐标用 float32，指纹描述子用 uint8 |
| `.ndim` | 有几个维度 | 人脸向量 1 维、指纹点坐标 2 维 |
| `.shape` | 每个轴的长度 | points 是 N×2，descriptors 是 N×32 |
| `.size` | 元素总数 | 排除空特征 |
| `np.isfinite(...).all()` | 每个元素都必须是有限值 | 排除 NaN 和无穷大 |
| `np.linalg.norm()` | 这里计算向量的 L2 范数 | 人脸特征归一化后应接近 1 |
| `np.isclose()` | 考虑浮点容差的接近比较 | 不直接要求浮点计算结果精确等于 1 |

可以类比读取 C++ 数组后检查元素类型和行列数，但 NumPy 数组本身是一个对象。普通 Python `float` 与 NumPy `float32` 也不是同一类型。

此公共校验器不限定人脸必须 128 维，实际模型维数由人脸模块进一步检查，所以自检可以使用 4 维单位向量验证存储格式。它也不判断这份合成数组真的能识别人。

### 9.3 `member_mapping.py`：把数据标签统一起来

当前已确认的映射是：人脸原目录 `001→003、002→001、003→004、004→002、005→005`，箭头右侧为正式成员／指纹编号。姓名来自 `data/member_names.json`。原始图片目录保留不改名。

`face_member_mapping()` 使用 `json.loads(path.read_text(...))` 把 JSON 文本转成 Python 对象，然后核对确认来源、编号范围和一一对应关系。

```python
same_keys = set(mapping) == set(IDS)
same_values = set(mapping.values()) == set(IDS)
```

`set(mapping)` 取得字典所有键的去重集合；`.values()` 取得值视图。五个键和五个目标都恰好覆盖 IDS，才能在当前五人场景下形成一一对应。代码还会检查值确实为字符串。

文件不存在时，辅助函数返回恒等映射，兼容旧的隔离测试。文件存在却损坏、缺项或未经确认时会报错；正式版验收脚本另外要求确认文件必须存在，不能把恒等回退当成正式数据已确认。

## 10. `member_debug.py`：页面、对象和 lambda 的实际结合

Streamlit 交互通常会让脚本重新从上到下执行。它不像一个一直停在 `while` 里的传统 C++ GUI 主循环；大部分刷新过程由框架管理。

| 代码形式 | 功能 |
| --- | --- |
| `st.tabs([...])` | 创建标签页，返回可进入的页面区域对象 |
| `with member_tab:` | 后面的界面元素显示到该标签区域 |
| `with st.form(...):` | 组织一起提交的输入 |
| `st.form_submit_button(...)` | 本轮是否提交表单 |
| `st.button(...)` | 本轮是否点击按钮；不是自动注册一个 C++ 虚函数 |
| `key=...` | 为组件提供稳定标识 |
| `format_func=lambda ...` | 把真实选项编号转换成显示文本 |
| `st.session_state[...]` | 保存跨刷新、当前会话的数据 |
| `st.rerun()` | 请求框架重新执行页面脚本 |

例如下拉框的真实选项是 `001`，通过 lambda 可以显示成 `001 · 姓名`。用户选择后传给存储层的仍是稳定编号，不是整段显示文字。

`_finish()` 先把提示放进 `session_state`，再请求刷新；下一轮用 `.pop()` 取出并移除提示，所以只展示一次。普通局部变量不会自动跨刷新保留；数据库数据则独立于会话保存在磁盘。

页面“删除成员”需要勾选确认后才启用按钮，然后显式传 `cascade=True`。这与底层默认删除保护一起工作，且只删除关联记录，磁盘文件保留。

## 11. Debug 和正式版脚本怎么读

### 11.1 `scripts/debug_members.py`

`run_smoke()` 用临时目录、合成图片和合成特征检查存储流程。它里面的 `passed()`、`expect_error()` 是嵌套函数，能访问外层的 `steps` 等对象；可以结合 C++ 闭包概念理解。

```python
original = config.PROJECT_ROOT, config.DATA_DIR, config.DB_PATH
try:
    # 在临时路径中运行自检。
    pass
finally:
    config.PROJECT_ROOT, config.DATA_DIR, config.DB_PATH = original
```

逗号把三个原配置打包成元组，最后再解包恢复。`finally` 使测试出错时也恢复路径。实际代码在 try 中创建 `TemporaryDirectory`，不是在真实成员库上创建示例成员。该函数会临时改模块配置，应作为独立 Debug 进程运行，不要直接塞进并发 Web 请求里。

`main()` 使用 `argparse`：

- `add_argument("--inspect", action="store_true")`：加上这个开关时得到 True，默认 False。
- `add_argument("--report", type=Path)`：把报告路径参数转换为 Path。
- `parse_args()`：读取命令行参数，放到 `arguments.inspect` 等属性里。
- `return 0 if report["ok"] else 1`：把检查成功与否变成退出码。

`sys.path.insert(0, ...)` 是把项目根目录加入模块搜索路径，使直接执行 `scripts/` 里的文件时也能找到公共模块，不是修改 Windows 的系统 PATH。

### 11.2 `scripts/verify_release_v1.py`

这个脚本在功能正确性自检之外，增加了真实图片、固定参数、真实身份对应及正式库准备。可以按以下顺序阅读：

| 函数 | 功能 | 关键语法／库 |
| --- | --- | --- |
| `digest()`、`pixel_digest()` | 对文件或像素内容生成摘要，核对变化与重复 | `hashlib`、`.read_bytes()`、`.tobytes()` |
| `fingerprint_samples()` | 读取固定采集批次及 JSON 标签，检查数量和重复 | `rglob()`、`sorted()`、字典展开 |
| `prepared_snapshot()` | 创建隔离库、迁移身份与路径、准备模板 | `@contextmanager`、`yield`、`closing`、`patch.multiple` |
| `summarize()` | 区分有效组内、组外、拒识、错认和无效输入 | 列表推导式、`sum()`、条件表达式 |
| `query()` | 调公共单路接口并记录结果和耗时 | `perf_counter()`、字典 |
| `combined_case()` | 真正调用双输入接口并核对状态与身份 | 条件分支、断言 |
| `gui_checks()` | 用 AppTest 驱动真实 app.py | 组件对象、嵌套辅助函数 |
| `publish_snapshot()` | 先备份，再把验证后的库及参数准备到正式位置 | `shutil.copy2()`、SQLite backup、`.replace()` |
| `verify()` | 组织完整测试与结果，默认只在隔离副本操作 | 上下文管理、循环、来源检查 |
| `main()` | 解析 `--apply`，导出 JSON 报告 | argparse、退出码 |

`with patch.multiple(config, DATA_DIR=data, DB_PATH=db):` 是临时替换对象属性，离开该块会恢复。这里的 `patch` 是测试工具，并不是改写 config.py 源文件。`closing(...)` 要求离开块时调用对象的 `.close()`。

`source, target` 之类的名字只是变量名；需要根据上下文分清它指正式路径、隔离路径还是数据库连接。`Path.replace()` 在这里执行文件替换，不是字符串的 `.replace()`，也不自动保证“数据库与参数两个文件一起完成跨文件事务”；脚本另外有备份与出错恢复逻辑。

默认执行完整测试时不更新正式成员库。`--apply` 会在验证通过后备份并更新正式库，所以学习或普通复测先使用无该开关的命令。该脚本针对本轮固定数据量写了数量断言，后续增加样本时需要同步调整验收基线。

### 11.3 其他集成脚本

[scripts/verify_fingerprint_api.py](../scripts/verify_fingerprint_api.py) 单独验证指纹登记和查询公共接口，使用独立临时库。[scripts/run_integration_tests.py](../scripts/run_integration_tests.py) 用 `unittest` 发现并运行测试，也可按显式参数准备官方人脸模型和公开测试资源。它们解决的分别是“真实单项 API 能否跑通”和“已有回归用例是否仍通过”，不要把测试执行成功直接等同于识别率 100%。

## 12. 测试文件中的类、对象与模拟

```python
class StoreTests(IsolatedStore):
    def test_example(self):
        self.assertEqual(1 + 1, 2)
```

这是教学结构，实际测试包含成员和模板操作。`StoreTests` 继承项目测试基类，基类又继承 `unittest.TestCase`。以 `test_` 开头的方法由测试框架发现；每项测试前会运行 `setUp()`。`self.assertEqual()` 比较结果，失败会记录为测试失败。

```python
with self.assertRaises(ValueError):
    member_store.create_member("../outside", "测试成员")
```

意思是“这段代码应该抛 ValueError”；若没有抛出，测试反而失败。`addCleanup()` 注册测试结束后的恢复操作，即使断言失败也会尽量执行。`patch.object()` 或 `patch.multiple()` 用于暂时替换路径、函数或模块行为，不能据此把模拟测试的结果说成真实算法准确率。

`tests/test_member_store.py` 使用临时库，包含成员和模板维护、接口字段、错误分数、模拟算法及页面操作等检查。`tests/test_member_mapping.py` 重点防止编号被漏填、重复映射、错误类型或未确认映射污染。

## 13. 一个可以安全练习的完整例子

在项目根目录新建你自己的练习脚本时，可以使用下面的完整内容。它在被忽略的 uploads 子目录创建临时库，退出时自动清理，不向正式成员库添加“示例成员”。

```python
from pathlib import Path
import tempfile
from unittest.mock import patch

import config
import member_store

scratch = config.DATA_DIR / "uploads"
scratch.mkdir(parents=True, exist_ok=True)

with tempfile.TemporaryDirectory(prefix="learning-", dir=scratch) as directory:
    data = Path(directory).resolve()
    with patch.multiple(config, DATA_DIR=data, DB_PATH=data / "members.db"):
        member_store.init_db()
        member = member_store.create_member("001", "示例成员")
        print(member["member_id"], member["name"])

        member_store.update_member("001", "改名后的成员")
        print(member_store.get_member("001")["name"])
        print(member_store.get_statistics())

        try:
            member_store.create_member("001", "重复成员")
        except ValueError as error:
            print("预期的错误：", error)

        print(member_store.check_integrity()["ok"])
```

可以尝试解释这些输出：第一次姓名是“示例成员”，改名后是“改名后的成员”，成员数为 1、模板数为 0，重复编号被拒绝，最后完整性检查为 True。模板数为 0 仍可能是完整的空模板库，但这不表示现在能够执行人脸或指纹识别。

### 推荐的阅读与动手顺序

1. `config.py`：认出路径对象和字典，找到 DB 真正保存在哪。
2. `contracts.py`：画出成员、模板、单路结果和外层结果各有哪些字段。
3. `member_store.py`：先跟踪 create/get/update，再理解连接上下文和模板索引。
4. `integration.py`：从 identify 一次调用开始，再看动态加载、校验和双输入矩阵。
5. `member_debug.py`：找出输入、提交、函数调用、提示和刷新之间的关系。
6. `scripts/debug_members.py`：理解为什么临时库中的测试不会修改正式库。
7. `member_mapping.py`、`scripts/verify_release_v1.py`：最后看真实数据身份统一和正式验收。

项目根目录可运行：

```powershell
# 最适合入门：隔离自检，不运行真实识别模型
.\.venv\Scripts\python.exe scripts/debug_members.py

# 只读检查正式库与文件
.\.venv\Scripts\python.exe scripts/debug_members.py --inspect

# 单独查看你负责的成员与公共接口测试
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_member_store.py -v

# 打开你的调试页面；页面中的维护操作会操作正式库
.\.venv\Scripts\python.exe -m streamlit run member_debug.py
```

## 14. 汇报时可以怎样说明自己的工作

可以按实际实现这样描述：

> 我负责成员管理与系统集成。通过 SQLite 保存成员资料及模板索引，让人脸和指纹共享统一身份；通过公共结果类型和运行时检查约束两种算法接口；根据两路身份是否一致做综合判定，区分未知、无效输入和系统异常；同时实现图片和特征格式校验、编号映射、调试页面及隔离测试。人脸和指纹的特征提取由各自算法模块完成，我负责使它们在统一的数据和接口下正确协作。

面对具体代码时，优先回答三件事：输入是什么、函数做了哪些检查和操作、正常或异常时给调用者什么结果。能把 `create_member()` 与 `identify_inputs()` 两条流程说清楚，就能串起你负责部分的主要功能。
