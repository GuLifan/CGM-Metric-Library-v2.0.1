# 代码规范（Coding Standard）

> PATH: docs/01_coding_standard.md
> VERSION: CGM Metric Library v2.0.1
> LAST UPDATED: 2026-12-10 LIFANGU
> INTRODUCTION: 项目统一的代码、注释、目录与测试规范。

## 1. 语言与运行环境

- Python 3.13（项目根 `.python-version` 锁定；依赖见 `pyproject.toml` / `uv.lock`）。
- 依赖安装：`uv sync`；新增依赖必须同时提交 `pyproject.toml` 与 `uv.lock`。
- 只使用长期维护、wheel 覆盖完善的依赖；不引入 pandas/numpy 等非必要重依赖。

## 2. 目录与板块边界

- 代码统一放在 `src/cgmlib/`；三个业务板块：`preprocess/`、`validate_match/`、`compute/`。
- `core/` 是三个板块共用的横切能力（配置、日志、QC、任务目录、哈希、IO、错误）。
- **板块之间不得互相 import**；跨板块数据通过文件（manifest、匹配清单）传递，由 `scripts/start_*.py` 编排。
- 板块内部可以自由使用相对导入；板块只能依赖 `core`。

## 3. 文件头规范（所有文件必须包含）

Python 文件：

```python
# -*- coding: utf-8 -*-

# PATH: src/cgmlib/<板块>/<模块>.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-10 LIFANGU
# INTRODUCTION: <一句话职责>

"""
    <缩进的模块说明；必要时写依赖与关键约定>
"""
```

- 其他文件按类型使用对应注释符（YAML/Python/TOML 用 `#`，Markdown 用 `<!-- -->`，JSON 用 `$comment` 键）；
- `PATH` 必须与文件真实位置一致；修改文件必须更新 `LAST UPDATED`。

## 4. 注释与命名

1. 全部注释使用中文；变量名/函数名/类名用英文，`snake_case` / `PascalCase` / `UPPER_SNAKE_CASE`。
2. **函数整体注释必须写在 `def` 的上一行**（紧邻），说明用途、输入输出与失败行为。
3. 关键分支必须逐行注释"为什么"：表头识别、相位判定、全 0 检查、丢弃判定、时钟重建、路径拼接、格式转换。
4. 禁止无意义注释；禁止裸 `except:`；禁止吞异常不记录。
5. 公开函数必须写类型注解；跨模块数据尽量使用 `dataclass(frozen=True)`。

## 5. 配置规范

- 只有三份块级配置：`configs/preprocess.yaml`、`configs/validate_match.yaml`、`configs/compute.yaml`；
- 配置中路径优先使用相对 `data_root` 的相对目录；`data_root` 是唯一允许写绝对路径的项（也可用 `${CML_DATA_ROOT}`）；
- 读取配置统一走 `core/config.py` 的校验工具；配置默认值集中在各板块 `constants.py`。

## 6. 日志与 QC

- 日志统一通过 `core/logging.py` 创建（文件 + 控制台双输出），日志文件写在任务目录 `logs/`；
- QC 统一通过 `core/quality.py` 的 `QcCollector.emit(stage, record)` 上报，任务结束写 `qc/`；
- 板块/阶段不得自行另建日志目录或 QC 目录；不得写其他板块的目录。

## 7. 数据与安全

- 仓库内**不得提交任何患者数据**：禁止 xlsx/csv 等原始或清洗数据、日志、结果、request list；
- 数据根在仓库外，由 `configs/*.yaml` 的 `data_root` 指定；示例/测试数据必须为合成数据；
- 交付物必须带 `manifest.json` 与 `checksums.sha256`，便于校验是否被篡改。

## 8. 测试规范

- 使用标准库 `unittest`，测试放在 `tests/`：`unit/`、`integration/`、`contracts/`、`fixtures/`；
- 测试数据一律合成，不读取真实患者数据；测试结束清理临时目录；
- 板块合并前至少跑通 `python -m unittest discover -s tests -p "test_*.py"`。
