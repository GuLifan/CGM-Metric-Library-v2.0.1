# 计算 window 模块说明

> PATH: src/cgmlib/compute/window/code_guide.md
> VERSION: CGM Metric Library v2.0.1
> LAST UPDATED: 2026-12-15 LIFANGU

## 1. 范围

window 模块只负责：

1. 读取 SQLite 六列索引与对应 CGM Parquet；
2. 从 SQLite 字段、CGM 首个有效正血糖时刻与最后一行构造时间锚点；
3. 按 MODE 把静态窗口与 Daily 窗口族解析成时间边界；
4. 按边界选出 CGM 数据行索引（单调二分、非单调线性扫描）。

window 不计算指标、不写 QC 报告、不提供独立 CLI；等 compute 主流程接入后统一调用。
**覆盖、部分覆盖、无数据行、NA/0 等规则属于 QC 层，不在 window 层判断或丢弃数据**；
规则记录在 `docs/07_qc_inventory.md` §6（覆盖规则为当前候选基线，可先实现/测试）。

## 2. MODE（按计算原理归类）

| MODE | 锚点 | 边界语义 |
|---|---|---|
| `CGM_FIRST_RANGE` | 首个有效正血糖时刻 `T_first` | `[T_first + start, T_first + end)` |
| `CGM_FULL` | 首个有效正血糖 / 记录末界 | `[T_first, T_last + 5min)`，按时间范围选中全部行 |
| `DISCHARGE_RANGE` | 出院时间 | `[T_disch + start, T_disch + end)`，任一端可为空（无界） |
| `HOSPITAL` | 入院/出院 | `[T_adm, T_disch)` |
| `PUMP` | 泵开始/结束 | `[T_pump_s, T_pump_e)`；泵两端任一缺失或逆序跳过 |
| `PUMP_START_RANGE` | 泵开始 | `[T_pump_s + start, T_pump_s + end)`；用于 Full7 泵 D1/D3，泵停不截断 |

边界约定：

- 有限窗口：**左闭右开**；
- CGM 锚点：**首个有效正血糖时刻**（`value > 0` 且有限），不是文件首行；
  没有有效正血糖时 `build_anchors` 抛 `WindowDataError`；
- 记录末界：`T_last + 5min`（旧 CML2.0.0 末组支持终点），不是单纯最后一行；
- `CGM_FULL`：`[首个有效正血糖时刻, T_last + 5min)`，按时间范围选中全部行，避免非单调文件漏行；
- `PUMP_D1`：`[泵开始, 泵开始+24h)`；`PUMP_D3`：`[泵开始+48h, 泵开始+72h)`；
  泵停止缺失不阻断 D1/D3；泵停止≤泵开始按泵异常跳过；
- 无界窗口：`(-∞, end)` 或 `[start, +∞)`；
- 不插值、不补点、不去重；软错误文件原样参与筛选。

## 3. 默认窗口（`configs/compute.yaml`）

### 3.1 静态窗口（18 个）

| 窗口 ID | MODE | 参数（小时） |
|---|---|---|
| DAY01_03 | CGM_FIRST_RANGE | 0 → 72 |
| DAY01_05 | CGM_FIRST_RANGE | 0 → 120 |
| DAY01_07 | CGM_FIRST_RANGE | 0 → 168 |
| DAY01_14 | CGM_FIRST_RANGE | 0 → 336 |
| DAY06_11 | CGM_FIRST_RANGE | 96 → 264 |
| DAY07_14 | CGM_FIRST_RANGE | 144 → 336 |
| DAY09_14 | CGM_FIRST_RANGE | 192 → 336 |
| DAY_ALL | CGM_FULL | — |
| PRE_DISCHARGE_3D | DISCHARGE_RANGE | -72 → 0 |
| PRE_DISCHARGE_1D | DISCHARGE_RANGE | -24 → 0 |
| PRE_DISCHARGE_ALL | DISCHARGE_RANGE | null → 0 |
| HOSPITALIZATION | HOSPITAL | — |
| POST_DISCHARGE_3D | DISCHARGE_RANGE | 0 → 72 |
| POST_DISCHARGE_7D | DISCHARGE_RANGE | 0 → 168 |
| POST_DISCHARGE_ALL | DISCHARGE_RANGE | 0 → null |
| PUMP | PUMP | — |
| PUMP_D1 | PUMP_START_RANGE | 0 → 24（Full7 D1） |
| PUMP_D3 | PUMP_START_RANGE | 48 → 72（Full7 D3） |

### 3.2 Daily 窗口族（`daily_windows`）

| 系列 ID | 锚点 | 天数规则 | 窗口 ID |
|---|---|---|---|
| CGM_DAY | 首个有效正血糖 | 固定 14 天，`[T0+24(n-1)h, T0+24n h)` | CGM_DAY_01 … CGM_DAY_14 |
| POST_DISCHARGE_DAY | 出院 | `N = max(7, ceil((T_last+5min − D)/24h))`；结束恰在边界不额外加一天 | POST_DISCHARGE_DAY_01 … _0N |

