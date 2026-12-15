# 错误码与警告说明书

> PATH: docs/08_error_and_warning_manual.md
> VERSION: CGM Metric Library v2.0.1（2026-12-15）
> 适用：预处理、合法性校验、后续计算与交付。按“阶段 → 代码 → 含义 → 怎么办”查阅。

## 0. 先看这里

### 0.1 级别

| 级别 | 含义 | 你要做什么 |
|---|---|---|
| `INFO` | 正常信息 | 不用处理 |
| `WARNING` | 已跳过/已提示，流程继续 | 确认是否预期；若是数据问题，修源文件后重跑 |
| `ERROR` | 数据/文件/结构错误，流程按规则继续或停止 | 查 `message` 与对应报告；部分 ERROR 是“保留型”，见下 |
| 致命（fatal） | 配置/结构/无可用记录等，批次停止 | 修配置/请求表；当前 preprocess、validate 退出码为 2 |

**保留型 ERROR（重点）**：
- CGM 软错误（`CG_BAD_INTERVAL`、`CG_NON_MONOTONIC`）：报 `ERROR`，但文件仍转 Parquet、仍进索引；写专门 QC；计算阶段兜底。
- 泵时间倒置（`RL_ROW_PUMP_TIME_ORDER_BLANKED`）：报 `ERROR`，但该行仍保留、CGM 正常校验/入索引；泵时间置空，计算时跳过泵窗口。
- 这两类 ERROR 不会让 validate 退出码变成 2；看 `severity` 和 `message`，不要只看“有 ERROR”。

### 0.2 流程与产物

```text
preprocess → validate → compute → export/delivery
```

| 阶段 | 入口 | 主要输出 | 当前状态 |
|---|---|---|---|
| 预处理 | `scripts/start_preprocess.py` | `01_database/<batch>/*_CLEANED.csv`、任务目录 `logs/`、`qc/`、`manifest.json` | 已实现 |
| 合法性校验 | `scripts/start_validate.py` | `parquet/*.parquet`、`index.sqlite`、`reports/validation_report.csv`、`qc/`、`logs/`、`manifest.json` | 已实现 |
| 计算 | `scripts/start_compute.py`（占位） | 18 个静态窗口、Daily 窗口、指标/事件/QC | window 已实现；指标/事件/QC/主流程待实现 |
| 交付 | 待接入 | 结果表、`manifest`、交付校验 | 待实现（CML2.0.0 基线见 §4） |

### 0.3 先找日志/报告

- 预处理：`<data_root>/01_database/_meta/preprocess_<时间戳>/logs/`、`qc/qc_records.jsonl`、`manifest.json`、`checksums.sha256`。
- 校验：`<data_root>/02_requests/_validated/<RL_名>/` 下 `reports/validation_report.csv`、`reports/manifest.json`、`qc/qc_records.jsonl`、`qc/soft_error_cgm/`、`logs/validate_*.log`。
- 计算/交付（接入后）：`logs/patient_status.csv`、`qc_and_coverage/`、`manifest.json`、`run_state.json`、`audit/`。

---

## 1. 预处理阶段（preprocess）

**看哪里**：任务目录日志、`qc_records.jsonl`、`manifest.json`、控制台。
**退出码**：0 成功（允许有丢弃/跳过）；2 配置错误或批次级失败。

### 1.1 文件级状态码

