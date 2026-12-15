# 总计算块说明

> PATH: src/cgmlib/compute/code_guide.md
> VERSION: CGM Metric Library v2.0.1
> LAST UPDATED: 2026-12-15 LIFANGU

## 1. 当前进度

| 子模块 | 状态 | 说明 |
|---|---|---|
| `window/` | **已实现** | 时间窗口 MODE、锚点、边界解析与切片；详见 `window/code_guide.md` |
| `event/` | 占位 | 事件检测待实现 |
| `metric/` | 占位 | 指标定义/计算待实现 |
| `qc/` | 占位 | 覆盖/空窗口等 QC 与报告待实现 |
| `export/` | 占位 | 导出与打包待实现 |
| `pipeline.py` | 占位 | compute 主流程待接入 window 并串联后续模块 |

## 2. window 模块摘要（2026-12-15 更新）

- 6 个 MODE：`CGM_FIRST_RANGE`、`CGM_FULL`、`DISCHARGE_RANGE`、`HOSPITAL`、`PUMP`、`PUMP_START_RANGE`；
- 默认 18 个静态窗口（新增 Full7 的 `PUMP_D1`、`PUMP_D3`），另有 `CGM_DAY`（14 天）与 `POST_DISCHARGE_DAY`（至少 7 天到记录末）两个 Daily 窗口族；
- CGM 锚点=首个有效正血糖时刻；记录末界=`T_last+5min`；有限窗口 `[start, end)` 左闭右开；`CGM_FULL` 取 `[首个有效正血糖, T_last+5min)` 范围内的全部行；
- 泵缺失/逆序跳过泵窗口，只记 INFO，不报 WARNING/ERROR；缺泵停止不阻断 `PUMP_D1/D3`；
- 覆盖/部分覆盖规则归 QC（见 `docs/07_qc_inventory.md` §6），window 层不做覆盖判断、不丢弃空/不足窗口；
- 指标/事件/QC/export/pipeline 仍为占位；TNL、TIR、Sparse、Daily 指标等将在指标阶段实现（见 `docs/06_metric_inventory.md`）。

完整说明见 [window/code_guide.md](window/code_guide.md)。
