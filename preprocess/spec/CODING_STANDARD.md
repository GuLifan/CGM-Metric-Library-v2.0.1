# Coding Standard（代码规范）

| 项目 | 内容 |
|---|---|
| 文档版本 | 1.0.2 |
| 适用代码 | Preprocess 1.0.2（`preprocess/src/`） |
| 修订人 | DSH Assistant (lead) |
| 修订时间 | 2026-12-08 |
| 状态 | 已与 Lifan 商定（2026-12-08）；1.0.2 按新目录重排，规范内容未变 |

## 1. 语言与运行环境

- Python **3.13.12**（项目 `.venv`，由 uv 创建）。
- 运行依赖锁定在项目根 `pyproject.toml` + `uv.lock`（安装：`uv sync --frozen`）；备用依赖清单见本目录 `requirements.txt`。

| 依赖 | 版本范围 | 用途 |
|---|---|---|
| `openpyxl` | `>=3.1,<4` | xlsx 兜底读取、兼容性保障 |
| `python-calamine` | `>=0.3,<1` | xlsx 快速读取（优先路径） |
| `PyYAML` | `>=6,<7` | 读取 `preprocess_config.yaml` |

- 只使用长期维护、wheel 覆盖完善的依赖；不引入 pandas/numpy 等预处理用不到的重依赖。

## 2. 目录与模块边界

```text
CML v2.0.1/
├── pyproject.toml                  # 项目根依赖（uv.lock 锁定）
├── uv.lock
├── .python-version
└── preprocess/
    └── src/                        # 包目录：python -m src（在 preprocess 目录执行）
        ├── __init__.py             # 版本号
        ├── __main__.py             # 命令行入口
        ├── constants.py            # 常量/状态码/表头别名/阈值
        ├── errors.py               # 异常分级
        ├── models.py               # 数据类（RawTable/PhaseResult/FileOutcome…）
        ├── config.py               # yaml 读取、校验、快照
        ├── log_setup.py            # 日志文件与控制台
        ├── inventory.py            # 文件发现、输出路径映射
        ├── readers.py              # 原始文件读取与表头适配
        ├── timebase.py             # 时间解析、数值解析、格式化、时钟异常
        ├── cadence.py              # 5 分钟 / 1 分钟 / 其它
        ├── phase.py                # SPIKE/HOLD 风格与行索引相位
        ├── normalize.py            # 1 min→5 min、名义时间轴
        ├── writer.py               # CSV 原子写出
        ├── pipeline.py             # 单文件流水线（一个步骤一个函数）
        └── batch_runner.py         # 批次编排、并行、日志、汇总
    ├── preprocess_config.yaml      # 用户填写（唯一配置入口）
    ├── preprocess_guide.md         # 临床版流程说明
    └── preprocess_runner.py        # 一键启动（定位 .venv 后执行 python -m src）
```

规则：
1. `src` 是一个包（有 `__init__.py`）：模块之间使用**包内相对导入**（`from . import constants as C`、`from .config import ...`）；
   运行方式固定为在 `preprocess` 目录执行 `python -m src`（preprocess_runner.py 已封装：标准库启动器，定位 .venv 后执行 python -m src），不要直接双击 `__main__.py`；启动请用 `preprocess_runner.py`。
2. 每个模块只负责一个处理阶段；模块之间通过 `models.py` 的数据类传递，禁止跨层读取对方内部实现。
3. `batch_runner` 是唯一写日志与并行调度的模块；worker 不写日志，只返回结构化结果。
4. `readers` 不做医学语义判断；`normalize`/`phase` 不做文件 IO。

## 3. 注释规范（Lifan 要求）

1. **全部注释使用中文**（变量名/函数名/代码标识符用英文）。
2. **函数整体注释必须写在函数定义的前一行**（紧邻 `def` 上一行），例如：

   ```python
   # 读取原始 CGM 文件并识别表头，源文件只读
   def read_raw_table(path: Path) -> RawTable:
   ```

   若有装饰器，函数整体注释写在装饰器上方；函数内部可使用简短 docstring 补充返回值说明。
3. **重要节点逐行注释**：表头识别分支、相位判定、时钟重建、丢弃判定、文件路径拼接、数据格式转换等位置必须逐行注释"为什么"而非"是什么"。
4. **常修改位置**：配置默认值、表头别名、状态码、阈值常量集中在 `constants.py`，并注释"修改时的注意事项"。
5. 禁止无意义注释（如 `# 循环`）；注释应解释意图、边界、医学/数据语义。

## 4. 文件头规范（每个代码文件必须包含）