| 状态码 | 级别 | 含义 | 常见原因 | 怎么办 |
|---|---|---|---|---|
| `5MIN_KEPT` | INFO | 5 分钟文件，原样保留 | 正常 5 分钟导出 | 不用处理 |
| `1MIN_SPIKE_NORMALIZED` | INFO | 1 分钟 SPIKE 导出，按报告相位归一到 5 分钟 | 正常 1 分钟导出 | 看输出行数是否符合预期 |
| `1MIN_HOLD_NORMALIZED` | INFO | 1 分钟 HOLD 导出，归一为 5 分钟 | 正常 1 分钟导出 | 同上 |
| `SKIPPED_NON_CGM` | WARNING | 非 CGM 文件（映射表/患者表等）跳过 | 目录里混入辅助文件 | 通常忽略；若误判，检查表头 |
| `DISCARDED_TOO_FEW_VALID_ROWS` | WARNING | 有效行数低于 `valid_row_min`，丢弃 | 文件过短/大量无效行 | 查源文件或放宽 `valid_row_min` |
| `DISCARDED_CADENCE_OTHER` | WARNING | 无法识别 5 分钟/1 分钟节奏，丢弃 | 非标准导出、间隔异常 | 查导出设置/时间列 |
| `DISCARDED_ALL_ZERO_GLUCOSE` | WARNING | 全文件无正读数（全 0/负值/不可解析） | 设备在线但无有效读数 | 查设备/导出，重新采集 |
| `DISCARDED_NO_VALID_GLUCOSE` | WARNING | 无任何可解析血糖值 | 数值列错/为空/格式坏 | 查表头与数值列 |
| `DISCARDED_PHASE_AMBIGUOUS` | WARNING | 1 分钟文件报告相位集中度不足 | 不是标准 1 分钟导出/缺行 | 查源文件；确认是否真 1 分钟 |
| `DISCARDED_MULTI_VALUE_BLOCKS` | WARNING | 多值块比例超阈值，按 `multi_value_policy=discard` 丢弃 | 实际是 1 分钟数据/相位误判 | 确认数据源；必要时改 `keep` 并复核 |
| `DISCARDED_EMPTY` | ERROR | 空文件/只有表头 | 导出失败/选错文件 | 重新导出 |
| `DISCARDED_UNKNOWN_HEADER` | ERROR | 表头无法识别 | 列名不在别名表 | 检查时间/数值列名 |
| `DISCARDED_READ_ERROR` | ERROR | 读取失败/编码无法识别/不支持扩展名/文件损坏 | 文件损坏、编码异常 | 用 Excel/CSV 重新导出为 UTF-8/GB18030 |
| `DISCARDED_UNEXPECTED_ERROR` | ERROR | 未预期异常 | 程序/文件异常 | 看日志；保留原文件并反馈 |

**提示信息（不是独立状态码）**：
- `多值块=N`：`multi_value_policy=keep` 时保留文件并提示；建议复核。
- `时钟跳变=N 处，已名义重建` / `时间异常=N 处（未重建，保留原始时间戳）`：由 `clock_policy=reconstruct/keep_raw` 决定；核对时间轴是否符合项目要求。
- `裁剪首/尾=...`：1 分钟归一化时裁掉的预热/残缺行数。
- `该批次目录下没有可处理的 CGM 文件`（WARNING）：批次输入目录为空或路径错；查 `batches.subdir`。

**配置错误**：`[配置错误] ...`（退出码 2）；按提示修 `configs/preprocess.yaml` 后重跑。

---

## 2. 合法性校验阶段（validate）

**看哪里**：`reports/validation_report.csv`（每行一条 request）、`qc/qc_records.jsonl`、`qc/soft_error_cgm/`、`logs/validate_*.log`。
**报告字段**：`request_status`=请求行校验状态；`cgm_status`=CGM 文件检查状态（未检查则空）；`severity`=最终级别；`message`=原因；`p_file_relative_path`=已写出 Parquet 路径（未写出为空）。
**退出码**：0 成功（允许 WARNING / 保留型 ERROR）；2 配置/结构致命错误、无可用记录、报告写出失败。

### 2.1 request list 文件级/结构性状态（`RL_*`）

