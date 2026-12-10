# -*- coding: utf-8 -*-

# PATH: scripts/start_preprocess.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-10 LIFANGU
# INTRODUCTION: 一键启动预处理板块：读配置、建任务目录、逐批预处理并写 manifest。

"""
    预处理板块启动入口：
        1) 读取 configs/preprocess.yaml（可用 --config/--data-root 覆盖）；
        2) 在 01_database/_meta/ 下创建本次任务目录（configs/logs/qc）；
        3) 调用 cgmlib.preprocess.pipeline.run_preprocess 逐批处理；
        4) 写 manifest.json、checksums.sha256 与控制台汇总。

    用法：
        python scripts/start_preprocess.py
        python scripts/start_preprocess.py --config configs/preprocess.yaml --batch CGMOriginalDataAll_260331
        python scripts/start_preprocess.py --data-root D:/path/to/CML_DATA_ROOT_local --dry-run
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import asdict, replace
from pathlib import Path

# 仓库根与源码目录：把 src 加入 sys.path，保证未安装时也可直接运行脚本
REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from cgmlib.core.errors import CgmlibError, ConfigError  # noqa: E402
from cgmlib.core.hashing import hash_tree, sha256_file  # noqa: E402
from cgmlib.core.io import atomic_write_text  # noqa: E402
from cgmlib.core.logging import make_run_stamp  # noqa: E402
from cgmlib.core.manifest import write_json  # noqa: E402
from cgmlib.core.models import STAGE_PREPROCESS  # noqa: E402
from cgmlib.core.quality import QcCollector  # noqa: E402
from cgmlib.core.run import JobWorkspace  # noqa: E402
from cgmlib.preprocess import constants as C  # noqa: E402
from cgmlib.preprocess.config import PreprocessConfig, load_config  # noqa: E402
from cgmlib.preprocess.pipeline import run_preprocess  # noqa: E402

_DEFAULT_CONFIG = REPO_ROOT / "configs" / "preprocess.yaml"


# 打印运行开始横幅（控制台可见的输入/输出/任务目录摘要）
def _print_banner(config: PreprocessConfig, job: JobWorkspace) -> None:
    print("=" * 78)
    print("CGM 数据预处理（CGM Metric Library v2.0.1）")
    print(f"修订人    : {C.REVISER}    修订时间: {C.REVISION_DATE}")
    print(f"配置文件  : {config.config_path}")
    print(f"数据根    : {config.data_root}")
    print(f"输入根    : {config.input_root}")
    print(f"输出根    : {config.output_root}")
    print(f"任务目录  : {job.job_dir}")
    print(f"批次数量  : {len(config.batches)}")
    for batch in config.batches:
        print(f"  - {batch.name}: {batch.subdir} → {batch.output_subdir}")
    print("=" * 78)


# 打印全部批次汇总（控制台最终结果）
def _print_summary(summaries: list) -> None:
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


# 汇总所有批次输出 CSV 的 SHA-256（写 manifest 与 checksums.sha256）
def _collect_output_hashes(config: PreprocessConfig) -> dict[str, str]:
    hashes: dict[str, str] = {}
    for batch in config.batches:
        tree = hash_tree(config.batch_output_dir(batch), frozenset({".csv"}))
        for relative, digest in tree.items():
            hashes[f"{batch.output_subdir}/{relative}"] = digest
    return hashes


# 命令行主函数：参数解析 → 配置校验 → 运行 → manifest/checksums → 返回退出码
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="CGM 数据预处理（1 分钟导出归一化为 5 分钟）")
    parser.add_argument("--config", type=Path, default=_DEFAULT_CONFIG, help="配置文件路径")
    parser.add_argument("--data-root", type=Path, default=None, help="覆盖配置中的数据根")
    parser.add_argument("--batch", default=None, help="只运行指定批次名")
    parser.add_argument("--dry-run", action="store_true", help="只列出批次与文件数量，不写任何输出")
    args = parser.parse_args(argv)

    # 1) 读取并校验配置
    try:
        config = load_config(args.config, data_root_override=args.data_root)
    except ConfigError as exc:
        print(f"[配置错误] {exc}", file=sys.stderr)
        return 2
    if args.batch:
        matched = tuple(batch for batch in config.batches if batch.name == args.batch)
        if not matched:
            print(f"[配置错误] 未找到批次：{args.batch}", file=sys.stderr)
            return 2
        config = replace(config, batches=matched)

    # 2) dry-run：只报告计划处理的文件数
    if args.dry_run:
        print("=" * 78)
        print("[dry-run] 仅检查配置与输入目录，不写任何文件")
        for batch in config.batches:
            from cgmlib.preprocess.inventory import iter_source_files

            files = iter_source_files(config.batch_input_dir(batch))
            print(f"  - {batch.name}: {len(files)} 个文件；输出目录 {config.batch_output_dir(batch)}")
        print("=" * 78)
        return 0

    # 3) 创建本次任务目录（01_database/_meta/preprocess_<时间戳>）
    run_stamp = make_run_stamp()
    job = JobWorkspace.create(config.output_root / "_meta", "preprocess", run_stamp)
    config_snapshot = job.snapshot_config(config.config_path)
    qc = QcCollector(job.qc_dir / "qc_records.jsonl")
    _print_banner(config, job)

    # 4) 运行预处理板块
    try:
        summaries = run_preprocess(config, job, qc)
    except ConfigError as exc:
        print(f"[配置错误] {exc}", file=sys.stderr)
        return 2
    except CgmlibError as exc:
        print(f"[运行错误] {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001 - 入口统一兜底，避免脚本闪退无信息
        print(f"[未预期错误] {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    # 5) 写 QC 汇总、manifest 与 checksums
    output_hashes = _collect_output_hashes(config)
    total = {
        "files_total": sum(item.files_total for item in summaries),
        "files_output": sum(item.files_output for item in summaries),
        "files_discarded": sum(item.files_discarded for item in summaries),
        "files_skipped": sum(item.files_skipped for item in summaries),
        "rows_input": sum(item.rows_input for item in summaries),
        "rows_output": sum(item.rows_output for item in summaries),
    }
    qc.write_summary(
        job.qc_dir / "qc_summary.json",
        {"stage": STAGE_PREPROCESS, "job_id": job.job_id, "batches": [asdict(item) for item in summaries], "total": total},
    )
    manifest = {
        "stage": STAGE_PREPROCESS,
        "job_id": job.job_id,
        "run_stamp": run_stamp,
        "app_version": C.VERSION,
        "reviser": C.REVISER,
        "revision_date": C.REVISION_DATE,
        "data_root": str(config.data_root),
        "config_path": str(config.config_path),
        "config_snapshot": str(config_snapshot),
        "config_sha256": sha256_file(config_snapshot),
        "batches": [asdict(item) for item in summaries],
        "total": total,
        "output_hashes": output_hashes,
        "qc_records": len(qc),
    }
    write_json(job.job_dir / "manifest.json", manifest)
    checksum_lines = [f"{digest}  {relative}" for relative, digest in sorted(output_hashes.items())]
    atomic_write_text(job.job_dir / "checksums.sha256", "\n".join(checksum_lines) + "\n")

    # 6) 控制台汇总
    _print_summary(summaries)
    print(f"manifest : {job.job_dir / 'manifest.json'}")
    print(f"QC 记录  : {job.qc_dir / 'qc_records.jsonl'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
