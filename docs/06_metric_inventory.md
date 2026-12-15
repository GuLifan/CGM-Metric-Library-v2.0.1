# CML 指标总表

> PATH: docs/06_metric_inventory.md
> VERSION: CGM Metric Library v2.0.1（2026-12-15 版）
> 依据：CML v2.0.0 的源码、`_SPEC`、`04_Manuals`、测试与 `DRQ_LEGACY_FIELD_MAP.csv`；对照 v2.0.1 validate/window 产物。
> 指标定义以 CML v2.0.0 合同和 2026-12-15 已确认事项为准；QC/覆盖规则见 `docs/07_qc_inventory.md`。

## 0. 读表约定

- **单位**：葡萄糖 `mmol/L`；`_pct` 为 0–100 百分数，`_prop` 为 0–1 比例。
- **有效值**：`glucose_clean`；0、负值、确认错误码、无效设备状态为 NA；有效正值 <1.8 保留并标记。
- **窗口**：全部左闭右开（`CGM_FULL` 也按 `[start, end)`）；CGM 锚点=首个有效正血糖时刻；记录末界=`T_last+5min`。
- **日期级补全**：当前 validate 对只写日期的时间统一补 `12:00:00`（入出院、泵开始、泵停止），计算锚点直接使用索引归一化值。
- **TIR / TNL**：TIR 为 `3.9 ≤ g ≤ 10.0`；TNL 为 `3.9 ≤ g ≤ 5.6`（TNL⊆TIR）。凡计算 TIR 的位置同步计算 `TNL_pct`/`TNL_minutes`；TIR 保持 3.9–10.0 不变。
- **缺失与 0**：覆盖不足/数据不足为 NA/空；充分观测且未发生事件为 0。
- **粒度**：`patient_window_metrics` 为患者×窗口；日级另有 `daily_risk`、`fasting_day`、`patient_day_night_long`、事件长表；Mode0_Daily / AfterDischarge_Daily 为逐日行。
- **32 类编号**：对应 `_SPEC/METRIC_CONTRACT.md`；“—”为通用、派生、ATTD 或交付层字段。
- **数据源**：Sparse20/5、`below_1p8_valid_raw_*`、raw QC、事件观察时间按 cleaned 5min 重建；1 分钟原始行与原始 source_row 不再单独保留。

## 1. 全部指标总表