| 状态码 | 级别/结果 | 含义 | 怎么办 |
|---|---|---|---|
| `RL_FILE_NOT_FOUND` | 致命 ERROR，退出 2 | request list 不存在/读取失败 | 查路径/权限 |
| `RL_FILE_NOT_CSV` | WARNING，继续 | 扩展名不是 `.csv` | 改为 `.csv` |
| `RL_PATH_OUTSIDE_DATA_ROOT` | WARNING，继续 | request list 在 `data_root` 外 | 建议移入 `data_root` 或确认允许 |
| `RL_FILENAME_PREFIX_INVALID` | 致命 ERROR，退出 2 | 文件名不以 `RL_` 开头 | 改名或改 `request_list.filename_prefix` |
| `RL_FILENAME_CHINESE` | WARNING，继续 | 文件名含中文 | 建议改英文/数字文件名 |
| `RL_CONTENT_CHINESE` | WARNING，继续 | 文件内容含中文 | 若为备注列可保留；否则检查编码/内容 |
| `RL_ENCODING_INVALID` | 致命 ERROR，退出 2 | 无法用允许编码解码 | 转 UTF-8/GB18030 后重试 |
| `RL_HEADER_EMPTY` | 致命 ERROR，退出 2 | 空文件/无表头 | 补表头与数据 |
| `RL_HEADER_FIRST_COLUMN` | 致命 ERROR，退出 2 | 第一列不是 `patient_id` | 调整列顺序 |
| `RL_REQUIRED_COLUMNS_MISSING` | WARNING，相关行跳过 | 缺少必需列 | 补 `patient_id`、`admission_time`、`discharge_time`、`file_relative_path` |
| `RL_PUMP_COLUMNS_MISSING` | WARNING，继续 | 缺泵列；泵相关窗口无法计算 | 如需泵指标，补 `pump_start_time`、`pump_end_time`（值可为空） |
| `RL_HEADER_DUPLICATE` | WARNING，继续 | 表头有重复列 | 去重；重复列按后者覆盖易出错 |

### 2.2 request 行级状态（`RL_ROW_*`）

| 状态码 | 级别/结果 | 含义 | 怎么办 |
|---|---|---|---|
| `RL_ROW_USABLE` | INFO，保留 | 行校验通过 | 进入 CGM 检查 |
| `RL_ROW_BLANK` | WARNING，跳过 | 空行 | 删除空行 |
| `RL_ROW_TOO_FEW_FIELDS` | 保留（当前不产生） | 行字段少于表头 | 当前缺字段走 `RL_ROW_MISSING_FIELD` |
| `RL_ROW_TOO_MANY_FIELDS` | WARNING，跳过 | 行字段多于表头 | 检查逗号/引号/备注列 |
| `RL_ROW_MISSING_FIELD` | WARNING，跳过 | 必需字段为空 | 补全必填项 |
| `RL_ROW_INVALID_PATIENT_ID` | WARNING，跳过 | `patient_id` 不符合格式（字母/数字开头，允许 `._-`） | 修正编号 |
| `RL_ROW_ILLEGAL_CHAR` | WARNING，跳过 | 字段含控制字符 | 清理源表 |
| `RL_ROW_INJECTION_RISK` | WARNING，跳过 | 字段以 `= + - @` 开头（公式注入） | 删除前置字符或改为文本 |
| `RL_ROW_INVALID_TIME` | WARNING，跳过 | admission/discharge/pump 时间无法解析 | 用 `YYYY-MM-DD HH:MM[:SS]` 或 `/` 格式 |
| `RL_ROW_TIME_ORDER` | WARNING，跳过 | admission 晚于 discharge | 核对并修正 |
| `RL_ROW_PUMP_TIME_ORDER_BLANKED` | **ERROR，保留** | 泵开始晚于泵停止（严格 `>`）；泵时间置空、CGM 保留 | 核对泵时间；计算时泵窗口跳过，其他指标正常 |
| `RL_ROW_INVALID_PATH` | WARNING，跳过 | 路径为空/绝对/`..`/URL/非法字符/非 `.csv`/越出 `data_root` | 用相对 `data_root` 的 `.csv` 路径 |
| `RL_ROW_DUPLICATE_FILE_PATH` | ERROR，跳过 | 同一 `file_relative_path` 重复；保留首行 | 去重；保留首行或删重复行 |

> 泵开始=泵停止：validate 不报倒置；计算/window 以 `start>=end` 视为无效并跳过泵窗口。  
> 时间补全：只写日期的时间统一补 `12:00:00`（入出院、泵开始、泵停止）；计算锚点直接使用索引归一化值。

