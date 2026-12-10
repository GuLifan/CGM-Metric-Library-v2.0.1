# -*- coding: utf-8 -*-

# PATH: src/cgmlib/__init__.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-10 LIFANGU
# INTRODUCTION: cgmlib 包入口，暴露版本信息。

"""
    CGM Metric Library 代码包入口。
    当前包含 preprocess 板块；validate_match 与 compute 板块逐步接入。
"""

from __future__ import annotations

from .preprocess.constants import REVISION_DATE, REVISER, VERSION

__version__ = VERSION
__reviser__ = REVISER
__revision_date__ = REVISION_DATE

__all__ = ["__version__", "__reviser__", "__revision_date__"]