| # | 原理/类别 | 指标/字段 | 计算规则 | 单位/取值 | 粒度/窗口 | 32类 | 备注/输出 |
|---:|---|---|---|---|---|---|---|
| 1 | 分布·集中趋势 | `MEAN` | 窗口内全部有效 `glucose_clean` 算术均值 | mmol/L | 患者×窗口；日夜；daily | 1 | 覆盖不足为 NA |
| 2 | 分布·离散度 | `SD` | 样本标准差，分母 `n−1`；`n<2` 为 NA | mmol/L | 同上 | 2 | |
| 3 | 分布·离散度 | `CV_pct`、`cv_prop` | `SD/MEAN`；`CV_pct=×100`，`cv_prop=×1` | % / 比例 | 同上 | 3 | 百分数统一 0–100 |
| 4 | 分布·血糖衍生 | `GMI` | `3.31 + 0.02392 × (MEAN_mmol_L × 18)` | % | 同上 | 4 | CGM-derived GMI，不称等效 HbA1c |
| 5 | 分布·分位数 | `P5`、`P25`、`P50`、`P75`、`P95` | 有效值线性插值分位数（`method="linear"`） | mmol/L | 同上 | 25 | 记录方法版本 |
| 6 | 分布·极值 | `global_min`；`min_value_qc_flag` | 有效 `glucose_clean` 最小值；QC 标志 `OK`/`BELOW_1P8_VALID`/`NO_VALID_GLUCOSE` | mmol/L | 每窗口；每个 Mode/daily sheet 唯一一列 | 26 | 不因无低血糖事件省略；覆盖不足 NA |
| 7 | 分布·极差 | `LAGE` | `max(有效值) − min(有效值)` | mmol/L | 每窗口/日/夜 | 9 | 依赖异常点 QC |
| 8 | 血糖范围 | `TIR_pct`、`TIR_minutes` | `3.9 ≤ g ≤ 10.0` 的有效支持分钟及占 `valid_minutes` 比例 | % / 分钟 | 每窗口/日/夜 | 11 | `TIR+TAR+TBR=valid_minutes`；TNL 见 #9 |
| 9 | 血糖范围 | `TNL_pct`、`TNL_minutes` | `3.9 ≤ g ≤ 5.6` 的有效支持分钟及占 `valid_minutes` 比例；`TNL_minutes=Σ support`，`TNL_pct=100×TNL_minutes/valid_minutes` | % / 分钟 | 凡计算 TIR 的窗口/日夜/daily/交付位置 | — | 两端含 3.9 与 5.6；与 TIR 同分母、同覆盖门槛；TNL⊆TIR；不足 NA，充分无区间=0；不参与 GRI/事件 |
| 10 | 血糖范围 | `TAR_pct`、`TAR_minutes` | `g > 10.0` | % / 分钟 | 每窗口/日/夜 | 12 | |
| 11 | 血糖范围 | `TAR1_pct` | `10.0 < g ≤ 13.9` | % | 同上 | 12 | 独立计数，不从未舍入差值得出 |
| 12 | 血糖范围 | `TAR2_pct` | `g > 13.9` | % | 同上 | 12 | 独立计数 |
| 13 | 血糖范围 | `TBR_pct`、`TBR_minutes` | `g < 3.9` | % / 分钟 | 同上 | 13 | |
| 14 | 血糖范围 | `TBR1_pct` | `3.0 ≤ g < 3.9` | % | 同上 | 13 | Level1 不是 Level2 |
| 15 | 血糖范围 | `TBR2_pct` | `g < 3.0` | % | 同上 | 13 | Level2 不是 Level3 |
| 16 | 血糖范围 | `TITR_pct`、`TITR_minutes` | `3.9 ≤ g ≤ 7.8` | % / 分钟 | 同上 | 14 | 临床达标目标另定 |
| 17 | 血糖范围 | `time_7p8_10_pct` | 直接统计 `7.8 < g ≤ 10.0` 的有效支持时长占比 | % | 同上 | 16 | TIR−TITR；不先四舍五入相减 |
| 18 | 综合风险 | `GRI_raw`、`GRI`、`hypoglycemia_component`、`hyperglycemia_component` | `raw=3×TBR2_pct+2.4×TBR1_pct+1.6×TAR2_pct+0.8×TAR1_pct`；`GRI=min(raw,100)`；低血糖分量=前两项，高血糖分量=后两项 | 0–100 | 每窗口/日/夜 | 15 | 输入为 0–100 百分数 |
| 19 | 风险转换 | `LBGI`、`HBGI` | 每个有效读数作 Kovatchev 变换（`mg/dL=mmol/L×18`；`score=1.509×(ln(mg/dL)^1.084−5.381)`；`risk=10×score²`），取低/高风险 pooled 平均 | 风险分 | 每窗口/日/夜 | 5、6 | 全窗 pooled；域失败 NA，见 `risk_transform_domain_flag`/`risk_domain_invalid_n` |
| 20 | 日级风险 | `ADRR`、`ADRR_complete_days`、`adrr_partial_sensitivity_delta`、`adrr_valid_days_n`、`adrr_complete_valid_days_n`、`adrr_day_windows_n` | 对每个与父窗相交的自然日（日窗=交集）独立 70% 覆盖；合格日取 `max(low_risk)+max(high_risk)`；`ADRR`=合格日等权平均；`ADRR_complete_days`=完整自然日均值；`delta=主−完整日` | 无量纲 / 日数 | 患者×父窗；`daily_risk` 行×日 | 7 | 主 ADRR 不用完整日替代；无合格完整日时敏感性 NA 并写原因 |
| 21 | 日级风险明细 | `adrr_daily_max_low`、`adrr_daily_max_high`、`adrr_daily_sum`、`adrr_day_accepted`、`adrr_day_reason`；`day_window_start/end`、`is_partial_day` | 逐自然日交集 `[max(win_start,day00), min(win_end,next00))`；独立 70% 覆盖；计算日极值与接受状态 | 风险值 / bool / 原因 | `daily_risk.csv`：患者×父窗×日 | 7 | 支持截断日 |
| 22 | 变异性·日间配对 | `MODD_mmol_L`、`modd_matched_pairs_n`、`modd_valid_day_pairs_n` | 相邻自然日同规划钟点（差 24h）有效值绝对差；matched pairs 均值；不跨缺失日配对（D1 不配 D3） | mmol/L / 对数 | 每患者×窗口 | 8 | 24h 单窗通常无可配对；覆盖不足正式 MODD NA，配对数留 QC |
| 23 | 变异性·逐日 CGM | `MODD_vs_previous_cgm_day_mmol_L` | 当前 CGM 日与前一 CGM 日精确 24h 配对；两日均需 70% 合格；D1 为空；按旧规划 5min 槽配对（2026-12-15 同意，未来可再讨论） | mmol/L | CGM daily（D1–D14） | 8 | 重复规划槽规则见 QC 表 |
| 24 | 变异性·逐日出院 | `MODD_vs_previous_discharge_day_mmol_L` | 当前出院后日与前一出院后日精确 24h 配对；两日均需合格；D1 为空；pre24h 为空 | mmol/L | 出院后 daily（D1–D14/更晚） | 8 | 与窗内 `MODD_mmol_L` 严格异名 |
| 25 | 动态波动 | `MAGE`、`MAGE_candidate_mmol_L`、`mage_reason`、`mage_candidate_reason` | 移动平均/Service；短 5 点、长 32 点；45/180min gap；全分析窗样本 SD（n−1），幅度严格 `>1SD`；候选峰谷回到清洗原值；长缺口分段按段长加权 | mmol/L / 原因 | 每患者×窗口 | 10 | 正式 `MAGE` 保持 NA（`REFERENCE_NOT_VALIDATED`）；候选值单列，不能互相替代 |
| 26 | 事件·普通低血糖 | `hypo_episode_lt3p9_n`、`hypo_episode_lt3p9_any` | `g<3.9` 连续 ≥15min 启动；`g≥3.9` 连续 ≥15min 恢复；可窗口截断计数 | 次 / 0·1 | 每窗口/日/夜 | 20 | 充分无事件=0；不足 NA |
| 27 | 事件·Level2 | `level2_period_lt3p0_n`、`level2_period_lt3p0_any` | `g<3.0` 连续 ≥15min；`g≥3.0` 连续 ≥15min 恢复 | 次 / 0·1 | 同上 | 23 | 可与普通事件嵌套，不可简单相加 |
| 28 | 事件·延长低血糖 | `extended_hypo_lt3p9_120_n`、`extended_hypo_lt3p9_120_any` | 同一未恢复普通事件内 `g<3.9` 连续 ≥120min 的段；父事件只计 1 次，内部连续段另存 | 次 / 0·1 | 同上 | 21 | 恢复边界遵从普通事件；不称 Level3 |
| 29 | 事件·延长 Level2 | `prolonged_level2_lt3p0_120_n`、`prolonged_level2_lt3p0_120_any` | 同一未恢复 Level2 period 内 `g<3.0` 连续 ≥120min；父 period 只计 1 次 | 次 / 0·1 | 同上 | 21 | 内部连续段另存；不称 Level3 |
| 30 | 事件·持续高血糖 | `prolonged_hyper_gt13p9_120_n`、`prolonged_hyper_gt13p9_120_any` | `g>13.9` 连续 ≥120min 的独立 period；连续高值段结束即结束（不用旧 10.0 恢复阈值） | 次 / 0·1 | 同上 | 22 | 旧含混名停用 |
| 31 | 事件·条件低血糖 | `hypo_cond_lt3p0_n`…`hypo_cond_lt3p8_n`、`hypo_cond_lt3p0_any`…`hypo_cond_lt3p8_any` | 仅由普通 `hypo_episode_lt3p9` 的 nadir 严格 `<3.0…3.8` 派生；阈值 3.0–3.8、步长 0.1；次数与 0/1 异名；累计单调 | 次 / 0·1 | 每窗口/日/夜 | 24 | 阈值用舍入前 nadir；充分无事件=0；不足 NA |
| 32 | 事件·明细与证据 | `event_id`、`event_type`、`event_start`、`event_end`、`duration_min`、`condition_minutes`、`max_continuous_condition_min`、`nadir`、`peak`、`nadir_time`、`peak_time`、`first_observed_time`、`extreme_observed_time`、`left_censored`、`right_censored`、`complete_event_flag`、`censor_reason`、`event_start_period`、`outcome_qualified`、`parent_event_id`、`continuous_low_segments_n`、`continuous_low_segments_json`、`hypo_cond_thresholds` | 事件起止用规划槽时刻；`duration_min=event_end−event_start`；`condition_minutes`=低于阈值支持分钟；`max_continuous_condition_min`=内部连续低值段最大值；`first/extreme_observed_time` 用 cleaned 5min 实际时间戳；父/子段与截断原因见 QC 表 | 见字段 | 患者×窗口×事件 | 20–24 | 截断、NA/gap、嵌套事件分别留证，不可直接相加 |
| 33 | 事件·日夜 | `night_00to06__<事件>_n/_any`、`day_06to24__<事件>_n/_any`、`night_00to06__hypo_cond_lt3pX_n/_any`、`day_06to24__hypo_cond_lt3pX_n/_any`；`event_start_period` | 夜窗 `[00:00,06:00)`、日窗 `[06:00,24:00)` 与研究窗交集内独立重算事件；`event_start_period` 是全天事件起点时段，不替代夜窗独立事件 | 次 / 0·1 | 每父窗×日×夜/日 | 28、29 | 部分夜窗按交集分母；夜窗截断可独立计数 |
| 34 | 日夜·夜间谷值 | `night_nadir`、`night_nadir_time`、`night_nadir_group_start`、`night_nadir_count` | 夜窗覆盖合格后取有效最低值、首次发生时间、组首时刻、达到最低值点数 | mmol/L / 时间 / 次 | `patient_day_night_long`：患者×父窗×日期×夜 | 18 | 覆盖不足/无有效值时 NA，count=0 |
| 35 | 日夜·分时指标 | `night_00to06__*`、`day_06to24__*` 的 `MEAN`、`SD`、`CV_pct`、`GRI`、`global_min`、`P5`、`TIR_pct`、`TNL_pct`、`TAR_pct`、`TAR1_pct`、`TAR2_pct`、`TBR_pct`、`TBR1_pct`、`TBR2_pct`、`TITR_pct`、事件计数等 | 对夜/日交集套用同一 pooled/事件公式；子窗独立 70% 覆盖；TNL 与 TIR 同位置 | 同各指标 | 每父窗×日×时段 | 17 | 交付 slim 子窗字段见 §3 |
| 36 | 日级·清晨代理 | `fasting_cgm_0600` / `cgm_dN__fasting_cgm_0600`；`fasting_expected_points`、`fasting_valid_points`、`fasting_reason` | 每日 `[05:45,06:15)` 完整位于该日且住院期；6 个规划槽；≥4 有效取中位数；否则 NA（`FBS_LT4_OF6`） | mmol/L / 次 / 原因 | `fasting_day.csv`：患者×窗口×日；FBS D1–D14 | 19 | 住院清晨 proxy；不等同实验室 FPG；不用于出院后 daily |
| 37 | 日级·清晨变异 | `fasting_cgm_0600_cv_pct`、`fasting_valid_days_n`、`fasting_cv_reason` | 跨合格清晨（≥2）的日代理中位数，样本 SD/均值×100；`LT2_VALID_DAYS`；窗口覆盖不足 NA | % / 日数 | 每患者×窗口 | 19 | Mode0_Daily 保留该列（单日通常 <2 清晨→NA）；AfterDischarge_Daily 不交付 |
| 38 | ATTD·Full7 | `mean_pump_d1`、`delta_mean_pump_d3_d1`、`mean_pre72h`、`cv_pre72h_pct`、`lbgi_pre72h`、`day_p5_pre24h`、`night_p5_pre24h`；辅助 `mean_pump_d3_qc` | 泵 D1=`[泵开始,+24h)`、D3=`[泵开始+48h,+72h)`（泵停不截断 D1/D3，仅 QC）；`pre72h`=`[出院−72h,出院)`；`pre24h` 日夜各自 P5（线性） | 见各指标 | 每患者；`attd_full7.csv` | 30–32 | 泵停止≤开始/缺失只空泵特征；其他 Full 特征保留 |
| 39 | ATTD·Sparse20 | `target_id`、`window_name`、`window_start/end`、`clock`、`target_time`、`actual_time`、`glucose`、`diff_min`、`matched_source_row`、`candidate_n`、`nearest_candidate_n`、`reason`；候选 `candidate_time`、`glucose`、`source_row`、`distance_min`、`is_nearest` | 20 个目标：CGM D1 4 点 + CGM D3 4 点 + 出院前 72h 三段各 4 点；每日 06:30/11:00/17:30/22:00；所属窗内 ±10min 找 cleaned 5min 有效读数唯一最近点；等距 `TIED_NEAREST`；目标≥出院 `TARGET_AFTER_DISCHARGE` | cleaned 值 / 距离 / 计数 | 每患者×目标；`attd_sparse20_targets.csv`、`attd_sparse20_candidates.csv` | ATTD | cleaned 5min 重建；`matched_source_row`/`source_row` 按 cleaned 行/索引适配 |
| 40 | ATTD·Sparse5 | `sparse_mean_cgm_d1`、`sparse_delta_mean_cgm_d3_d1`、`sparse_mean_pre72h`、`sparse_min_pre72h`、`sparse_cv_pre72h_pct`、`sparse_d1_valid_n`、`sparse_d3_valid_n`、`sparse_pre72h_valid_n`、`sparse_*_reason`、`sparse_protocol` | 由 Sparse20 cleaned 5min 取点派生：D1 4/4、D1+D3 8/8、pre72h 12/12；不满足 NA；不改为逐日采样 | 见各指标 | 每患者；`attd_sparse5.csv` | ATTD | `sparse_protocol=attd_sparse20_v2_20261010` |
| 41 | 日级·逐日行 | CGM daily（D1–D14）与 AfterDischarge daily（pre24h + D1–D14/更晚）逐日复用 pooled/事件/period/ADRR/FBS/MODD/MAGE 计算；`MODD_vs_previous_*`；`global_min`；日级覆盖/原因 | 每个 24h 日窗口独立覆盖/事件；CGM daily 锚定首个有效正血糖时刻，AfterDischarge daily 锚定出院；pre24h 复用 `PRE_DISCHARGE_1D`；日指标复用同一公式 | 见各指标 | 逐日行；Mode0_Daily 14 页；AfterDischarge 15 页；CSV 长表 | — | Mode0_Daily 保留 FBS-CV/窗内 MODD；AfterDischarge 去掉窗内 MODD 与 FBS-CV，增加前一出院日 MODD；所有 TIR 位置含 TNL |
| 42 | 交付·事件可读列 | 低血糖类 `*_n` 后紧邻 `*_times`：`起始时间 - 结束时间 = 当次最低值`，多次 `;` 分隔；`*_events_json`（DRQ） | 由事件事实生成；最低值四位 half-up；条件事件按舍入前阈值成员；仅相应时段覆盖合格的正式事件 | 文本 | Mode 表/两个 daily 页；`Hypoglycemia_Events.csv` | 20–24 | 高血糖无 `_times` 列；空白与 0 次/缺测语义见 QC 表 |
| 43 | 派生·低血糖计数与标志 | `below_1p8_valid_raw_n`、`below_1p8_valid_raw_min`；`min_value_qc_flag` | 窗口内 cleaned 5min 有效正值中 <1.8 的个数/最小值（字段名沿用 `_raw_`）；属数据质量证据，不是临床结局 | 次 / mmol/L / 标志 | 每窗口；`patient_window_metrics`、DRQ | 27 | 与 `below_1p8_valid_count`（行级 QC）区分 |