### 2.3 CGM 文件级状态（`CG_*`）

先看 `severity` 与 `message`：硬错误文件跳过（不写 Parquet、不入索引）；软错误保留。

| 状态码 | 级别/结果 | 含义 | 怎么办 |
|---|---|---|---|
| `CG_OK` | INFO，有效 | 合法 5 分钟序列 | 已写 Parquet/索引 |
| `CG_FILE_NOT_FOUND` | WARNING，跳过 | 文件不存在 | 查 `file_relative_path` |
| `CG_READ_ERROR` | ERROR，跳过 | 检查文件时异常 | 看日志/文件权限 |
| `CG_ENCODING_INVALID` | WARNING，跳过 | 编码无法识别 | 重新导出 UTF-8/GB18030 |
| `CG_EMPTY` | WARNING，跳过 | 空文件 | 重新导出 |
| `CG_HEADER_INVALID` | WARNING，跳过 | 非 `.csv`，或表头不是 `timestamp,value` | 修正表头/扩展名 |
| `CG_TOO_FEW_ROWS` | WARNING，跳过 | 有效行少于 `min_rows`（默认 5） | 检查文件完整性 |
| `CG_ROW_FIELD_COUNT` | WARNING，跳过 | 行字段数≠2 | 清理逗号/空行/多余列 |
| `CG_BLANK_LINE` | WARNING，跳过 | 存在空行 | 删除空行 |
| `CG_EMPTY_VALUE` | WARNING，跳过 | 空时间/空值 | 补值或删行 |
| `CG_TIMESTAMP_INVALID` | WARNING，跳过 | 时间格式错误或非法日期 | 导出为 `YYYY-MM-DD HH:MM:SS` |
| `CG_VALUE_INVALID` | WARNING，跳过 | 数值格式错误/非有限值 | 修数值列 |
| `CG_ILLEGAL_CHAR` | WARNING，跳过 | 非法字符（非 ASCII/控制字符） | 重新导出干净 CSV |
| `CG_NON_MONOTONIC` | **ERROR（软错）保留** | 时间戳非严格递增 | 保留并写 `soft_error_cgm`；计算按软错误兜底；核对源设备时钟 |
| `CG_BAD_INTERVAL` | **ERROR（软错）保留** | 相邻间隔不在 `300±3s` | 同上；计算按软错误兜底 |
| `CG_OVERFULL_SLOT` | **ERROR，跳过（ERROR05 兜底）** | cleaned 5min 中任一 5min 槽 >5 个不同时间戳（1min 过满槽兜底） | 查设备时钟/导出；该文件不写 Parquet、不入索引，其他患者继续 |
| `CG_CONVERT_FAILED` | 保留（当前不产生） | 转换失败 | 当前写 Parquet 失败走 `PARQUET_WRITE_FAILED` |

> 硬错误一般按 WARNING 记录；`CG_OVERFULL_SLOT`（ERROR05 兜底）按 ERROR 记录，文件跳过、批次继续。  
> 软错误：只要无硬错误且有效行足够，文件仍写 Parquet、入索引；状态写入 `validation_report.csv` 的 `cgm_status`，并写 `qc/soft_error_cgm/soft_error_cgm_qc.jsonl`、`_summary.csv`。软错误是 **ERROR 级别但保留**，validate 仍退出 0。若硬错误同时存在，状态按硬错误处理，软错误计数仍保留在 QC。

### 2.4 其他校验状态

| 状态码 | 级别/结果 | 含义 | 怎么办 |
|---|---|---|---|
| `PARQUET_WRITE_FAILED` | ERROR，跳过 | Parquet 写出/行数校验失败 | 查磁盘空间/权限/Parquet 依赖；重跑 |
| `PARQUET_OK` | INFO（仅 `qc_records`） | Parquet 正常写出 | 不用处理 |
| `PARQUET_OK_SOFT_ERROR` | INFO（仅 `qc_records`） | 软错误文件已保留写出 | 查软错误专用 QC；计算兜底 |
| `NO_USABLE_ROWS` | 致命 ERROR，退出 2 | 无任何可用记录，未生成索引 | 看 `validation_report.csv` 逐行原因，修正后重跑 |
| `CGMLIB_ERROR` | 致命 ERROR，退出 2 | 业务异常（如配置） | 看日志/错误消息 |
| `UNEXPECTED_ERROR` | 致命 ERROR，退出 2 | 未预期异常 | 保留日志并反馈 |
| `fatal=true`（`qc_records` 的 `fatal` 记录） | 致命 | 上述致命错误的结构化记录（`status` 为对应状态码） | 同对应状态码 |

