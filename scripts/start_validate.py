# -*- coding: utf-8 -*-

# PATH: scripts/start_validate.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-12 LIFANGU
# INTRODUCTION: 一键启动合法性校验：request list → CGM 检查 → Parquet → SQLite 索引。

"""
    合法性校验阶段启动入口：
        1) 读取 configs/validate.yaml（可用 --config/--data-root/--request-list 覆盖）；
        2) 在 <data_root>/<output_root>/<request_stem>/ 下创建 parquet/logs/qc/reports；
        3) 校验 request list 与每个 CGM CSV；
        4) 合法文件转 Parquet，最后生成六列 SQLite 索引；
        5) 写 validation_report.csv、qc_summary.json、manifest.json 与控制台汇总。

    用法：
        python scripts/start_validate.py
        python scripts/start_validate.py --config configs/validate.yaml
        python scripts/start_validate.py --data-root D:/path/to/CML_DATA_ROOT_local

    退出码：0 成功（可有 WARNING / 保留型 ERROR）；2 配置/结构性/无可用记录等致命问题。
"""

from __future__ import annotations

import argparse
import sys
import traceback
from pathlib import Path

# 仓库根与源码目录：保证未安装时也可直接运行
REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from cgmlib.core.errors import CgmlibError, ConfigError, FileProcessError  # noqa: E402
from cgmlib.core.io import ensure_dir  # noqa: E402
from cgmlib.core.logging import close_logger, create_batch_logger, make_run_stamp  # noqa: E402
from cgmlib.core.quality import QcCollector  # noqa: E402
from cgmlib.validate import rules as R  # noqa: E402
from cgmlib.validate.config import ValidateConfig, load_config  # noqa: E402
from cgmlib.validate.pipeline import ValidationRunResult, run_validation  # noqa: E402
from cgmlib.validate.report import (  # noqa: E402
    write_config_snapshot,
    write_manifest,
    write_soft_error_qc,
    write_validation_report,
)

_DEFAULT_CONFIG = REPO_ROOT / "configs" / "validate.yaml"


# 打印运行开始横幅
def _print_banner(config: ValidateConfig) -> None:
    print("=" * 78)
    print("CGM 合法性校验与索引生成（CGM Metric Library v2.0.1）")
    print(f"修订人    : {R.REVISER}    修订时间: {R.REVISION_DATE}")
    print(f"配置文件  : {config.config_path}")
    print(f"数据根    : {config.data_root}")
    print(f"request   : {config.request_list_path}")
    print(f"输出目录  : {config.run_dir}")
    print(f"Parquet   : {config.parquet_root}")
    print(f"索引      : {config.index_path}")
    print(f"5 分钟容差: ±{config.cadence_tolerance_seconds} 秒；最少行数 {config.min_rows}")
    print("=" * 78)


# 打印最终统计
def _print_summary(result: ValidationRunResult, fatal: bool, fatal_message: str) -> None:
    print("=" * 78)
    if fatal:
        print(f"合法性校验未通过：{fatal_message}")
        print("-" * 78)
    print("合法性校验完成，统计如下：")
    for key, value in result.counts.items():
        print(f"  {key:22s}: {value}")
    if result.index_path is not None:
        print(f"  索引文件               : {result.index_path}")
    else:
        print("  索引文件               : 未生成（没有可用记录）")
    print(f"  耗时（秒）             : {result.duration_s:.1f}")
    print("=" * 78)


