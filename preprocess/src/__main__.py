# -*- coding: utf-8 -*-

# PATH: preprocess/src/__main__.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-08 LIFANGU
# INTRODUCTION: 命令行入口：读取配置、逐批预处理并输出控制台汇总。

"""
    命令行入口：读取 preprocess_config.yaml → 校验 → 逐批预处理 → 控制台汇总。
    退出码：0 全部批次处理完成；2 配置或批次级运行错误。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import constants as C
from .batch_runner import run_all_batches
from .config import load_config
from .errors import ConfigError, PreprocessError
from .log_setup import make_run_stamp

# 默认配置文件：preprocess/preprocess_config.yaml（src 的上一级目录）
_DEFAULT_CONFIG = Path(__file__).resolve().parents[1] / "preprocess_config.yaml"


# 打印运行开始横幅（控制台可见的输入/输出/日志路径摘要）
def _print_banner(config) -> None:
    print("=" * 78)
    print(f"CGM 数据预处理（CGM Metric Library v2.0.1）")
    print(f"修订人    : {C.REVISER}    修订时间: {C.REVISION_DATE}")
    print(f"配置文件  : {config.config_path}")
    print(f"原始数据  : {config.untreated_files_path}")
    print(f"清洗输出  : {config.cleaned_files_path}")
    print(f"日志目录  : {config.preprocess_logs_path}")
    print(f"批次数量  : {len(config.batches)}")
    for batch in config.batches:
        print(f"  - {batch.name}: {batch.subdir}（{batch.description or '无来源说明'}）")
    print("=" * 78)


# 打印全部批次汇总（控制台最终结果）
def _print_summary(summaries) -> None:
    print("=" * 78)
    print("预处理完成，汇总如下：")
    total_files = total_output = total_discarded = total_skipped = 0
    total_rows_input = total_rows_output = 0
    for item in summaries:
        print(
            f"  {item.batch_name}: 文件 {item.files_total}（输出 {item.files_output} / "
            f"丢弃 {item.files_discarded} / 跳过 {item.files_skipped}），"
            f"输入行 {item.rows_input} → 输出行 {item.rows_output}，"
            f"耗时 {item.duration_s:.1f} s"
        )
        print(f"    日志: {item.log_path}")
        total_files += item.files_total
        total_output += item.files_output
        total_discarded += item.files_discarded
        total_skipped += item.files_skipped
        total_rows_input += item.rows_input
        total_rows_output += item.rows_output
    print(
        f"合计: 文件 {total_files}（输出 {total_output} / 丢弃 {total_discarded} / "
        f"跳过 {total_skipped}），输入行 {total_rows_input} → 输出行 {total_rows_output}"
    )
    print("=" * 78)


# 命令行主函数：参数解析 → 配置校验 → 运行 → 返回退出码
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="CGM 数据预处理（1 分钟导出归一化为 5 分钟）")
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help=f"配置文件路径（默认：{_DEFAULT_CONFIG}）",
    )
    args = parser.parse_args(argv)
    config_path = args.config if args.config is not None else _DEFAULT_CONFIG
    try:
        config = load_config(Path(config_path))
    except ConfigError as exc:
        print(f"[配置错误] {exc}", file=sys.stderr)
        return 2
    _print_banner(config)
    run_stamp = make_run_stamp()
    print(f"运行时间戳: {run_stamp}（日志文件按该时间戳命名）")
    try:
        summaries = run_all_batches(config, run_stamp)
    except ConfigError as exc:
        print(f"[配置错误] {exc}", file=sys.stderr)
        return 2
    except PreprocessError as exc:
        print(f"[运行错误] {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001 - 入口统一兜底，避免启动脚本闪退无信息
        print(f"[未预期错误] {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    _print_summary(summaries)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
