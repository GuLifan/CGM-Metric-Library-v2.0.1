# 预处理板块代码说明（code guide）

> PATH: src/cgmlib/preprocess/code_guide.md
> VERSION: CGM Metric Library v2.0.1
> LAST UPDATED: 2026-12-10 LIFANGU
> INTRODUCTION: 预处理板块的流程、判定条件、输出契约、日志/QC 与开发入口。

## 1. 板块职责

把不同来源的 CGM 导出文件统一成规范 5 分钟 CSV：

- 5 分钟文件：只统一表头/格式，不重采样；
- 1 分钟导出文件：识别探头真实的 5 分钟报告点，无损提取为 5 分钟序列；
- 空文件、有效行不足、全 0、无法识别格式/节奏的文件：丢弃并写日志与 QC；
- 原始文件只读；输出目录严格镜像输入目录结构。

## 2. 运行方式

```powershell
# 在仓库根目录
uv sync
python scripts/start_preprocess.py --config configs/preprocess.yaml
python scripts/start_preprocess.py --batch CGMOriginalDataAll_260331
python scripts/start_preprocess.py --dry-run
```

退出码：`0` 全部批次完成；`2` 配置/批次级错误。运行结束后查看：

- 输出：`CML_DATA_ROOT/01_database/<数据源>/<批次>/...*_CLEANED.csv`
- 任务目录：`CML_DATA_ROOT/01_database/_meta/preprocess_<时间戳>/`（logs/qc/manifest/checksums）

## 3. 处理流程（pipeline.run_preprocess）

1. **文件发现**（inventory.py）：递归扫描批次输入目录，只处理 `.xlsx/.xls/.csv`；忽略 `~$` 临时文件与历史 `*_CLEANED.csv`。
2. **读取与表头识别**（readers.py）：识别 `t/v`、`日期时间(时分秒)/血糖值`、空白双列、无表头；映射表/患者表等按非 CGM 文件跳过。
3. **解析时间/数值**（timebase.py）：统计有效行；时间或数值不可解析的行不计入有效行。
4. **丢弃判定**（pipeline.process_file）：有效行 < `valid_row_min` → 丢弃；整份文件无任何 >0 读数 → 丢弃。
5. **节奏判定**（cadence.py）：相邻时间差中位数约 300 秒为 5 分钟、约 60 秒为 1 分钟，其它丢弃。
6. **5 分钟直通**（normalize.build_five_minute_series）：不平均、不插值，只格式化输出。
7. **1 分钟归一化**（phase.py + normalize.build_one_minute_normalized）：
   - SPIKE：零值行占比 ≥ 0.5；HOLD：否则；
   - 报告相位 = 正读数（SPIKE）或变化行（HOLD）的行号 `i % 5` 众数，集中度必须 ≥ `phase_min_concentration`；
   - 报告行 = `i % 5 == 相位`；首尾裁剪；块内多值比例超阈值按 `multi_value_policy` 处理；
   - 时钟回退/跳变时按 `clock_policy` 重建名义时间轴（第一个报告时刻 + k×300 秒）。
8. **写出 CSV**（writer.py）：表头固定 `timestamp,value`；时间 `YYYY-MM-DD HH:MM:SS`；数值 1 位小数（0 写 `0.0`）；先写临时文件再原子替换。
9. **日志/QC/manifest**（pipeline.run_batch + scripts/start_preprocess.py）：每批一个日志；逐文件 QC 记录写 `qc/qc_records.jsonl`；任务结束写 `qc_summary.json`、`manifest.json`、`checksums.sha256`。

## 4. 文件级状态码

