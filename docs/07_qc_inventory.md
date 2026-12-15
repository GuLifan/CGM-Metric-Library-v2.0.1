# CML QC 总表

> PATH: docs/07_qc_inventory.md
> VERSION: CGM Metric Library v2.0.1（2026-12-15 版）
> 依据：CML v2.0.0 的 `_SPEC`、`04_Manuals`、`src/cgm_library`、测试、校验工具与 `DRQ_LEGACY_FIELD_MAP.csv`；对照 v2.0.1 validate/window 产物。
> 本文含 QC 总表（§1–5）与覆盖规则（§6）。错误码/警告的用户说明见 `08_error_and_warning_manual.md`。

## 0. 读表约定与当前口径

- **QC ≠ 临床结局**：`below_1p8_valid_count`、`invalid_value_count`、`raw_points` 等是数据质量；`below_1p8_valid_raw_n/min` 是窗口内低值证据，不是低血糖事件。
- **NA 与 0**：覆盖不足/无有效读数/规则域失败为 NA；充分观测且无事件为 0。`Window_Quality` 区分“0 次事件”与“缺测”。
- **覆盖**：默认 70%（可配置 70–100）；窗口、日级、日夜子窗各自独立；`coverage_pct=100×有效支持分钟/窗口分钟`。
- **数据源**：按 2026-12-15 裁定，raw QC、Sparse20/5、`below_1p8_valid_raw_*`、事件观察时间按 cleaned 5min 重建；不保留 1 分钟原始行支线。1min 过满槽 `ERROR05` 保留为兜底：validate 在 cleaned 5min 上按 5min 槽检查，>5 个不同时间戳报 `CG_OVERFULL_SLOT`（硬错误，不写 Parquet/不入索引）。
- **当前口径**：
  1. **MODD 重复规划槽**：分层处理——原始/规划 `group_start` 重复报错；cleaned 5min 软错误导致规划槽重复时标记 NA，保留配对证据，不静默平均。
  2. **覆盖规则**：§6 为当前候选基线，可先据此实现/测试；后续调整另立裁定。
  3. **CGM 锚点/记录末界**：锚点=首个有效正血糖时刻；记录末界=`T_last+5min`；已在 window 实现（`CGM_FULL=[首个有效正血糖时刻, T_last+5min)`；`CGM_DAY`/`POST_DISCHARGE_DAY` 已展开）。
  4. **MAGE**：正式 `MAGE` 保持 NA + 候选列 + `MAGE_REFERENCE_VALIDATION`，后续计算时再处理。

## 1. 全部 QC 总表