## 2. 事件规则

| 事件 `event_type` | 启动 | 恢复/结束 | 计数与内部段 |
|---|---|---|---|
| `hypo_episode_lt3p9` | `g<3.9` 真实连续 ≥15min | `g≥3.9` 真实连续 ≥15min | 一次父事件；可窗口截断/左右 censored |
| `level2_period_lt3p0` | `g<3.0` 连续 ≥15min | `g≥3.0` 连续 ≥15min | 可嵌套于普通事件，单独记录 |
| `extended_hypo_lt3p9_120` | 父普通事件内 `g<3.9` 连续 ≥120min | 遵从父普通事件恢复边界 | 同一未恢复父事件只计 1 次；内部每段 ≥120min 存 `continuous_low_segments_*`/父 ID |
| `prolonged_level2_lt3p0_120` | 父 Level2 内 `g<3.0` 连续 ≥120min | 遵从父 Level2 恢复边界 | 同一未恢复 period 只计 1 次；内部连续段分别记录 |
| `prolonged_hyper_gt13p9_120` | `g>13.9` 连续 ≥120min | 连续高值段结束 | 独立 period；旧 10.0 恢复阈值停用；不输出为低血糖事件行 |

共同规则：规划槽支持时长；NA/gap 断开；窗口截断可计数但标 `left_censored`/`right_censored`/`complete_event_flag`；夜窗 `[00:00,06:00)` 独立重算；`hypo_cond` 只用普通父事件 nadir；事件类型/时段/窗口可重叠，**不得直接相加为独立事件总数**。