- `PRE_DISCHARGE_1D` 仍为静态窗口，供 AfterDischarge daily 的“出院前24h”页复用；
- Daily 由 `plan_daily_windows` 展开为普通 `WindowBounds`，并携带 `family_id`、`parent_window_id`、`day_index`；
- 每例固定生成 CGM 14 天；出院后至少 7 天，之后按记录末界延伸；
  无数据日也生成窗口，由指标/QC 层保留行并判断覆盖，不在 window 层丢弃；
- CGM daily 行与出院后 daily 行的指标适用集、前一日 MODD 的 planned-slot 配对规则在指标计算阶段实现
  （配对键已同意按“规划槽”，未来可能再讨论；本文标记为待确认/可讨论点）。

## 4. 读取与锚点

- SQLite 只读取 `cgm_index` 六列，不改表结构；
- 每个 `p_file_relative_path` 对应 Parquet **只加载一次**，同时读出 timestamp/value；
- `cgm_first` = 首个 `value > 0` 且有限的时间戳；没有则 `WindowDataError`；
- `cgm_last` = 最后一行时间戳；`cgm_record_end` = `cgm_last + 5min`；
- `admission`/`discharge`/`pump_start`/`pump_end` 取 SQLite 字段并解析为 `datetime`；
- 泵两端独立解析：缺泵停止不阻断 `PUMP_D1`/`PUMP_D3`，但 `PUMP` 整段跳过；
- 泵字段缺失：窗口 `skipped=True`、`skip_reason=MISSING_PUMP`；
  `plan_windows` 只写 INFO 日志，**不写 WARNING/ERROR**；
- 泵区间无效（start >= end）：`skip_reason=INVALID_PUMP_RANGE`，同样只记 INFO。

## 5. 切片

- 单调递增序列：`bisect_left` / `bisect_right` 直接得到连续区间；
- 非单调序列：线性扫描，按时间戳判断，避免二分误选；
- 切片只保存行索引，不复制整段数据；
- `selected_arrays(series, selection)` 才取出当前窗口的 `(timestamps, values)`；
- `CGM_FULL` 现在按 `[首个有效正血糖, 记录末界)` 筛选，不再无条件 `select_all`；
  当前真实数据首行有效，因此仍覆盖全部行。

## 6. 主要 API

```python
from cgmlib.compute.window.anchors import load_index_records, load_window_context
from cgmlib.compute.window.planner import plan_windows, plan_daily_windows
from cgmlib.compute.window.slicer import slice_windows, selected_arrays
from cgmlib.compute.window.spec import load_window_specs, load_daily_specs

specs = load_window_specs("configs/compute.yaml")
daily_specs = load_daily_specs("configs/compute.yaml")
for record in load_index_records(index_path):
    anchors, series = load_window_context(data_root, record)  # 每个文件读一次
    bounds = plan_windows(specs, anchors)                     # 18 个静态窗口
    daily_bounds = plan_daily_windows(daily_specs, anchors)   # CGM_DAY 14 + 出院后 N
    slices = slice_windows(series, bounds + daily_bounds)     # 行索引
    for item in slices:
        timestamps, values = selected_arrays(series, item.selection)
```

## 7. 性能说明

- 一条索引记录只读一次 Parquet、解析一次锚点；
- 18 个静态窗口 + 14 个 CGM 日 + N 个出院后日共享同一份内存序列；
- 2026-12-15 真实只读 smoke：1583 条记录 ×（18 静态 + 14 CGM 日 + 出院后日）约 76 秒（单进程，含 5,725,180 行读取与切片）；
  CGM 日共 22,162 行（1583×14），出院后日共 13,080 行；无异常；1 例首有效正血糖晚于首行（ZY010002272588：首行 15:34:22 值为 0.0，首有效 15:39:22 值为 1.8）；
- 后续 compute 主流程可按索引行并行（每个 worker 独立读一个 Parquet）；窗口函数保持纯函数，无全局状态；
- 覆盖不足/空窗口的统计与策略在指标/QC 阶段处理。

## 8. 测试

```powershell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests/unit -p "test_compute_window.py" -v
python -m unittest discover -s tests/integration -p "test_compute_window.py" -v
```

覆盖：18 个默认窗口配置、Daily 族配置、非法配置、6 个 MODE 边界、左闭右开、无界、
CGM_FULL 记录范围、非单调线性扫描、泵缺失/逆序/缺停止、PUMP_D1/D3、首有效正血糖锚点、
T_last+5min、Daily 展开与记录末界、SQLite+Parquet 集成。

## 9. window 层明确不做的事

- 不计算 70% 覆盖率/充分性、部分日/夜、无数据日原因、NA/0 语义；
- 不判断 ADRR 日级、FBS 4/6、事件截断/资格；
- 不实现前一日 MODD、FBS、日夜指标或 TNL/TIR 等指标；
- 以上由指标/QC 层实现；覆盖规则见 `docs/07_qc_inventory.md` §6。
