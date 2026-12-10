# -*- coding: utf-8 -*-

# PATH: src/cgmlib/core/errors.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-10 LIFANGU
# INTRODUCTION: 统一异常分级与错误码。

"""
    统一异常分级：配置错误、文件级处理错误与未预期错误。
    三个板块共用；文件级错误由调用方转换为结构化结果，不中断整批。
"""

from __future__ import annotations


class CgmlibError(Exception):
    """所有业务异常基类。"""


class ConfigError(CgmlibError):
    """配置缺失、路径非法或参数越界。"""


class FileProcessError(CgmlibError):
    """单个文件处理失败，携带状态码与可读原因。"""

    # 构造文件级错误：status_code 供日志/QC 统计使用
    def __init__(self, status_code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message