## 3. 输出资产与字段

| 资产 | 行粒度 | 内容 |
|---|---|---|
| `metric_outputs/patient_window_metrics.csv` | 患者×研究窗 | `RAW_QC`、`COVERAGE`、主指标、事件/条件 counts/any、ADRR/FBS/MODD/MAGE、`below_1p8_valid_raw_*`、TIR/TNL |
| `metric_outputs/patient_day_night_long.csv` | 患者×父窗×日期×夜/日 | pooled/event/period 指标、`is_partial_period`、`night_nadir*` |
| `metric_outputs/event_level_long_table.csv` | 患者×窗口×事件 | 事件明细/极值/截断/父段/观察时刻 |
| `metric_outputs/night_event_level_long_table.csv` | 独立夜窗事件 | 夜窗重新识别的事件，字段同上 |
| `metric_outputs/attd_sparse20_targets.csv` / `attd_sparse20_candidates.csv` | 患者×目标 / 候选 | Sparse20 取点及候选证据（cleaned 5min） |
| `metric_outputs/attd_sparse5.csv` | 患者 | Sparse5 五项、完整数、原因、protocol |
| `metric_outputs/attd_full7.csv` | 患者 | Full7 七项、泵 D3 QC、pre24h 日夜预期/有效/覆盖、各 reason |
| `qc_and_coverage/patient_file_qc.csv` | 患者 | raw QC、source hash/interval/unit、CGM 起点、泵精度/异常、gate |
| `qc_and_coverage/raw_anomalies.csv` / `raw_intervals.csv` | 异常原始行 / 间隔分布 | 原始证据与间隔频数（cleaned 5min 重建） |
| `qc_and_coverage/daily_risk.csv` | 患者×父窗×自然日 | ADRR 日窗口、覆盖、日极值、接受状态/原因 |
| `qc_and_coverage/fasting_day.csv` | 患者×窗口×日 | FBS 日窗口、有效点数、中位数、原因 |
| `logs/patient_status.csv` | 患者 | 状态、错误码、警告、泵 QC |
| 交付 `Mode*` / `Mode0_Daily` / `AfterDischarge_Daily` | 患者×窗口 / 患者×日 | slim 列；TIR 位置同步含 TNL |

