# 03 工作流

> PATH: docs/03_workflow.md
> VERSION: CGM Metric Library v2.0.1
> LAST UPDATED: 2026-12-12 LIFANGU

## 正常流程

```text
原始导出（00_original）
    → preprocess（01_database 下 cleaned CSV）
    → validate（request list 合法性校验 → Parquet → SQLite 索引）
    → compute（下一步：时间窗口/事件/指标）
```

## 1. 预处理

```powershell
python scripts/start_preprocess.py --config configs/preprocess.yaml
```

输出：`<data_root>/01_database/<数据源>/<批次>/.../*_CLEANED.csv`。

## 2. 合法性校验与索引生成

输入：

- request list：例如
  `CML_DATA_ROOT_local/02_requests/XJTUFH260331/RL_GLF2204_TEST.csv`；
- request list 必需列：`patient_id, admission_time, discharge_time, file_relative_path`；
- 可选泵列：`pump_start_time, pump_end_time`（值可为空）。

运行：

```powershell
python scripts/start_validate.py --config configs/validate.yaml
```

处理：

1. request list 文件名必须以 `RL_` 开头；第一列必须为 `patient_id`；
2. 校验行字段、时间、路径、控制字符/注入、重复文件路径；只写日期的时间统一补 `12:00:00`（入出院、泵开始、泵停止）；
3. 对每个合法行检查 cleaned CGM CSV：
   - 表头必须为 `timestamp,value`；
   - 5 分钟节奏，允许 ±3 秒；
   - 无空行/空值/非法字符，时间严格递增；
   - **过满槽兜底**：任一 5 分钟槽 >5 个不同时间戳 → `CG_OVERFULL_SLOT`（ERROR05 语义），硬错误、不写 Parquet/不入索引；
4. 合法 CSV 转 Parquet；5 分钟节奏/时间顺序软错误文件报 ERROR 但同样保留；
5. 合法记录写入六列 SQLite 索引。

> 泵时间倒置（`pump_start_time > pump_end_time`）时：保留该 CGM 记录，泵时间在
> SQLite 中置空，记 ERROR 并在 `validation_report.csv` / 日志中说明原因；
> 计算时跳过泵相关窗口，其他信息正常计算。
>
> CGM 软错误（间隔超出 ±3 秒或时间戳非严格递增）同样保留 CGM 与索引记录，
> 报 ERROR，并写入 `qc/soft_error_cgm/` 专门 QC；计算阶段按约定兜底。

输出（每个 request list 一个自包含目录）：

```text
<data_root>/02_requests/<批次>/_validated/<request_stem>/
├── parquet/                    # 扁平：*.parquet，不再保留 batch01 / 数据源层级
├── index.sqlite                # 六列 cgm_index
├── logs/
├── qc/
│   └── soft_error_cgm/         # 软错误 CGM 专门 QC
└── reports/
```

## 3. 下一步：计算

计算模块直接读取 SQLite 索引：

```text
patient_id, admission_time, discharge_time,
pump_start_time, pump_end_time, p_file_relative_path
```

`p_file_relative_path` 是相对 `<data_root>` 的 Parquet 路径；计算前不需要再去
request list 或 cleaned CSV 中重新解析出入院时刻。

## 退出码

- `0`：完成并生成索引（允许 WARNING 与保留型 ERROR）；
- `2`：配置错误、request list 结构性致命错误、或没有可用记录。

## 错误码与警告

每个阶段的错误码/警告含义、级别与处理方式见 `08_error_and_warning_manual.md`。指标口径见 `06_metric_inventory.md`，QC/覆盖规则见 `07_qc_inventory.md`。