```python
# -*- coding: utf-8 -*-

# PATH: preprocess/src/<module>.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-08 LIFANGU
# INTRODUCTION: <一句话职责>

"""
    <缩进的模块说明 docstring>
"""
```

- `preprocess_runner.py` 的 PATH 为 `preprocess/preprocess_runner.py`；
- `preprocess_config.yaml` / `preprocess_guide.md` 使用对应的 PATH / VERSION / LAST UPDATED / INTRODUCTION 头部（注释符按文件类型调整）；
- 文件名、依赖、版权版本、修订人与修订时间由上述字段共同承担；不再使用旧的多行分隔符式文件头。

## 5. 命名与类型

1. 模块/函数/变量：`snake_case`；类：`PascalCase`；常量：`UPPER_SNAKE_CASE`；私有函数/模块内辅助：`_` 前缀。
2. 所有公开函数必须写类型注解（参数与返回值）；复杂结构用 `dataclass(frozen=True)`。
3. 状态码、表头别名、阈值等字符串常量不得散落在代码里，统一放 `constants.py`。
4. 禁止 `import *`；禁止裸 `except:`；禁止吞异常不记录。

## 6. 错误处理

1. 两类异常：
   - `ConfigError`（批次级：配置/目录问题，终止整批）；
   - `FileProcessError`（文件级：读取/表头/丢弃条件，记录日志后继续）。
2. 未预期异常在单文件流水线最外层捕获为 `DISCARDED_UNEXPECTED_ERROR`，记录异常类型与消息，批次继续。
3. 错误消息使用中文，必须包含足够定位信息（文件相对路径、原因）。
4. 不在库代码里 `print`；统一走 `logging`（控制台 + 文件）。

## 7. 路径与写盘安全

1. 统一使用 `pathlib.Path`；用户路径经 `expanduser().resolve()` 规范化。
2. 程序启动时校验：输出根 ≠ 输入根，且二者不互为祖先/后代（防覆盖源数据、防输出被再次扫描）。
3. 原始文件只以读模式打开；不存在任何写入/删除/移动原始文件的操作。
4. 输出先写同目录 `.tmp`，`os.replace` 原子替换；异常时清理临时文件。
5. 输出父目录按镜像结构自动创建；不覆盖已存在文件时先记录日志再覆盖（同一输入重跑幂等）。

## 8. 日志规范

1. 使用标准库 `logging`；格式：`时间 | 级别 | 消息`。
2. 每批一个日志文件（`preprocess_<批次名>_<时间戳>.log`），同时输出控制台。
3. INFO 记录逐文件结果与汇总；WARNING 记录可继续的异常（时钟跳变、裁剪、0 值报告）；ERROR 记录丢弃/读取失败；批次级错误在控制台与日志同时出现。
4. 日志中不得出现患者身份信息（本程序不读取请求表；文件名本身属于设备编号，按现状记录）。

## 9. 格式化与静态检查

- 行宽 **100**；`ruff check` / `ruff format` 配置 `target-version = "py313"`（暂无 ruff 依赖时，代码仍按 PEP 8 编写）。
- 文件编码 UTF-8；Python 源码换行 LF/CRLF 均可（仓库内 Python 文件当前为 CRLF）。
- 不在代码中使用绝对路径：所有路径来自 yaml 或相对定位（启动脚本使用 `Path(__file__).resolve()`）。

## 10. 版本与修订

1. 代码版本在 `__init__.py` 的 `__version__` 与各文件头保持一致；。
2. 每次交付修订必须更新：本 SPEC 变更记录、相关文件头"修订时间"、`README.md` 的版本说明。
3. 修订人写实际修改者；AI 辅助修改写 `DSH Assistant (lead)`。

## 11. 验收清单（提交前自检）

- [ ] 每个函数上方有中文整体注释；重要节点有逐行注释；
- [ ] 每个文件头包含路径/依赖/版权版本/修订人/修订时间；
- [ ] 所有输入文件只读；输出根与输入根不重叠的校验生效；
- [ ] 有效行 <5 的文件被丢弃且日志可查；
- [ ] 5 分钟文件直接保留；1 分钟 SPIKE/HOLD 均能归一化并写入日志；
- [ ] 输出 CSV 表头/时间/数值格式符合 SPEC；
- [ ] 输出目录与输入目录结构完全镜像；
- [ ] 每批一个日志文件，路径/来源/逐文件状态/汇总齐全；
- [ ] 启动脚本 preprocess_runner.py 在缺少 venv/依赖/配置时给出清晰中文提示。