**常见现象**：
- “校验完成但有 ERROR，索引仍生成”：先确认是否软错误/泵倒置保留；看 `cgm_status`、`request_status`。
- “索引未生成”：看是否 `NO_USABLE_ROWS`；逐行看 `validation_report.csv`，通常有效行被跳过/全部 CGM 硬错误。
- 校验退出码 0 但 `warnings/errors > 0`：正常；只有致命错误才退出 2。

---

## 3. 计算阶段（compute）

**当前状态**：`scripts/start_compute.py` 与 `compute/pipeline.py` 仍是占位；`compute/window` 已实现（静态 18 窗口、Daily 窗口族、锚点/切片）；事件/指标/QC/交付尚未接入。以下分为“当前 window 可能看到”与“CML2.0.0 计算基线（待接入）”。

### 3.1 当前 window 错误/跳过

| 类型 | 代码/消息 | 级别/结果 | 含义 | 怎么办 |
|---|---|---|---|---|
| 配置 | `ConfigError`（窗口配置） | 致命；启动失败 | `windows`/`daily_windows` 缺失、未知字段、模式/偏移非法、ID 重复等 | 按 `configs/compute.yaml` 规则修配置 |
| 数据 | `WindowDataError`：`SQLite 索引不存在/读取失败` | 错误 | SQLite 路径/损坏 | 确认 validate 已生成 `index.sqlite`；检查路径 |
| 数据 | `WindowDataError`：锚点为空/时间非法、`admission_time` 晚于 `discharge_time` | 错误 | 索引六列时间不可用 | 修索引/请求后重新 validate |
| 数据 | `WindowDataError`：无有效正血糖读数 | 错误 | CGM 全为 0/负/无正读数 | 该例无法构造 CGM 锚点；检查清洗数据 |
| 数据 | `WindowDataError`：Parquet 路径越界/不存在/读取失败/列不符/空/有空值/长度不一致 | 错误 | Parquet 缺失/损坏/格式错 | 重新 validate；确认列 `timestamp,value` |
| 跳过 | `skip_reason=MISSING_PUMP`（INFO） | 跳过泵窗口 | 泵开始或停止缺失；`PUMP` 整段跳过；`PUMP_D1/D3` 缺泵开始才跳过 | 正常情况；如需泵指标补泵时间 |
| 跳过 | `skip_reason=INVALID_PUMP_RANGE`（INFO） | 跳过泵窗口 | 泵开始≥泵停止 | 修泵时间；其他窗口继续 |
| 配置 | `PUMP_START_RANGE`/`CGM_DAILY` 等非法 | 配置错误 | 偏移/天数/锚点不合法 | 修 `compute.yaml` |

> 泵缺失/逆序只记 INFO，不产生 WARNING/ERROR；不做覆盖判断；空窗口是 `n_points=0`，不是错误。

### 3.2 CML2.0.0 计算/交付错误码（待接入）

以下为 CML2.0.0 生产基线；`compute` 主流程接入后按此执行，当前 v2.0.1 尚未产生。用户可在 `logs/patient_status.csv`、`manifest.json`、`run_state.json` 看到。

