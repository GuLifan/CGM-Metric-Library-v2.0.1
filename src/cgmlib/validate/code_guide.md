# 合法性校验与 SQLite 索引生成块说明

> PATH: src/cgmlib/validate/code_guide.md
> VERSION: CGM Metric Library v2.0.1
> LAST UPDATED: 2026-12-12 LIFANGU

## 1. 范围

本块负责计算之前的输入准备：

```text
request list（request list CSV）
    → request list 结构/行级校验
    → 每个 CGM cleaned CSV 合法性检查
    → 合法 CSV 转 Parquet
    → 六列 SQLite 计算索引
    → validation_report.csv / QC / manifest
```

**匹配功能不纳入当前版本**。当前 request list 已通过 `file_relative_path` 直接指向
cleaned CGM CSV；未来更智能的匹配可能在 CML v2.0.2 加入，也可能不再开发。

## 2. 文件结构

| 文件 | 职责 |
|---|---|
| `config.py` | 读取/校验 `configs/validate.yaml`，派生输出目录 |
| `rules.py` | 状态码、严重级别、正则、默认阈值 |
| `models.py` | `RequestRow` / `CgmCheckResult` / `RowOutcome` |
| `request_list.py` | request list 读取、结构校验、逐行字段校验 |
| `data_check.py` | 单个 CGM cleaned CSV 检查（表头/5 分钟/空值/非法字符） |
| `convert.py` | CSV → Parquet（`timestamp[us]` + `double`，原子写） |
| `index.py` | 六列 SQLite 索引生成 |
| `report.py` | 校验报告、配置快照、QC 汇总、manifest |
| `pipeline.py` | 本块编排：request list → CGM → Parquet → SQLite |

## 3. 校验规则

### 3.1 request list 文件级

| 检查 | 级别 | 行为 |
|---|---|---|
| request list 文件不存在 | ERROR | 终止 |
| request list 不在 `data_root` 下 | WARNING | 继续 |
| 文件名不以 `RL_` 开头 | ERROR | 终止 |
| 文件名含中文 | WARNING | 继续 |
| 文件内容含中文 | WARNING | 继续 |
| 无法按配置编码解码 | ERROR | 终止 |
| 表头为空 | ERROR | 终止 |
| 第一列不是 `patient_id` | ERROR | 终止 |
| 缺少必需列 | WARNING | 相关行跳过 |
| 缺少泵列 | WARNING | 提醒；索引中泵字段留空 |
| 重复表头列 | WARNING | 继续 |

必需列：`patient_id`、`admission_time`、`discharge_time`、`file_relative_path`。
泵列：`pump_start_time`、`pump_end_time`（可选，值可为空）。

### 3.2 request list 行级

| 检查 | 级别 | 行为 |
|---|---|---|
| 空行 / 字段数不匹配 / 必需字段为空 | WARNING | 跳过该行 |
| `patient_id` 格式非法 | WARNING | 跳过该行 |
| 时间不可解析、入院晚于出院、泵开始晚于结束 | WARNING/ERROR | 入院/出院问题跳过该行；泵时间倒置时保留 CGM 记录、泵时间置空并记 ERROR |
| 控制字符 / 公式注入风险 | WARNING | 跳过该行 |
| `file_relative_path` 绝对路径、`..`、URL、非法字符、非 `.csv` | WARNING | 跳过该行 |
| 同一 `file_relative_path` 重复 | **ERROR** | 保留首行，跳过后续行 |
| 泵列存在但值非法 | WARNING | 跳过该行 |

时间统一归一化为 `YYYY-MM-DD HH:MM:SS`；只写日期的输入按 12:00:00 补齐。

> 泵时间倒置（`pump_start_time > pump_end_time`）时：**保留该 CGM 记录**，
> 将 `pump_start_time` / `pump_end_time` 置空，记 ERROR 并在报告中说明原因；
> 该记录仍会进入 Parquet 与 SQLite，计算时跳过泵相关窗口即可。

### 3.3 CGM CSV 文件级

- 文件必须存在、可读、`.csv`；
- 表头严格为 `timestamp,value`；
- 每行恰好两个非空字段；
- 时间严格为 `YYYY-MM-DD HH:MM:SS`，严格递增；
- 相邻时间间隔必须为 `cadence_seconds ± cadence_tolerance_seconds`（当前 300±3 秒）；
- 不允许空行、空值、控制字符、非 ASCII 字符；
- 有效行数不少于 `min_rows`（当前 5）。

