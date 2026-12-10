# -*- coding: utf-8 -*-

# PATH: src/cgmlib/core/logging.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-10 LIFANGU
# INTRODUCTION: 统一日志初始化与释放。

"""
    统一日志：按任务创建"文件 + 控制台"双输出 logger，任务结束释放句柄。
    日志文件名由调用方给出前缀与运行时间戳，便于一次运行内多批次区分。
"""

from __future__ import annotations

import logging
import re
import sys
from datetime import datetime
from pathlib import Path

_LOG_FORMAT = "%(asctime)s | %(levelname)-7s | %(message)s"
_LOG_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


# 生成整次运行共用的时间戳（同一次运行内各日志文件名一致）
def make_run_stamp(moment: datetime | None = None) -> str:
    now = moment or datetime.now()
    return now.strftime("%Y%m%d_%H%M%S")


# 清洗名称中的路径非法字符，确保日志文件名在 Windows 上合法
def sanitize_name(name: str) -> str:
    return re.sub(r"[^\w.\-]+", "_", name, flags=re.UNICODE)


# 创建一个任务的 logger（文件 + 控制台）；目录不存在时自动创建
def create_batch_logger(
    batch_name: str, logs_dir: Path, run_stamp: str, prefix: str = "preprocess"
) -> tuple[logging.Logger, Path]:
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_path = logs_dir / f"{prefix}_{sanitize_name(batch_name)}_{run_stamp}.log"
    logger = logging.getLogger(f"cgmlib.{sanitize_name(prefix)}.{sanitize_name(batch_name)}.{run_stamp}")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    # 同一进程内重复运行时，先清理旧 handler，避免日志重复写入
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    formatter = logging.Formatter(_LOG_FORMAT, datefmt=_LOG_DATE_FORMAT)
    file_handler = logging.FileHandler(log_path, mode="w", encoding="utf-8")
    file_handler.setFormatter(formatter)
    file_handler.setLevel(logging.INFO)
    logger.addHandler(file_handler)
    console_handler = logging.StreamHandler(stream=sys.stdout)
    console_handler.setFormatter(formatter)
    console_handler.setLevel(logging.INFO)
    logger.addHandler(console_handler)
    return logger, log_path


# 关闭并解绑 logger 的全部 handler（任务结束后调用，释放日志文件句柄）
def close_logger(logger: logging.Logger) -> None:
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