| # | 阶段/类别 | QC 项或字段 | 规则/触发 | 级别/动作 | 输出/证据 |
|---:|---|---|---|---|---|
| 1 | 输入·请求 | 请求表前六列、表头唯一、CSV 字段数、`analysis_id` 唯一/非空、保留列冲突 | 前六列顺序不符、表头空/重名、字段数不匹配、列名与结果字段冲突、`analysis_id` 重复/空 → `ERROR02`/`ERROR03`（batch） | batch 错误，停止批次 | `logs/patient_status.csv`、`manifest` |
| 2 | 输入·来源 | 出院日期选唯一来源、来源日期区间不重叠、设备文件名精确 basename、格式唯一、`_cleaned` 路径禁止 | 缺失/不唯一/路径非法/cleaned 来源 → `ERROR01`/`ERROR02`/`ERROR05`；配置问题 `ERROR03` | 患者级错误继续批次；配置错误停止 | `patient_status`、`error_code`、日志 |
| 3 | 输入·配置 | `sources`、`interval_min∈{1,5}`、`unit∈{mmol/L,mg/dL}`、`coverage_pct∈[70,100]`、夜间固定 00–06、YAML 未知字段、来源区间重叠 | 不满足 → `ERROR03`/`ERROR05`（batch） | 读取请求前停止 | 终端/CLI 错误、`manifest` |
| 4 | 输入·锚点 | 入出院、泵开始/停止时间解析；日期级补全；时区必须为北京本地 | 空/无法解析/带时区 → `ERROR04`；只写日期统一补 12:00:00（入出院、泵开始、泵停止） | 患者级错误（研究锚点坏） | `pump_start_precision`、`pump_end_precision`、`anchor_precision` |
| 5 | 输入·泵时间 | 泵开始/停止缺失、停止≤开始、精度（EXACT / DATE_ONLY_NOON / DATE_ONLY_MIDNIGHT / MISSING） | 停止缺失单独标 QC，不自动判逆序；停止≤开始 → 泵相关指标 NA/空白，其他指标继续 | 仅泵窗口/泵特征受影响；`PUMP_STOP_NOT_AFTER_START` | `pump_start_precision`、`pump_end_precision`、`pump_start_parsed`、`pump_end_parsed`、`pump_end_missing`、`pump_end_not_after_start`、`pump_qc_reason` |
| 6 | 输入·请求准备（tools） | 患者表匹配模式、候选数、原表行号、泵结束来源、`MISSING_END`、请求表来源行 | 唯一住院号+自然日 / 完整时间匹配 / 人工行；多候选不唯一报错；缺停止候选 `MISSING_END` | 请求准备阶段错误；不生成计算请求 | `match_mode`、`patient_source_candidates_n`、`patient_source_csv_row`、`pump_end_source`、`request_csv_row` |
| 7 | 原始·计数 | `raw_points`、`duplicate_count`、`duplicate_conflict_count`、`invalid_value_count`、`below_1p8_valid_count`、`zero_count`、`negative_count`、`unparseable_time_count`、`date_only_imputed_count`、`device_invalid_count` | 按原始行逐项计数；`duplicate_count`=重复时刻超出首条的行数；冲突=同一时刻≥2 种不同有效值 | 文件级 QC，不改变原始行；用于审计 | `patient_file_qc.csv`、`patient_window_metrics.csv` 的 `RAW_QC` |
| 8 | 原始·逐行原因 | `raw_qc_reason`、`qc_reason`、`below_1p8_flag`、`duplicate_conflict_flag`、`is_representative`、`source_row` | `OK`、`TIMESTAMP_PARSE_ERROR`、`DEVICE_INVALID`、`NONPOSITIVE_INVALID`、`MISSING_INVALID`、`BELOW_1P8_VALID`、`DUPLICATE_CONFLICT`；冲突行 `glucose_clean=NA`；代表行优先有效、同值/无效取最小行号 | 保留全部源行；`raw_qc_reason` 保留原始原因，`qc_reason` 记录冲突后原因 | `raw_anomalies.csv`、`raw_evidence`、audit |
| 9 | 原始·异常证据 | `raw_anomalies.csv`、`raw_intervals.csv`（`interval_seconds`、`adjacent_pairs_n`） | 导出重复行或非 `OK` 行；间隔含重复时刻的 0 秒；特殊值/冲突行全部保留 | 证据不删改；供复核 | `qc_and_coverage/raw_anomalies.csv`、`raw_intervals.csv` |
| 10 | 原始·设备状态/数值 | 设备状态白名单、未知状态/未知非数值 | 正常/无效状态之外，或非数值且非空且非设备无效 → `ERROR06`；单位不确认 → `ERROR05` | 停止该文件计算 | `error_code`、日志 |
| 11 | 原始·无有效血糖 | 清洗后无有效正血糖 | `ERROR14`，附逐源行 evidence | 文件级错误；其他患者继续；导出已得原始证据 | `patient_status`、原始证据 |
| 12 | 时间轴·来源 | `source_interval_min`、`source_unit`、`first_raw_time`、`cgm_start_first_valid_raw_time`、`invalid_leading_unique_timestamps_n` | 记录来源频率/单位/首原始时刻/首个有效正原始时刻；前导无效唯一时刻计数 | 文件级 QC；影响 Sparse/事件锚点 | `patient_file_qc.csv` |
| 13 | 时间轴·规划槽 | `group_start`、`group_end`、`analysis_time`、`first_valid_raw_time`、`source_n`、`valid_source_n`、`invalid_source_n`、`source_complete_flag`、`source_row_first/last`、`slot_conflict_flag`、`slot_qc_reason` | `OK`/`MISSING_SLOT`/`INVALID_SLOT`/`PARTIAL_SOURCE_GROUP`/`MULTIPLE_VALID_SOURCE_TIMES_NA`；一分钟源组内有效正值均值、组首为规划时刻；五分钟源同槽多有效时刻整槽 NA | 槽级 QC；进入事件/覆盖计算；保留 `timeline_groups/request_XXXX.csv` | `qc_and_coverage/timeline_groups/` |
| 14 | 时间轴·过满槽 | 标称一分钟源一个五分钟组 >5 个不同观测时刻；clean 5min 重建后保留兜底 | `ERROR05`（CML2.0.0 旧码）；validate 兜底：5min 槽内 >5 个不同时间戳 → `CG_OVERFULL_SLOT`，硬错误、不写 Parquet/不入索引；报告首个过满槽编号、起止、时间数、槽内间隔、文件去重后间隔中位数 | 文件级错误；其他患者继续 | `validation_report.csv`、`patient_status`、错误消息 |
| 15 | 覆盖·窗口 | `window_start`、`window_end`、`expected_points`、`valid_points`、`missing_points`、`coverage_pct`、`max_gap_min`、`valid_minutes`、`window_minutes`、`sufficient_flag` | 分母=实际窗口分钟；有效支持分钟按规划槽支持并裁至下一槽/NA/缺口/窗末；`expected=ceil(窗口/5min)`；`coverage_pct=100×有效支持分钟/窗口分钟`；`sufficient=coverage≥70` | 不足：正式值 NA、事件事实保留但 `outcome_qualified=false`、`metric_reason=COVERAGE_BELOW_THRESHOLD` | `patient_window_metrics`、`Window_Quality`、`patient_day_night_long` |
| 16 | 覆盖·日级/时段 | `is_partial_day`、`day_window_start/end`、`is_partial_period`、夜/日交集分母、`post_discharge_day`、`NO_RECORDING_IN_WINDOW` | 自然日/日夜子窗取与父窗交集为分母；部分日/夜标记；出院后日保留 D1–D7，之后到记录末端；末日仍按 1440min；无记录日保留行、空指标与原因 | 不足/空：正式指标 NA/空，保留覆盖与原因；充分无事件=0 | `daily_risk.csv`、`patient_day_night_long`、`AfterDischarge_Daily_Results.csv`、`Window_Quality` |
| 17 | 覆盖·FBS | `fasting_expected_points=6`、`fasting_valid_points`、`fasting_reason` | `05:45–06:15` 必须完整在该日且住院期内；6 个规划槽至少 4 有效；否则 `FBS_LT4_OF6`；`expected != 6` 抛内部错误 | 日级 FBS 值 NA/原因；不套用 70% 于该 30min 窗 | `fasting_day.csv`、FBS CSV |
| 18 | 覆盖·ADRR | `daily_risk` 的覆盖/`adrr_day_accepted`/`adrr_day_reason`；`adrr_reason`、`adrr_complete_reason`、`adrr_valid_days_n`、`adrr_complete_valid_days_n`、`adrr_day_windows_n` | 每日交集独立 70%；`adrr_day_reason`：`DAY_COVERAGE_BELOW_THRESHOLD`/`RISK_TRANSFORM_DOMAIN`；无合格日 `NO_VALID_DAY`；无完整合格日 `NO_VALID_COMPLETE_DAY`；父窗不足 `WINDOW_COVERAGE_BELOW_THRESHOLD` | 不足日不计入 ADRR；保留日级证据 | `daily_risk.csv`、`patient_window_metrics` |
| 19 | 事件·正式资格 | `outcome_qualified`；事件 counts/any 与事件事实 | 父窗/时段充分才把 counts/any 写为正式数字，否则 NA；充分且无事件=0；不合格事件事实仍入 audit/event evidence 但 `outcome_qualified=false` | 正式交付只列合格事件；事实证据不丢 | `event_level_long_table.csv`、`night_event_level_long_table.csv`、`Hypoglycemia_Events.csv` |
| 20 | 事件·截断/完整性 | `left_censored`、`right_censored`、`complete_event_flag`、`censor_reason`、`duration_min`、`condition_minutes`、`max_continuous_condition_min`、`first_observed_time`、`extreme_observed_time` | 事件起止/极值用规划槽；`first/extreme_observed_time` 用 cleaned 5min 实际时间戳；`censor_reason`：`WINDOW_OR_DEVICE_END`、`NA_OR_ZERO_SUPPORT`、`TIME_GAP`、`LEFT_UNKNOWN`；窗口截断可计数但标 censored | 不作“完整发生/恢复”断言；事件时长≠低于阈值分钟 | 事件长表、`Hypoglycemia_Events.csv`、audit |
| 21 | 事件·条件低血糖 | `hypo_cond_lt3p0…3p8_n/_any`、`hypo_cond_thresholds`、`hypo_cond_lt3pX_times` | 仅由普通 `hypo_episode_lt3p9` 事件 nadir 舍入前严格 `<` 阈值 3.0–3.8 派生；`any`=n>0；累计单调；时间列按保存的阈值成员选择 | 足够无事件=0；不足 NA；不得从四位显示值重新判定 | `patient_window_metrics`、`Hypoglycemia_Events.csv` |
| 22 | 事件·日夜边界 | `event_start_period`、`night_00to06__*`、`day_06to24__*`、夜窗事件独立重算、夜窗 `night_nadir*` | `event_start_period` 是全天事件起点分类；夜/日事件在对应交集内独立检测，不能用全天事件起点筛选；夜窗部分覆盖用交集分母 | 两套事件事实并存，不混用；部分夜窗可独立截断 | `patient_day_night_long`、`night_event_level_long_table.csv` |
| 23 | 事件·条件/嵌套计数 | 5 类事件 n/any、条件 n/any、`parent_event_id`、`continuous_low_segments_n/json` | 延长事件为父事件内连续段，同一未恢复父事件只计 1 次；普通/Level2/延长/条件/日夜可嵌套；`outcome_qualified` 控制正式值 | **不得跨类型/重叠窗口直接相加**；内部段不能冒充事件数 | 事件表、`patient_window_metrics`、`DRQ` JSON |
| 24 | 暴露/极值 QC | `min_value_qc_flag`（`OK`/`BELOW_1P8_VALID`/`NO_VALID_GLUCOSE`）、`global_min`、`risk_transform_domain_flag`、`risk_domain_invalid_n` | 有效最低值<1.8 标 `BELOW_1P8_VALID`；无有效为 `NO_VALID_GLUCOSE`；Kovatchev 域失败时 LBGI/HBGI 整窗 NA，`RISK_TRANSFORM_DOMAIN` | 不伪造 0；不将低值证据当临床事件 | `patient_window_metrics`、`full7` 原因 |
| 25 | 变异性 QC | `modd_matched_pairs_n`、`modd_valid_day_pairs_n`、重复规划槽异常 | 只配对相邻日同规划钟点；原始/规划 `group_start` 重复→报错；cleaned 5min 软错误重复→标记 NA、保留配对证据，禁止静默平均/任取；MODD 正式值受窗口覆盖闸门；D1 无前一日值 | 原始/规划重复报错；cleaned 软错误重复 NA+证据；逐日两日都须合格 | `patient_window_metrics`、daily 表 |
| 26 | MAGE QC | `MAGE`、`MAGE_candidate_mmol_L`、`mage_reason`、`mage_candidate_reason`、`pending_rule_gates` | 正式 MAGE 参考未验收→NA，`REFERENCE_NOT_VALIDATED`；候选原因 `SHORT_SERIES`/`SHORT_SEGMENT`/`LOW_VARIATION`/`NO_EXCURSION`/`GAP_SEGMENT`/`NO_VALID_SEGMENTS`；`pending_rule_gates=["MAGE_REFERENCE_VALIDATION"]`；CLI 需 `--accept-partial` | 不得把候选列当正式 MAGE；不调参追平 R | 窗口/Full7、manifest、CLI 提示 |
| 27 | 泵/Full7 QC | `pump_qc_reason`、`pump_end_missing`、`pump_end_not_after_start`、`PUMP_START_MISSING`、`PUMP_STOP_MISSING`、`PUMP_STOP_NOT_AFTER_START`、`PUMP_TIME_INVALID`、`PUMP_WINDOW_UNAVAILABLE`、`mean_pump_d3_qc`、`*_reason` | 泵停止≤开始：仅泵相关指标 NA/空白、原因记录；停止缺失不是逆序；Full7 的 D1/D3 只用泵开始锚点，泵停不截断；缺泵开始/停止/无效按原因空对应特征 | 其他非泵指标继续；不终止患者 | `attd_full7.csv`、`patient_file_qc.csv`、`patient_status` |
| 28 | Full7 pre24h QC | `day_pre24h_expected_points`、`day_pre24h_valid_points`、`day_pre24h_coverage_pct`、`night_pre24h_*`、`day_p5_pre24h_reason`、`night_p5_pre24h_reason` | 日/夜子窗各自有效支持与 70% 覆盖；无子窗 `NO_PERIOD_IN_WINDOW`；覆盖不足 `PERIOD_COVERAGE_BELOW_THRESHOLD`；P5 用线性插值 | 子窗不合格仅对应 P5 NA；不混用全窗 P5 | `attd_full7.csv` |
| 29 | Sparse20 QC | `attd_sparse20_targets.csv` 的 `reason`、`candidate_n`、`nearest_candidate_n`、`matched_source_row`、`diff_min`；`attd_sparse20_candidates.csv` | 20 个目标（CGM D1/D3 各4 + pre72h 三段各4）；目标≥出院 `TARGET_AFTER_DISCHARGE`；无候选 `NO_VALID_RAW_CANDIDATE`；等距 `TIED_NEAREST`；成功 `MATCHED`；±10min、唯一最近 cleaned 5min 有效点 | cleaned 5min 支线；失败目标留空与原因；`matched_source_row`/`source_row` 按 cleaned 行/索引适配 | `attd_sparse20_targets/candidates.csv` |
| 30 | Sparse5 QC | `sparse_d1_valid_n`、`sparse_d3_valid_n`、`sparse_pre72h_valid_n`、`sparse_*_reason`、`sparse_protocol` | D1 4/4、D1+D3 8/8、pre72h 12/12；不满足 `D1_LT4`/`D1D3_LT8`/`PRE72H_LT12`；20 个目标必须完整唯一 | 不足为 NA；不得从连续指标倒推；不改为逐日采样 | `attd_sparse5.csv` |
| 31 | 低值证据 | `below_1p8_valid_raw_n`、`below_1p8_valid_raw_min` 与 `below_1p8_valid_count` | 前者为窗口内 cleaned 5min 有效正值 <1.8 的个数/最小值（字段名沿用）；后者为行级清洗标记计数；均属数据质量证据，非临床结局 | 覆盖合格时输出；不足 NA；不与低血糖事件数混用 | `patient_window_metrics`、DRQ、`patient_file_qc` |
| 32 | 患者状态 | `patient_status`、`computation_status`、`error_code`、`error_message`、`warning_codes` | 成功：`patient_status=PARTIAL_RULE_GATED`、`computation_status=COMPUTED`；数据错误：`patient_status=ERROR`、`computation_status=DATA_ERROR`、带 error code；`warning_codes` 可含 `CGM_START_AT_OR_AFTER_DISCHARGE`、`PUMP_STOP_NOT_AFTER_START`、`COVERAGE_BELOW_THRESHOLD` | 单患者失败不影响其他患者；不得把 PARTIAL 改称 SUCCESS | `logs/patient_status.csv`、`2204_PatientStatus.csv`、`Patient_Summary` |
| 33 | 批次/运行状态 | `run_state.status`、`manifest.status`、`formal_release`、`pending_rule_gates`、`--accept-partial`、退出码 | 运行中 `RUNNING`；成功 `COMPLETED_RESEARCH`；异常中止 `ABORTED`；部分/全失败 `PARTIAL_WITH_PATIENT_ERRORS`/`ALL_PATIENTS_FAILED`；`formal_release=false`；未验收 gate 必须列出 | 部分失败不得冒充成功；异常中止保留日志/状态；CLI 全失败返回 1、参数错误 2 | `run_state.json`、`manifest.json`、CLI |
| 34 | 交付·完整性 | `manifest.sha256`、`outputs_sha256`、`input_sha256`、`code_sha256`、`code_commit`、`git_dirty`、`schema_version`、`delivery_layout_version`、`delivery_files` | 逐资产 SHA-256；manifest 自校验；输入/源码摘要；必需资产齐全；行数/患者数与清单一致；路径不得越界 | 任何不一致 fail validation；不发布 | `manifest.json`、`manifest.sha256`、`validate_outputs.py`、`validate_delivery.py` |
| 35 | 交付·自洽校验 | `valid_points ≤ expected_points`、`coverage` 与 `valid_minutes/window_minutes` 一致、`TIR+TAR+TBR=valid_minutes`、TNL 一致性、Sparse20 每人 20 条、事件数与事件表一致、条件阈值成员一致、每个 Mode/daily sheet 唯一 `global_min`、post-discharge 边界/分母、sheet 数量/列序、字体/四位 half-up、无 `analysis_id`、时间无时区后缀 | `validate_outputs.py` / `validate_delivery.py` 的断言；事件明细 `duration`/`condition` 合法；`HYPO_COND` 与事件阈值一致；`TNL_minutes≤TIR_minutes`、`0≤TNL_pct≤TIR_pct` | 校验失败拒绝交付；报告具体资产/窗口 | `validate_outputs.py`、`validate_delivery.py`、validation 日志 |
| 36 | 交付·重排/归档 | relayout 源 run hash、audit hash、request/config hash、ZIP 资产 hash、restore 路径安全/分片完整 | relayout 不得重算；只允许哈希核验一致的计算证据；archive 还原逐资产 SHA 校验；源批次保留 | 不一致拒绝；不覆盖历史批次 | `workflows/layout.py`、`io/archive.py`、manifest |
| 37 | 逐患者审计 | `audit/request_XXXX.json` 的 `request`、`tables`、`audit`（coverage/reasons/event facts/nadirs）、hash | 请求顺序/身份必须匹配；审计保留覆盖、失败原因、事件事实、source hash；重排复用 | 审计可追溯；交付不打包原始设备/内部 audit | `audit/`、`delivery`、`manifest` |