**硬错误（丢弃）**：表头错误、空文件、时间格式错误、数值错误、非法字符、
空行/空值、字段数错误、有效行不足，以及 clean 5min 过满槽兜底
（`CG_OVERFULL_SLOT`，ERROR05 语义：任一 5min 槽 >5 个不同时间戳，
按首个时间戳起每 5 分钟分槽）。这类文件不转 Parquet、不进入 SQLite；
`CG_OVERFULL_SLOT` 按 ERROR 记录，其他硬错误按 WARNING 记录。

**软错误（报 ERROR 但保留）**：5 分钟间隔超出 ±3 秒（`CG_BAD_INTERVAL`）
或时间戳重复/回退（`CG_NON_MONOTONIC`）。这类文件照常转 Parquet、进入 SQLite；
原始行不修补、不去重，问题写入日志、`validation_report.csv` 与
`qc/soft_error_cgm/` 专门 QC，计算阶段按约定兜底。

## 4. 输出目录

```text
<data_root>/<output_root>/<request_list_stem>/
├── parquet/
│   └── *.parquet                     # 扁平结构，不再保留 batch01 / 数据源层级
├── index.sqlite
├── logs/
│   └── validate_<request_stem>_<YYYYMMDD_HHMMSS>.log
├── qc/
│   ├── qc_records.jsonl
│   ├── qc_summary.json
│   └── soft_error_cgm/
│       ├── soft_error_cgm_qc.jsonl
│       └── soft_error_cgm_summary.csv
└── reports/
    ├── validation_report.csv
    ├── manifest.json
    └── config_snapshot_<YYYYMMDD_HHMMSS>.yaml
```

`p_file_relative_path` 是相对 `data_root` 的 POSIX 路径，例如：

```text
02_requests/XJTUFH260331/_validated/RL_GLF2204_TEST/parquet/13519158718_HE5P803T_CLEANED.parquet
```

## 5. Parquet 与 SQLite

### 5.1 Parquet

- 包含合法 CGM 序列，以及报 ERROR 但保留的软错误序列；
- schema：`timestamp: timestamp[us]`、`value: double`；
- **扁平目录**：输出到 `parquet/<源文件 stem>.parquet`，不再镜像
  `01_database/XJTUFH260331/CGMOriginalDataAll_*/batch01`；
- 若未来出现同名源文件，自动追加 `patient_id`，再冲突时追加短 hash；
- 先写 `.tmp` 再原子替换；
- 通过 `pq.read_metadata` 校验行数。

### 5.2 SQLite

表 `cgm_index` **只包含六列**：

| 列 | 说明 |
|---|---|
| `patient_id` | 住院号/编号 |
| `admission_time` | 归一化入院时间 |
| `discharge_time` | 归一化出院时间 |
| `pump_start_time` | 归一化泵开始时间；可为空 |
| `pump_end_time` | 归一化泵结束时间；可为空 |
| `p_file_relative_path` | 相对 data_root 的 Parquet 路径 |

额外建立 `patient_id` 与 `p_file_relative_path` 索引；不添加业务列。

## 6. 运行

```powershell
cd "D:\LifanDataAgent\CGM-Metric-Library-v2.0.1\CML_v2.0.1_local"
python scripts/start_validate.py --config configs/validate.yaml
```

退出码：

- `0`：完成并生成索引（允许有 WARNING）；
- `2`：配置错误、request list 结构性致命错误、或没有任何可用记录。

## 7. QC 与日志

- `qc_records.jsonl`：`request_list` 结构事件、`request_row` 行结果、`cgm_file` 文件结果、`parquet` 转换结果、`fatal`；
- `qc/soft_error_cgm/soft_error_cgm_qc.jsonl`：软错误 CGM 专用逐文件 QC；
- `qc/soft_error_cgm/soft_error_cgm_summary.csv`：软错误 CGM 专用汇总；
- `qc_summary.json`：计数与耗时；
- `validation_report.csv`：一行一条 request 记录，含 request_status、cgm_status、severity、message；
- `manifest.json`：输入 hash、配置快照 hash、统计、索引 hash、schema 描述；
- 控制台与 `logs/` 同步输出；行级/文件级问题不中断整批。

## 8. 测试

```powershell
$env:PYTHONPATH = "src"
python -m unittest tests.unit.test_validate -v
```

测试覆盖：文件名前缀、首列、中文 warning、必需列缺失、重复路径、泵列缺失、
5 分钟间隔异常、表头错误、空值、Parquet 生成与 SQLite 六列结构。
