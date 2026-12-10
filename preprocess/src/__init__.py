# -*- coding: utf-8 -*-

# PATH: preprocess/src/__init__.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-08 LIFANGU
# INTRODUCTION: 包入口，暴露版本信息。

"""
    CGM 数据预处理包（preprocess/src）。
    对外只暴露版本信息；实际入口为在 preprocess 目录执行 `python -m src`。
"""

from __future__ import annotations

from .constants import REVISION_DATE, REVISER, VERSION

__version__ = VERSION
__reviser__ = REVISER
__revision_date__ = REVISION_DATE

__all__ = ["__version__", "__reviser__", "__revision_date__"]