## 2. 错误码（CML2.0.0 `ERROR*`）

| 错误码 | 含义/触发 | 作用域 | 行为 |
|---|---|---|---|
| `ERROR01` | 原始 CGM 文件未找到 | 患者/文件 | 记录患者错误，继续其他患者 |
| `ERROR02` | 身份/来源不唯一：`analysis_id` 空/重复、来源批次非唯一、设备文件名缺失/非法、同名多格式、住院号多候选不唯一等 | batch 或患者（视位置） | 批次停止或患者继续 |
| `ERROR03` | 结构/配置错误：请求表前六列、列名冲突、配置字段、YAML、空文件/表头、未知 CGM 列、设备状态列不唯一、run_id/prefix 非法等 | batch 或文件 | batch 停止；文件错误患者继续 |
| `ERROR04` | 时间无法解析：研究锚点/全部原始时间/混合时区等 | 患者/文件 | 记录错误，继续其他患者 |
| `ERROR05` | 单位/频率/来源不允许；cleaned 来源；标称一分钟源过满槽（>5 不同时刻） | 患者/文件 | 记录错误；其他患者继续 |
| `ERROR06` | 未确认设备状态码、未知非数值读数 | 文件 | 停止该文件计算 |
| `ERROR14` | 清洗后无任何有效正血糖读数（附原始 evidence） | 文件 | 记录错误并导出已得原始证据 |
| `ERROR99` | 其他已捕获/未分类异常（如 TimelineError/未预期计算异常） | 患者/文件 | 记录患者错误；异常中止走 `ABORTED` |