### 3.1 32 类之外的字段

- `cv_prop`、`TIR/TAR/TBR/TITR_minutes`、`TNL_pct`/`TNL_minutes`、`time_7p8_10_pct`；
- `GRI_raw`、`hypoglycemia_component`、`hyperglycemia_component`；
- 事件明细、`*_any`、`hypo_cond` 9 档、`*_times`、`*_events_json`；
- 日夜子窗全部指标、`night_nadir*`、`is_partial_period`；
- ADRR 完整日敏感性、日级风险明细；FBS 日值与 CV；MODD 配对计数与逐日版本；
- Full7、Sparse20/Sparse5、`below_1p8_valid_raw_*`；
- `MAGE_candidate_mmol_L`（正式 MAGE 未验收前单列）。

### 3.2 交付 slim 字段

- `Mode0—Mode7` 109 列：CORE + 事件 counts/any + 关键范围/分布/ADRR/FBS/MAGE 候选 + 对应 `_times`；不含 `GRI_raw`、低/高血糖分量、`time_7p8_10_pct`、`cv_prop` 等分析字段。所有含 `TIR_pct` 的交付表同步含 `TNL_pct`。
- `Mode0_Daily` 110 列：Mode slim 指标 + `MODD_vs_previous_cgm_day_mmol_L`。
- `AfterDischarge_Daily` 118 列：pre24h + 14 页；去除窗内 `MODD_mmol_L`、`fasting_cgm_0600_cv_pct`，新增 `MODD_vs_previous_discharge_day_mmol_L`、日夜覆盖/充分标志、`post_discharge_day`、`metric_reason`；每个 sheet 唯一 `global_min`。
- 全量字段保留在 `patient_window_metrics` / `patient_day_night_long` / `event_*` / `attd_*`。