| 错误码 | 级别/结果 | 含义 | 怎么办 |
|---|---|---|---|
| `ERROR01` | 患者错误，继续 | 原始 CGM 文件未找到 | 查来源路径/文件名 |
| `ERROR02` | 批次或患者 | 身份/来源不唯一：`analysis_id` 空/重复、来源批次非唯一、设备文件名非法/多候选等 | 去重、补 `analysis_id`、确认来源唯一 |
| `ERROR03` | 批次或文件 | 请求/配置/结构错误、空文件/表头/列/run_id 非法等 | 修请求/配置；batch 错误会停批 |
| `ERROR04` | 患者错误，继续 | 时间/锚点无法解析、出院≤入院、全部时间失败等 | 修时间格式/时区/顺序 |
| `ERROR05` | 患者错误，继续 | 单位/频率/来源不支持、cleaned 来源、1 分钟过满槽等；过满槽兜底当前在 validate 以 `CG_OVERFULL_SLOT` 检测 | 检查来源配置/设备导出；不要用 `_cleaned` 作为来源 |
| `ERROR06` | 文件错误，停止该文件 | 未确认设备状态码、未知非数值读数 | 查设备状态列/数值 |
| `ERROR14` | 文件错误，继续 | 清洗后无有效正血糖 | 查源文件；原始 evidence 已导出 |
| `ERROR99` | 患者错误，继续；异常中止 | 其他已捕获/未分类异常 | 看日志/堆栈；必要时反馈 |

**warning_codes（旧 batch，`|` 分隔）**

| 代码 | 含义 | 怎么办 |
|---|---|---|
| `CGM_START_AT_OR_AFTER_DISCHARGE` | CGM 首个有效读数≥出院；住院窗无数据但其他窗口可算 | 确认记录起点；住院指标按覆盖判 NA |
| `PUMP_STOP_NOT_AFTER_START` | 泵停止≤开始；只空泵特征，其他继续 | 核对泵时间；泵相关指标为 NA |
| `COVERAGE_BELOW_THRESHOLD` | 任一窗口覆盖不足 | 查 `Window_Quality`/覆盖原因；正式值为 NA 属正常语义 |

**患者/批次状态**：

| 状态 | 含义 | 怎么办 |
|---|---|---|
| `computation_status=COMPUTED` | 该患者计算完成 | 看 `patient_status`；仍是研究性输出 |
| `computation_status=DATA_ERROR` | 数据错误（`patient_status=ERROR`） | 看 `error_code`/`error_message` |
| `patient_status=PARTIAL_RULE_GATED` | 研究性输出，仍有未验收规则（MAGE） | 正常；不要当作正式发布 |
| `pending_rule_gates=["MAGE_REFERENCE_VALIDATION"]` | MAGE 参考验收未完成 | 正式 MAGE 保持 NA；CLI 需 `--accept-partial` |
| `run_state=RUNNING` | 运行中 | 等结束 |
| `run_state=COMPLETED_RESEARCH` | 研究性完成 | 看 `formal_release` 与 gate |
| `run_state=ABORTED` | 异常中止 | 看 `logs/batch_error.log` 与状态；修复后新 run_id 重跑 |
| `run_state=PARTIAL_WITH_PATIENT_ERRORS` | 部分患者数据错误，其余完成 | 看 `patient_status.csv` 逐例原因 |
| `run_state=PARTIAL_RULE_GATED` | 部分完成/规则闸门 | 看 gate 与状态；研究性输出 |
| `run_state=ALL_PATIENTS_FAILED` | 全部患者失败 | 看逐例错误；CLI 返回 1 |
| `formal_release=false` | 非正式发布 | 不用于正式结论；按 gate/审批处理 |

**退出码（CML2.0.0 CLI）**：0 成功/研究性完成；1 `ALL_PATIENTS_FAILED`；2 参数/批次/配置错误。
**`--accept-partial`**：MAGE 未验收时运行研究性批次必须显式接受；不是“验收通过”。

---

## 4. 交付阶段（export / delivery）

**当前状态**：交付/导出模块为占位；以下为 CML2.0.0 基线，接入后适用。

### 4.1 交付校验与重排/归档