> `ERROR05` 在不同路径可表示单位/频率/cleaned 来源或过满槽；保留具体错误消息。配置类 `ERROR03/05` 的 `scope="batch"` 停止批次；其他 scope 只影响患者。

## 3. 原因/状态码索引

### 3.1 原始清洗与规划槽

| 类别 | 取值 | 含义 |
|---|---|---|
| `raw_qc_reason` / `qc_reason` | `OK` / `TIMESTAMP_PARSE_ERROR` / `DEVICE_INVALID` / `NONPOSITIVE_INVALID` / `MISSING_INVALID` / `BELOW_1P8_VALID` / `DUPLICATE_CONFLICT` | 原始行正常/时间错误/设备无效/数值≤0/缺失/有效低值保留/同刻冲突置 NA（`qc_reason`） |
| `slot_qc_reason` | `OK` / `MISSING_SLOT` / `INVALID_SLOT` / `PARTIAL_SOURCE_GROUP` / `MULTIPLE_VALID_SOURCE_TIMES_NA` | 规划槽正常/缺槽/槽内全无效/源组部分有效/五分钟同槽多有效时刻整槽 NA |

### 3.2 覆盖、指标、事件原因

| 类别 | 取值 | 含义 |
|---|---|---|
| 覆盖/指标 | `COVERAGE_BELOW_THRESHOLD` / `WINDOW_COVERAGE_BELOW_THRESHOLD` / `NO_RECORDING_IN_WINDOW` / `EMPTY_OR_REVERSED_WINDOW` | 窗口/日/时段覆盖不足/父窗不足致 ADRR/FBS 空/无记录日/窗口缺失或逆序 |
| 事件截断 | `WINDOW_OR_DEVICE_END` / `NA_OR_ZERO_SUPPORT` / `TIME_GAP` / `LEFT_UNKNOWN` | 到窗或设备端/NA 或零支持断/时间缺口/左侧未知 |
| ADRR | `NO_VALID_DAY` / `NO_VALID_COMPLETE_DAY` / `DAY_COVERAGE_BELOW_THRESHOLD` / `RISK_TRANSFORM_DOMAIN` / `WINDOW_COVERAGE_BELOW_THRESHOLD` | 无合格日/无完整合格日/日覆盖不足/风险变换域/父窗不足 |
| FBS | `FBS_LT4_OF6` / `LT2_VALID_DAYS` / `WINDOW_COVERAGE_BELOW_THRESHOLD` | 清晨 <4/6 有效/合格清晨 <2/父窗覆盖不足 |
| MAGE | 正式 `REFERENCE_NOT_VALIDATED`；候选 `SHORT_SERIES` / `SHORT_SEGMENT` / `LOW_VARIATION` / `NO_EXCURSION` / `GAP_SEGMENT` / `NO_VALID_SEGMENTS` | 正式参考未验收/候选序列或段或变异或无波动或缺口或无有效段 |
| Full7 | `PUMP_START_MISSING` / `WINDOW_UNAVAILABLE` / `COVERAGE_BELOW_THRESHOLD` / `RISK_TRANSFORM_DOMAIN` / `INSUFFICIENT_VALID_READINGS` / `PUMP_WINDOW_UNAVAILABLE` / `PUMP_STOP_NOT_AFTER_START` / `NO_PERIOD_IN_WINDOW` / `PERIOD_COVERAGE_BELOW_THRESHOLD` | 对应泵/窗/覆盖/风险域/读数/日夜子窗原因 |
| Sparse20 | `MATCHED` / `TARGET_AFTER_DISCHARGE` / `NO_VALID_RAW_CANDIDATE` / `TIED_NEAREST` | 唯一最近匹配/目标≥出院/cleaned 5min 无有效候选/最近候选并列 |
| Sparse5 | `D1_LT4` / `D1D3_LT8` / `PRE72H_LT12` | D1 不足 4/8/12 完整点 |