## 4. 旧窗口与 v2.0.1 窗口对照

| CML2.0.0 旧窗口/字段 | v2.0.1 窗口 ID | 说明 |
|---|---|---|
| `all_record` | `DAY_ALL` | `CGM_FULL=[首个有效正血糖时刻, T_last+5min)`；旧起点为首组起点 |
| `inpatient` | `HOSPITALIZATION` | `[入院,出院)` |
| `pre72h` | `PRE_DISCHARGE_3D` | `[出院−72h,出院)` |
| `pre24h` | `PRE_DISCHARGE_1D` | `[出院−24h,出院)`；AfterDischarge daily 复用为“出院前24h”页 |
| `pump_d1` / `pump_d3` | `PUMP_D1` / `PUMP_D3` | `[泵开始,+24h)` / `[泵开始+48h,+72h)`；泵停不截断；缺泵停仍可算 D1/D3；泵停≤泵开始/缺泵开始跳过 |
| `pump_period` | `PUMP` | 泵两端缺失/逆序跳过 |
| `post7d` | `POST_DISCHARGE_7D` | `[出院,出院+168h)` |
| `post_record` | `POST_DISCHARGE_ALL` | `[出院,+∞)`，由数据范围截断 |
| DRQ `cgm_d1_3/1_5/1_7/1_14` | `DAY01_03/05/07/14` | 左闭右开；锚点=首个有效正血糖时刻 |
| DRQ `cgm_d6_11/7_14/9_14` | `DAY06_11/07_14/09_14` | `96–264 / 144–336 / 192–336h` |
| DRQ `cgm_day_n` | `CGM_DAY_01…14` | 固定 14 天，锚点=首个有效正血糖时刻 |
| DRQ `post_discharge_day_n` | `POST_DISCHARGE_DAY_01…N` | 至少 7 天，之后到记录末；末日 24h |
| FBS D1–D14 | 日级子窗 | `[05:45,06:15)`，指标层计算 |

