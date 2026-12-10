# -*- coding: utf-8 -*-

# PATH: preprocess/src/log_setup.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-08 LIFANGU
# INTRODUCTION: 每批一个日志文件（文件 + 控制台双输出）。

"""
    每批一个日志文件（文件 + 控制台双输出），并写运行头信息。
    命名：preprocess_<批次名>_<运行时间戳>.log。
"""

from __future__ import annotations

import logging
import platform
import re
import sys
from datetime import datetime
from pathlib import Path

from . import constants as C
from .config import BatchConfig, PreprocessConfig

# 日志格式：时间 | 级别 | 消息；时间精确到秒即可
_LOG_FORMAT = "%(asctime)s | %(levelname)-7s | %(message)s"
_LOG_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


# 生成整次运行共用的时间戳（同时用于各批日志文件名，保证同一次运行一致）
def make_run_stamp(moment: datetime | None = None) -> str:
    now = moment or datetime.now()
    return now.strftime("%Y%m%d_%H%M%S")


# 清洗批次名中的路径非法字符，确保日志文件名在 Windows 上合法
def sanitize_log_name(name: str) -> str:
    return re.sub(r"[^\w.\-]+", "_", name, flags=re.UNICODE)


# 为单个批次创建独立 logger；日志目录不存在时自动创建
def create_batch_logger(
    batch_name: str, logs_dir: Path, run_stamp: str
) -> tuple[logging.Logger, Path]:
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_path = logs_dir / f"preprocess_{sanitize_log_name(batch_name)}_{run_stamp}.log"
    logger = logging.getLogger(f"preprocess.src.{sanitize_log_name(batch_name)}.{run_stamp}")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    # 同一进程内重复运行时，先清理旧 handler，避免日志重复写入
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    formatter = logging.Formatter(_LOG_FORMAT, datefmt=_LOG_DATE_FORMAT)
    # 文件输出（UTF-8；覆盖写，配合每次运行唯一的时间戳）
    file_handler = logging.FileHandler(log_path, mode="w", encoding="utf-8")
    file_handler.setFormatter(formatter)
    file_handler.setLevel(logging.INFO)
    logger.addHandler(file_handler)
    # 控制台输出：批处理时也能实时看到进度
    console_handler = logging.StreamHandler(stream=sys.stdout)
    console_handler.setFormatter(formatter)
    console_handler.setLevel(logging.INFO)
    logger.addHandler(console_handler)
    return logger, log_path


# 写日志运行头：运行信息 + 三个路径 + 批次来源说明（SPEC 5.2 第 1、2 项）
def log_run_header(
    logger: logging.Logger, config: PreprocessConfig, batch: BatchConfig, run_stamp: str
) -> None:
    logger.info("=" * 78)
    logger.info("CGM 数据预处理运行开始")
    logger.info("运行时间戳      : %s", run_stamp)
    logger.info("程序版本        : CGM Metric Library v%s", C.VERSION)
    logger.info("Python 版本     : %s", sys.version.split()[0])
    logger.info("操作系统        : %s", platform.platform())
    logger.info("配置文件        : %s", config.config_path)
    logger.info("原始数据根目录  : %s", config.untreated_files_path)
    logger.info("清洗结果根目录  : %s", config.cleaned_files_path)
    logger.info("日志目录        : %s", config.preprocess_logs_path)
    logger.info("-" * 78)
    logger.info("当前批次        : %s", batch.name)
    logger.info("批次子目录      : %s", batch.subdir)
    logger.info("批次来源说明    : %s", batch.description or "（未填写）")
    if batch.expected_cadence_seconds:
        logger.info("预期采样节奏    : %s 秒", batch.expected_cadence_seconds)
    logger.info(
        "规则参数        : 有效行下限=%s；相位集中度=%s；多值块比例=%s；"
        "多值策略=%s；时钟策略=%s；数值小数位=%s；并行数=%s",
        config.valid_row_min,
        config.phase_min_concentration,
        config.multi_value_max_ratio,
        config.multi_value_policy,
        config.clock_policy,
        config.value_decimals,
        config.max_workers,
    )
    logger.info("-" * 78)


# 关闭并解绑 logger 的全部 handler（批次结束后调用，释放日志文件句柄）
def close_logger(logger: logging.Logger) -> None:
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