### 3.3 泵、警告、患者/批次状态

| 类别 | 取值 | 含义 |
|---|---|---|
| 泵/精度 | `EXACT` / `DATE_ONLY_NOON` / `DATE_ONLY_MIDNIGHT` / `MISSING`；历史别名 `EXACT_TIME` / `DATE_ONLY_NOON_ON_CALCULATION`；`MISSING_END` | 泵开始/停止精度；缺停止候选 |
| 泵异常 | `PUMP_START_MISSING` / `PUMP_STOP_MISSING` / `PUMP_STOP_NOT_AFTER_START` / `PUMP_TIME_INVALID` | 泵开始/停止缺失、停止≤开始、时间非法 |
| `warning_codes`（旧 batch） | `CGM_START_AT_OR_AFTER_DISCHARGE` / `PUMP_STOP_NOT_AFTER_START` / `COVERAGE_BELOW_THRESHOLD` | CGM 首个有效读数≥出院；泵逆序；任一窗口覆盖不足 |
| 患者状态 | `patient_status`：成功 `PARTIAL_RULE_GATED`、错误 `ERROR`；`computation_status`：`COMPUTED` / `DATA_ERROR` | 成功但研究性（MAGE 未验收）/数据错误 |
| 批次状态 | `RUNNING` / `COMPLETED_RESEARCH` / `ABORTED`；`PARTIAL_RULE_GATED` / `PARTIAL_WITH_PATIENT_ERRORS` / `ALL_PATIENTS_FAILED` | 运行中/完成/中止；部分/部分患者错误/全部失败 |
| 规则闸门 | `MAGE_REFERENCE_VALIDATION` | `pending_rule_gates`；`--accept-partial` 才能运行 |
| 工具/研究状态 | `COMPARISON_ONLY_REQUIRES_REVIEW` / `REQUEST_PREPARED_NOT_METRIC_RESULT` / `SYNTHETIC_PARTIAL` | MAGE R 对照工具/请求准备工具/合成试运行；不得混入正式批次 |