| 状态码 | 含义 |
|---|---|
| `5MIN_KEPT` | 5 分钟文件直接保留 |
| `1MIN_SPIKE_NORMALIZED` | 1 分钟 SPIKE 归一化 |
| `1MIN_HOLD_NORMALIZED` | 1 分钟 HOLD 归一化 |
| `SKIPPED_NON_CGM` | 非 CGM 文件（映射表等）跳过 |
| `DISCARDED_TOO_FEW_VALID_ROWS` | 有效行 < 下限 |
| `DISCARDED_EMPTY` | 空文件/只有表头 |
| `DISCARDED_UNKNOWN_HEADER` | 表头无法识别 |
| `DISCARDED_READ_ERROR` | 文件读取失败 |
| `DISCARDED_CADENCE_OTHER` | 节奏既非 5 分钟也非 1 分钟 |
| `DISCARDED_ALL_ZERO_GLUCOSE` | 整份文件没有任何 >0 读数 |
| `DISCARDED_NO_VALID_GLUCOSE` | 无任何可解析血糖值 |
| `DISCARDED_PHASE_AMBIGUOUS` | 报告相位集中度不足 |
| `DISCARDED_MULTI_VALUE_BLOCKS` | 多值块比例超阈值且策略为 discard |
| `DISCARDED_UNEXPECTED_ERROR` | 未预期异常 |

## 5. 配置项（configs/preprocess.yaml）

| 键 | 默认 | 说明 |
|---|---|---|
| `data_root` | 本地数据根 | 允许绝对路径或 `${CML_DATA_ROOT}` |
| `input_root` / `output_root` | `00_original` / `01_database` | 相对数据根 |
| `batches[].subdir` | = name | 输入子目录 |
| `batches[].output_subdir` | = subdir | 输出子目录（建议 `<数据源>/batch01`） |
| `valid_row_min` | 5 | 有效行下限 |
| `output_header` | `[timestamp, value]` | 固定输出表头 |
| `value_decimals` | 1 | 输出小数位 |
| `phase_min_concentration` | 0.95 | 相位集中度下限 |
| `multi_value_max_ratio` | 0.01 | 多值块比例上限 |
| `multi_value_policy` | discard | discard / keep |
| `clock_policy` | reconstruct | reconstruct / keep_raw |
| `max_workers` | 5（0=自动） | 并行进程数 |
| `log_level` | INFO | 日志级别 |

## 6. 输出与任务目录契约

```text
01_database/
├── _meta/preprocess_<时间戳>/
│   ├── configs/preprocess.yaml
│   ├── logs/<批次名>.log
│   ├── qc/qc_records.jsonl
│   ├── qc/qc_summary.json
│   ├── manifest.json
│   └── checksums.sha256
└── <数据源>/<批次>/...<原文件名>_CLEANED.csv
```

输出 CSV 表头 `timestamp,value`；文件名为原文件名（`-` 替换为 `_`）+ `_CLEANED.csv`；目录镜像输入。

## 7. 代码结构

| 文件 | 职责 |
|---|---|
| `pipeline.py` | 单文件处理 + 批次编排（对外入口 `run_preprocess`） |
| `inventory.py` | 文件发现、忽略规则、输出路径映射 |
| `readers.py` | 文件读取与表头识别 |
| `timebase.py` | 时间/数值解析、格式化、时钟异常检测 |
| `cadence.py` | 采样节奏判定 |
| `phase.py` | SPIKE/HOLD 风格与报告相位 |
| `normalize.py` | 5 分钟直通、1 分钟归一化、名义时间轴 |
| `writer.py` | CSV 原子写出 |
| `config.py` / `constants.py` / `models.py` | 配置、常量状态码、数据模型 |

对外 API：

```python
# 运行预处理板块（job 为任务目录，qc 为 QC 收集器），返回各批次汇总
from cgmlib.preprocess.pipeline import run_preprocess
summaries = run_preprocess(config, job, qc)
```

## 8. 扩展指引

- 新增数据批次：在 `configs/preprocess.yaml` 的 `batches` 增加条目（输入/输出子目录、来源说明）；
- 新增文件格式/表头：改 `readers.py` 与 `constants.py` 的表头别名；
- 新增状态码：先在 `constants.py` 定义并加入对应集合，再在 `process_file` 抛出，最后更新本说明；
- 修改阈值：优先改 yaml，默认值在 `constants.py`；同步更新本说明与测试。