# 入口主函数
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="CGM 合法性校验：request list → Parquet → SQLite 索引")
    parser.add_argument("--config", type=Path, default=_DEFAULT_CONFIG, help="配置文件路径")
    parser.add_argument("--data-root", type=Path, default=None, help="覆盖配置中的数据根")
    parser.add_argument("--request-list", type=Path, default=None, help="覆盖配置中的 request list 路径")
    args = parser.parse_args(argv)

    try:
        config = load_config(
            args.config,
            data_root_override=args.data_root,
            request_list_override=args.request_list,
        )
    except ConfigError as exc:
        print(f"[配置错误] {exc}", file=sys.stderr)
        return 2

    for directory in (
        config.run_dir,
        config.parquet_root,
        config.logs_dir,
        config.qc_dir,
        config.reports_dir,
    ):
        ensure_dir(directory)

    run_stamp = make_run_stamp()
    logger, log_path = create_batch_logger(
        config.request_stem, config.logs_dir, run_stamp, prefix="validate"
    )
    # QC JSONL 每次运行重新生成，避免追加历史记录
    qc_path = config.qc_dir / "qc_records.jsonl"
    qc_path.unlink(missing_ok=True)
    qc = QcCollector(qc_path)
    _print_banner(config)

    result = ValidationRunResult(rows=[], outcomes=[], index_path=None)
    fatal = False
    fatal_message = ""
    try:
        config_snapshot = write_config_snapshot(config, run_stamp)
        result = run_validation(config, logger, qc)
        if result.index_path is None:
            fatal = True
            fatal_message = "没有任何 request 记录同时通过字段校验、CGM 校验并成功生成 Parquet"
            logger.error(fatal_message)
            qc.emit("fatal", {"status": R.NO_USABLE_ROWS, "severity": R.SEVERITY_ERROR, "message": fatal_message})
    except FileProcessError as exc:
        fatal = True
        fatal_message = exc.message
        logger.error("合法性校验终止：%s（%s）", exc.message, exc.status_code)
        qc.emit(
            "fatal",
            {"status": exc.status_code, "severity": R.SEVERITY_ERROR, "message": exc.message},
        )
    except CgmlibError as exc:
        fatal = True
        fatal_message = str(exc)
        logger.error("合法性校验终止：%s", fatal_message)
        qc.emit("fatal", {"status": "CGMLIB_ERROR", "severity": R.SEVERITY_ERROR, "message": fatal_message})
    except Exception as exc:  # noqa: BLE001 - 入口统一兜底
        fatal = True
        fatal_message = f"{type(exc).__name__}: {exc}"
        logger.error("未预期错误：%s\n%s", fatal_message, traceback.format_exc())
        qc.emit(
            "fatal",
            {"status": "UNEXPECTED_ERROR", "severity": R.SEVERITY_ERROR, "message": fatal_message},
        )

    # 无论是否致命，都写出报告/QC 汇总/manifest，便于排查
    report_path = None
    try:
        config_snapshot = config.reports_dir / f"config_snapshot_{run_stamp}.yaml"
        if not config_snapshot.exists():
            config_snapshot = write_config_snapshot(config, run_stamp)
        report_path = write_validation_report(config, result)
        soft_qc_paths = write_soft_error_qc(config, result)
        qc.write_summary(
            config.qc_dir / "qc_summary.json",
            {
                "stage": "validate",
                "run_stamp": run_stamp,
                "fatal": fatal,
                "fatal_message": fatal_message,
                "counts": result.counts,
                "duration_s": round(result.duration_s, 3),
            },
        )
        manifest_path = write_manifest(
            config,
            result,
            run_stamp=run_stamp,
            log_path=log_path,
            qc_records=len(qc),
            config_snapshot=config_snapshot,
            fatal=fatal,
            fatal_message=fatal_message,
        )
        logger.info("报告: %s", report_path)
        logger.info("软错误 CGM QC: %s", soft_qc_paths[1])
        logger.info("QC  : %s", qc_path)
        logger.info("清单: %s", manifest_path)
    except Exception as exc:  # noqa: BLE001 - 报告失败不应掩盖主校验结果
        logger.error("写出报告/QC/manifest 失败：%s\n%s", exc, traceback.format_exc())
        fatal = True
        fatal_message = f"报告写出失败：{type(exc).__name__}: {exc}"

    _print_summary(result, fatal, fatal_message)
    close_logger(logger)
    print(f"日志: {log_path}")
    print(f"QC  : {qc_path}")
    return 0 if not fatal and result.index_path is not None else 2


if __name__ == "__main__":
    raise SystemExit(main())
