# -*- coding: utf-8 -*-

# PATH: src/cgmlib/preprocess/phase.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-08 LIFANGU
# INTRODUCTION: SPIKE/HOLD 风格与报告相位判定。

"""
    1 分钟导出的 SPIKE/HOLD 风格与报告相位（row_index % 5）判定。
    使用行索引而非钟表分钟，以抵抗设备时钟跳变。
"""

from __future__ import annotations

from . import constants as C
from ..core.errors import FileProcessError
from .models import PhaseResult


# 对一组行索引求 i%5 的众数与集中度；用于 SPIKE 正读数或 HOLD 值变化行
def _mode_phase(indices: list[int]) -> tuple[int | None, float, int]:
    if not indices:
        return None, 0.0, 0
    counts: dict[int, int] = {}
    for index in indices:
        residue = index % 5
        counts[residue] = counts.get(residue, 0) + 1
    # 并列时取较小相位，保证结果确定
    phase = max(counts, key=lambda key: (counts[key], -key))
    return phase, counts[phase] / len(indices), counts[phase]


# 判定 1 分钟文件风格与报告相位；无法判定时抛出文件级异常（由 pipeline 记录并丢弃）
def detect_phase(values: tuple[float | None, ...], min_concentration: float) -> PhaseResult:
    finite_indices = [index for index, value in enumerate(values) if value is not None]
    if not finite_indices:
        raise FileProcessError(C.STATUS_DISCARDED_NO_GLUCOSE, "文件没有可解析的血糖数值")
    positives = [index for index in finite_indices if values[index] is not None and values[index] > 0]
    if not positives:
        # 全 0（或全负值）的 1 分钟文件在 pipeline 中已被提前丢弃；此处保留防御性检查
        raise FileProcessError(
            C.STATUS_DISCARDED_ALL_ZERO, "文件没有正读数（全部为 0、负值或不可解析）"
        )
    zero_count = sum(1 for index in finite_indices if values[index] == 0)
    zero_fraction = zero_count / len(finite_indices)

    # 值变化行：相邻两个可解析且数值不同的行；HOLD 风格的报告边界就在这些行
    changes: list[int] = []
    for index in range(1, len(values)):
        previous_value = values[index - 1]
        current_value = values[index]
        if previous_value is not None and current_value is not None and current_value != previous_value:
            changes.append(index)

    # SPIKE 的零值占比约 0.8；HOLD 几乎无 0 值。阈值 0.5 足以区分本数据集两种导出。
    style = "SPIKE" if zero_fraction >= 0.5 else "HOLD"
    evidence = positives if style == "SPIKE" else changes
    # HOLD 且整段数值恒定（没有任何变化行）时，用首个正读数行作为唯一报告边界
    if not evidence and style == "HOLD":
        evidence = [positives[0]]
    phase, concentration, _ = _mode_phase(evidence)
    if phase is None or concentration < min_concentration:
        raise FileProcessError(
            C.STATUS_DISCARDED_PHASE,
            f"报告相位无法可靠判定（风格={style}，集中度={concentration:.3f}，"
            f"阈值={min_concentration}）",
        )
    return PhaseResult(
        style=style,
        phase_index=phase,
        concentration=concentration,
        positives=len(positives),
        changes=len(changes),
        zero_fraction=zero_fraction,
    )