## 5. 已落地、已确认与待实现

### 5.1 window 已落地

- 静态窗口 18 个：原 16 个 + `PUMP_D1`、`PUMP_D3`（新 MODE `PUMP_START_RANGE`）；`PUMP` 与 D1/D3 分开跳过。
- Daily 窗口族：`CGM_DAY` 固定 14 天；`POST_DISCHARGE_DAY` 至少 7 天，`N=max(7, ceil((T_last+5min−D)/24h))`，结束恰在边界不额外加一天。
- CGM 锚点=首个有效正血糖时刻（`value>0` 且有限；无有效正血糖抛 `WindowDataError`）；记录末界=`T_last+5min`。
- `CGM_FULL`/`DAY_ALL` 为 `[首个有效正血糖时刻, T_last+5min)`，按范围选行；`PRE_DISCHARGE_1D` 复用为 pre24h。
- 真实只读 smoke（1583 条）：18 静态 + 14 CGM 日 + 出院后日全部可规划/切片，无异常；约 76 秒；CGM 日 22,162 行；出院后日 13,080 行；1 例首有效正血糖晚于首行（`ZY010002272588`：首行 15:34:22 值 0.0，首有效 15:39:22 值 1.8）；其余 1582 例首行=首有效。
- window 不做覆盖/充分性判断、不丢空窗口；覆盖规则在 `07_qc_inventory.md` §6。

