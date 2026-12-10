# -*- coding: utf-8 -*-

# PATH: preprocess/src/errors.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-08 LIFANGU
# INTRODUCTION: 异常分级：批次级错误终止整批，文件级错误记录后继续。

"""
    异常分级：ConfigError 终止整批；FileProcessError 记录后继续下一文件。
"""

from __future__ import annotations


class PreprocessError(Exception):
    """预处理所有自定义异常的基类；便于入口统一捕获。"""


class ConfigError(PreprocessError):
    """批次级错误：配置非法、目录不存在、输出与输入路径重叠等。

    这类错误不允许继续运行（继续只会产生不可信结果），由入口捕获后退出。
    """


class FileProcessError(PreprocessError):
    """文件级错误：单个原始文件无法处理或按规则被丢弃。

    status_code 使用 constants 中的 DISCARDED_* 状态码；
    message 必须是可直接写入日志的中文原因（含必要定位信息）。
    """

    # 保存状态码与原因，供 pipeline 组装 FileOutcome 与写日志
    def __init__(self, status_code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message