| 现象/错误 | 含义 | 怎么办 |
|---|---|---|
| 交付校验失败（哈希/字段/行数/数量/`global_min`/事件/条件/TIR 分区等） | 结果与 manifest 或合同不一致 | 不要发布；看失败的具体资产/窗口；重新计算或修导出 |
| `ABORTED` | 批次异常中止 | 看日志；保留原批次，用新 run_id 重跑 |
| `PARTIAL_WITH_PATIENT_ERRORS` / `ALL_PATIENTS_FAILED` | 部分/全部患者失败 | 看 `patient_status.csv`；修复后新 run_id |
| `pending_rule_gates` 非空且 `formal_release=true` | 未验收项未关闭却声称正式发布 | 拒绝发布；保持研究性输出 |
| relayout 哈希不一致 | 源计算证据/请求/配置被改动 | 不得重排；保留原批次，重新核验 |
| archive 还原哈希/分片/路径错误 | 压缩归档损坏或越界 | 用原 ZIP/原表重新还原；不要手工拼接 |
| `COMPARISON_ONLY_REQUIRES_REVIEW` / `REQUEST_PREPARED_NOT_METRIC_RESULT` / `SYNTHETIC_PARTIAL` | 工具/研究性产物，非正式结果 | 不得混入正式交付批次 |

### 4.2 交付文件自查顺序

1. `manifest.json` / `manifest.sha256`：状态、患者数、资产哈希、gate；
2. `logs/patient_status.csv`：逐例 `error_code`/`warning_codes`；
3. `Window_Quality` / 覆盖：是否覆盖不足导致 NA（不是错误）；
4. 事件明细与计数是否一致、条件阈值成员是否一致；
5. 每个 Mode/daily sheet 的 `global_min` 与 TIR/TNL 分区；
6. 运行 `tools/validate_outputs.py` / `validate_delivery.py`。

---

## 5. 快速排查表

| 看到的现象 | 先看哪里 | 常见原因 |
|---|---|---|
| 预处理输出文件少于输入 | preprocess 日志 / `qc_records.jsonl` | 非 CGM 跳过、行数不足、节奏/相位/全 0 |
| 预处理全批为空 | 日志 | 输入目录错、批次 subdir 不存在、无 CGM 文件 |
| validate 索引未生成 | `validation_report.csv`、`logs/` | 无可用行、请求表结构错误、全部 CGM 硬错误 |
| 某行无 `p_file_relative_path` | `validation_report.csv` 的 `request_status`/`cgm_status` | 请求行被跳过或 CGM 硬错误 |
| 有 ERROR 但仍有 Parquet | `cgm_status`、`severity` | 软错误保留或泵倒置保留（正常） |
| 有 WARNING 的 `RL_*` | `validation_report.csv` | 中文/缺列/请求清单在 `data_root` 外；多为提示 |
| 泵指标为空 | `pump_qc_reason`、`patient_status` | 泵逆序/缺失；只影响泵窗口 |
| 覆盖不足/指标 NA | `Window_Quality`、覆盖原因 | 覆盖 <70%、无数据日、部分日夜；不是程序错误 |
| 计算无结果/报错 | 索引/Parquet/window 日志 | 索引缺失、Parquet 损坏、无有效正血糖、配置错误 |

---

## 6. 维护约定

- 当前阶段代码来源：
  - 预处理：`src/cgmlib/preprocess/constants.py`（状态码）、`pipeline.py`（日志级别/流程）；
  - 校验：`src/cgmlib/validate/rules.py`（`RL_*`/`CG_*`/严重级别）、`request_list.py`、`data_check.py`、`pipeline.py`；
  - window：`src/cgmlib/compute/window/{anchors,planner,spec}.py`（异常/配置/跳过原因）；
  - CML2.0.0 计算/交付：见 `07_qc_inventory.md` §2、§3。
- 新增/改名错误码或调整严重级别时，同步更新本说明书、`07_qc_inventory.md` 与相关测试。
- 未产生但已定义的保留码：`RL_ROW_TOO_FEW_FIELDS`、`CG_CONVERT_FAILED`；若后续启用，在此补充。
- 本说明书只解释错误/警告；指标公式见 `06_metric_inventory.md`，QC 规则见 `07_qc_inventory.md`。