## 4. QC 资产矩阵

| 资产/位置 | 行粒度 | 核心 QC 内容 |
|---|---|---|
| `qc_and_coverage/patient_file_qc.csv` | 患者 | `RAW_QC` 全部计数；source hash/interval/unit；首原始/首有效时刻；前导无效数；泵精度/解析/缺失/逆序；`pending_rule_gates`；`pump_qc_reason` |
| `qc_and_coverage/raw_anomalies.csv` | 异常原始行 | 重复或非 OK 行：raw 时间/值/行号/单位/设备状态/清洗值/低于1.8/冲突/原因/代表行 |
| `qc_and_coverage/raw_intervals.csv` | 间隔值 | 相邻原始时间间隔秒数频数（含 0 秒重复） |
| `qc_and_coverage/timeline_groups/request_XXXX.csv` | 规划槽 | 组首/组末/来源数/有效数/冲突/槽 QC 原因/首末源行号 |
| `metric_outputs/patient_window_metrics.csv` | 患者×窗口 | `RAW_QC`、`COVERAGE`、`metric_reason`、`min_value_qc_flag`、风险域、MODD 配对数、ADRR/FBS/MAGE 原因、`below_1p8_raw_*` |
| `metric_outputs/patient_day_night_long.csv` | 患者×父窗×日期×时段 | 子窗覆盖/充分、`is_partial_period`、夜谷值/时间/次数 |
| `metric_outputs/event_level_long_table.csv` / `night_event_level_long_table.csv` | 患者×窗口/夜×事件 | 截断、完整性、censor reason、`outcome_qualified`、父段、观察时刻 |
| `qc_and_coverage/daily_risk.csv` | 患者×父窗×日 | 日覆盖/部分日、ADRR 日极值/接受/原因 |
| `qc_and_coverage/fasting_day.csv` | 患者×窗×日 | 清晨 6 槽有效数/中位数/原因 |
| `metric_outputs/attd_sparse20_*.csv` | 患者×目标/候选 | 匹配原因、候选数、最近候选、cleaned source row、距离 |
| `metric_outputs/attd_sparse5.csv` | 患者 | 有效点数、完整数原因、协议版本 |
| `metric_outputs/attd_full7.csv` | 患者 | 各特征 reason、pre24h 日/夜预期/有效/覆盖、泵 QC |
| `logs/patient_status.csv`、交付 `*_PatientStatus.csv` | 患者 | 状态、错误码/消息、`warning_codes`、`pump_qc_reason` |
| 交付 `*_Window_Quality.csv` | 患者×窗口×all/夜/日 | 覆盖、充分、`metric_reason`；区分 0 事件与缺测 |
| `manifest.json`、`manifest.sha256`、`run_state.json` | 批次 | 运行状态、资产/输入/源码哈希、schema/版本、formal_release/gates |
| `audit/request_XXXX.json` | 患者 | 请求身份、各窗结果、事件事实、覆盖/原因、源文件 hash |
| `validate_outputs.py` / `validate_delivery.py` | 批次/交付 | 独立自洽/哈希/格式/事件/条件/global_min/边界检查 |