### 5.2 已确认口径

- **数据源**：Sparse20/5、`below_1p8_valid_raw_*`、raw QC、事件 `first/extreme_observed_time` 均按 cleaned 5min 重建；不保留 1 分钟原始行支线；`matched_source_row`/`source_row` 按 cleaned 行/索引适配。
- **过满槽兜底**：1min 过满槽 `ERROR05` 保留为兜底——validate 在 cleaned 5min 上按 5min 槽检查，任一槽 >5 个不同时间戳即报 `CG_OVERFULL_SLOT`（ERROR05 语义），硬错误、不写 Parquet/不入索引，其他文件继续。
- **MODD**：前一日 MODD 按旧规划 5min 槽配对（2026-12-15 同意，未来可再讨论）；重复规划槽按分层规则处理（原 `group_start` 重复报错；cleaned 5min 软错误重复标 NA 并保留证据），详见 QC 表。
- **覆盖**：覆盖/部分覆盖规则归 QC，作为当前候选基线，可先按 `07_qc_inventory.md` §6 实现/测试；后续调整另立裁定。
- **MAGE**：正式 MAGE 保持 NA + `MAGE_candidate_mmol_L` + `MAGE_REFERENCE_VALIDATION`，后续计算时再处理。
- **TNL**：`TNL_pct`/`TNL_minutes` 已确认；TIR 保持 3.9–10.0；TNL 为 3.9–5.6，所有 TIR 位置同步输出。

### 5.3 待实现（指标/QC/交付阶段）

- TNL/TIR 全位置计算、事件引擎、ADRR/FBS/MODD、Full7、Sparse20/5（cleaned 5min）、日/夜子窗、Daily 指标、MAGE 候选；
- raw QC/`below_1p8`/事件观察时间的 cleaned 5min 字段适配；
- 交付 slim 列、`_times`/`_events_json`、`global_min`、manifest/validation；
- CML2.0.0 `ERROR*` 与 validate `RL_*`/`CG_*` 的错误码映射（见 `08_error_and_warning_manual.md`）；
- 当前 `compute/metric`、`event`、`qc`、`export`、`pipeline.py` 仍为占位。

---

*指标定义与字段覆盖 CML2.0.0 的 32 类主指标、事件、ADRR/FBS/MODD/MAGE、Full7、Sparse20/5、TNL、交付 slim 字段；QC/覆盖见 `07_qc_inventory.md`，错误码/警告见 `08_error_and_warning_manual.md`。*