## 5. 当前实现状态与待办

- **window 已实现**：静态窗口 18 个（含 `PUMP_D1`、`PUMP_D3`）、`CGM_DAY` 14 天、`POST_DISCHARGE_DAY` 至少 7 天到记录末；CGM 锚点=首个有效正血糖时刻；记录末界=`T_last+5min`；window 不做覆盖判断、不丢空窗口。
- **数据源已定**：raw QC、Sparse20/5、`below_1p8_valid_raw_*`、事件观察时间按 cleaned 5min 重建；不保留 1min 原始行；1min 过满槽 `ERROR05` 在 cleaned 5min 下的适用范围待确认。
- **待实现**：raw QC 字段在 cleaned 5min 下的适配；覆盖/充分性计算；指标/事件/ADRR/FBS/MODD/Full7/Sparse/Daily 指标；交付校验与 `_times`。
- **错误码映射**：CML2.0.0 `ERROR01…ERROR99` 与 v2.0.1 validate `RL_*`/`CG_*` 尚未统一，计算阶段需映射；当前 validate 错误/警告见 `08_error_and_warning_manual.md`。
- **日期级补全**：当前 validate 对只写日期的时间统一补 12:00:00（入出院、泵开始、泵停止）；计算锚点直接使用索引归一化值。
- **过满槽兜底**：`CG_OVERFULL_SLOT` 已在 validate 实现（ERROR05 语义，硬错误）；clean 5min 上按 5min 槽检查 >5 个不同时间戳。
- **MAGE**：正式 MAGE 保持 NA + `MAGE_candidate_mmol_L` + `MAGE_REFERENCE_VALIDATION`，后续计算时再处理。

## 6. 覆盖、充分性与层间边界

> 以下规则作为当前候选基线，可先据此实现/测试；后续如需调整另立裁定。

### 6.1 层间边界

- **window 层**：只决定窗口边界、切片、锚点与记录末界；不做覆盖判断、不判充分性、不丢空/不足窗口、不计算 NA/0。
- **QC 层**：计算 `expected_points`、`valid_points`、`coverage_pct`、`supports`、`sufficient_flag`，决定正式指标 NA、事件资格、无数据日行保留、部分日/夜标记。
- **指标层**：仅在 QC 充分时写正式值；充分且无事件=0；不足时正式值 NA，事件事实保留但 `outcome_qualified=false`。
- window 当前实现：`CGM_FULL` 按 `[首个有效正血糖时刻, T_last+5min)` 切片；`CGM_DAY`/`POST_DISCHARGE_DAY` 生成无数据日窗口；不在 window 丢行或写覆盖。

### 6.2 通用覆盖计算

1. **时间轴**：5 分钟规划槽；左闭右开 `[start, end)`；不插值、不补点、不去重。
2. **有效支持分钟**：有效槽在窗口内的规划支持时长，裁至下一槽/NA/缺口/窗口左右缘；被窗口边界切到的槽只计窗口内部分（整数纳秒精度）。
3. **窗口分钟/理论点数**：`window_minutes` 为实际窗口长度（不裁剪到记录长度）；`expected_points=ceil(window_minutes/5min)`；24h daily 末日/部分日仍按完整 24h 窗口作分母；ADRR 自然日与日夜交集按交集长度作分母（见 §6.3）。
4. **覆盖公式**：`coverage_pct=100×valid_minutes/window_minutes`；`valid_points` 为有效槽数；`missing_points=expected_points−valid_points`；`max_gap_min` 为最大连续缺失/无效间隔；`sufficient_flag=coverage_pct≥threshold_pct`（默认 70，可配置 70–100，按项目 config 声明）。
5. **不足时**：正式指标/事件次数/`_any`=NA；`metric_reason=COVERAGE_BELOW_THRESHOLD`（或父窗原因）；覆盖/QC/事件事实保留，事件 `outcome_qualified=false`；充分无事件时正式计数=0、`_any=0`。
6. **独立判断**：一般窗口、日级窗口、夜窗 `[00:00,06:00)`、日窗 `[06:00,24:00)`、ADRR 日级、FBS 清晨窗各自判断，不能只看 24h 整体。

### 6.3 各类窗口/子窗

**静态窗口与 24h Daily 日**

- 覆盖分母=窗口实际长度；`PRE_DISCHARGE_*` 单侧无界按实际解析边界；`POST_DISCHARGE_7D` 等固定 168h；`POST_DISCHARGE_ALL` 到记录末界。
- CGM 锚点=首个有效正血糖时刻；记录末界=`T_last+5min`。
- `CGM_DAY_n`：`[T0+24(n-1)h, T0+24n h)`，n=1..14；`window_minutes=1440`，记录提前结束不裁剪分母；无数据日保留行、覆盖不足/0，不删行。
- `POST_DISCHARGE_DAY_n`：`[D+24(n-1)h, D+24n h)`；D1–D7 固定保留，之后到 `T_last+5min`；末个完整/部分日仍以 1440 为分母；`N=max(7, ceil((T_last+5min−D)/24h))`；结束恰在边界不额外生成一天。
- `pre24h` 页复用 `PRE_DISCHARGE_1D`；记录在出院前结束时仍保留 D1–D7 空行，`NO_RECORDING_IN_WINDOW`/覆盖 0，由 QC/指标输出空值。

**日/夜子窗**

- 夜窗固定 `[00:00,06:00)`、日窗 `[06:00,24:00)`；与父窗取交集为实际子窗。
- 部分夜/日：交集为 0–6h/6–24h 的一部分时，分母=交集长度，标 `is_partial_period=true`；完整交集的周期标 false。
- 日/夜独立覆盖、独立事件检测、独立计数；`event_start_period` 只描述全天事件起点，不能代替夜窗结果。
- 夜窗事件：窗口内达到 15min 门槛即可计；全天事件在夜间部分不足 15min 不计该夜事件。

**ADRR 自然日**

- 自然日窗口=父窗与 `[00:00,次日00:00)` 的交集；覆盖分母=交集长度；每日独立 70%。
- 合格日取 `max(low risk)+max(high risk)`；主 ADRR=合格日等权平均；`is_partial_day` 标记非完整自然日；`adrr_day_accepted`/`adrr_day_reason` 记录接受/拒绝。
- 完整自然日=整个 `[00:00,次日00:00)` 在父窗内且覆盖合格；`ADRR_complete_days` 仅用完整合格日；无则 NA + `NO_VALID_COMPLETE_DAY`。
- 父窗覆盖不足时 ADRR 正式值 NA + `WINDOW_COVERAGE_BELOW_THRESHOLD`；日级 `daily_risk` 证据保留。
- 24h daily 窗口锚点不在 00:00 时通常只有部分自然日；不得当成完整自然日。

**FBS 清晨代理**

- 每日 `[05:45,06:15)`（6 个规划槽）必须完整落在当日且住院期内；不完整则无合格清晨。
- 6 槽中 ≥4 有效取中位数，否则 `fasting_reason=FBS_LT4_OF6`（不套用 70% 门槛）。
- 跨日 `fasting_cgm_0600_cv_pct` 要求 ≥2 个合格清晨；否则 `LT2_VALID_DAYS`；父窗覆盖不足 `WINDOW_COVERAGE_BELOW_THRESHOLD`。
- FBS 仅作住院期清晨 proxy；出院后 daily 不输出 FBS-CV；逐日 FBS D1–D14 单独计算并保留缺失原因。

**事件与覆盖**

- 事件检测无论覆盖多少，不得跨 NA/gap/无效槽；窗口内截断事实满足门槛可计 1，标 `left/right_censored`。
- 父窗/子窗覆盖不足：正式事件次数 NA；事件事实与 censor 信息保留；`outcome_qualified=false`。
- 充分无事件=0；部分覆盖窗口不能把“未观察到”写为 0；事件与日/夜/ADRR/FBS 独立窗口不得混用计数。

**前一日 MODD**

- 相邻两日均需 70% 合格；D1 为空；pre24h 无前一日 MODD。
- 配对键：按旧规划 5 分钟槽配对（2026-12-15 同意，未来可能再讨论）。
- 重复时间戳/软错误导致规划槽重复：不得静默平均/任取；cleaned 5min 软错误重复标记 NA，保留 `modd_matched_pairs_n`/`modd_valid_day_pairs_n` 证据；原始/规划 `group_start` 重复报错。
- CGM daily 用前一日 CGM 日；出院后 daily 用前一出院后日；字段异名。

### 6.4 NA / 0 / 空行语义

| 情形 | 正式指标 | 事件计数/any | QC/证据 |
|---|---|---|---|
| 窗口充分、无有效低/高事件 | 正常数值 | `n=0, any=0` | `sufficient_flag=true` |
| 覆盖不足但有有效点 | NA | NA | 覆盖/原因、事件事实（`outcome_qualified=false`） |
| 覆盖不足且无有效点 | NA | NA | 覆盖 0、原因 |
| 出院后无记录日 | NA/空 | NA/空 | 行保留、`NO_RECORDING_IN_WINDOW` |
| 父窗覆盖不足导致 ADRR/FBS | NA | 不适用 | `WINDOW_COVERAGE_BELOW_THRESHOLD` |
| MAGE 正式参考未验收 | NA | 不适用 | `MAGE_candidate_mmol_L` + `REFERENCE_NOT_VALIDATED` |

### 6.5 与 window / 指标接口

- QC 使用 window 的 `start/end`、切片与记录末界，以及 CGM 有效支持信息；window 不预判覆盖。
- 指标层按 `sufficient_flag` 输出正式值；覆盖规则当前为候选基线，可先实现/测试，调整另立裁定。
- 2026-12-15 裁定：CGM 锚点=首个有效正血糖；记录末界=`T_last+5min`；已在 window 实现。

---

*QC 总表覆盖输入/原始/时间轴/覆盖/事件/指标/患者/批次/交付/审计；指标定义见 `06_metric_inventory.md`；错误码/警告用户说明见 `08_error_and_warning_manual.md`。*
