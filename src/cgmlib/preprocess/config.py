# -*- coding: utf-8 -*-

# PATH: src/cgmlib/preprocess/config.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-10 LIFANGU
# INTRODUCTION: 读取并校验 configs/preprocess.yaml。

"""
    读取并校验预处理配置，输出不可变配置对象。
    路径约定：data_root 为数据根；input_root/output_root 为相对数据根的目录名；
    批次必须同时声明输入子目录与输出子目录（对齐 01_database/<数据源>/<批次> 结构）。
    依赖：PyYAML。
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..core import config as core_config
from ..core.errors import ConfigError
from . import constants as C


@dataclass(frozen=True)
class BatchConfig:
    """单个批次的配置（输入子目录 + 输出子目录 + 来源说明）。"""

    name: str                       # 批次名（日志使用）
    subdir: str                     # 相对 input_root 的输入子目录
    output_subdir: str              # 相对 output_root 的输出子目录（镜像其下结构）
    description: str = ""           # 数据来源说明（写入日志）
    expected_cadence_seconds: int | None = None  # 预期节奏（仅日志提示）


@dataclass(frozen=True)
class PreprocessConfig:
    """一次预处理运行的完整配置（不可变，可安全传给 worker）。"""

    config_path: Path
    data_root: Path                 # 数据根（仓库外）
    input_root: Path                # data_root/input_root
    output_root: Path               # data_root/output_root
    batches: tuple[BatchConfig, ...]
    valid_row_min: int
    output_header: tuple[str, str]
    value_decimals: int
    phase_min_concentration: float
    multi_value_max_ratio: float
    multi_value_policy: str
    clock_policy: str
    max_workers: int
    log_level: str

    # 某批次的输入目录
    def batch_input_dir(self, batch: BatchConfig) -> Path:
        return self.input_root / batch.subdir

    # 某批次的输出目录（其下严格镜像输入目录结构）
    def batch_output_dir(self, batch: BatchConfig) -> Path:
        return self.output_root / batch.output_subdir

    # 可写入日志/manifest 的配置快照
    def snapshot(self) -> dict[str, object]:
        return {
            "config_path": str(self.config_path),
            "data_root": str(self.data_root),
            "input_root": str(self.input_root),
            "output_root": str(self.output_root),
            "valid_row_min": self.valid_row_min,
            "output_header": list(self.output_header),
            "value_decimals": self.value_decimals,
            "phase_min_concentration": self.phase_min_concentration,
            "multi_value_max_ratio": self.multi_value_max_ratio,
            "multi_value_policy": self.multi_value_policy,
            "clock_policy": self.clock_policy,
            "max_workers": self.max_workers,
            "log_level": self.log_level,
            "batches": [
                {
                    "name": b.name,
                    "subdir": b.subdir,
                    "output_subdir": b.output_subdir,
                    "description": b.description,
                    "expected_cadence_seconds": b.expected_cadence_seconds,
                }
                for b in self.batches
            ],
        }


# 解析 BATCHES 列表；名称与输出子目录均不可重复，输入目录必须存在
def _parse_batches(raw_batches: Any, input_root: Path) -> tuple[BatchConfig, ...]:
    if not isinstance(raw_batches, list) or not raw_batches:
        raise ConfigError("配置项 batches 必须是非空列表")
    parsed: list[BatchConfig] = []
    seen_names: set[str] = set()
    seen_outputs: set[str] = set()
    for index, item in enumerate(raw_batches):
        where = f"batches[{index}]."
        if not isinstance(item, dict):
            raise ConfigError(f"配置项 batches[{index}] 必须是映射")
        name = core_config.as_non_empty_str(
            core_config.require_key(item, "name", where), f"{where}name"
        )
        if name in seen_names:
            raise ConfigError(f"批次名重复：{name}")
        seen_names.add(name)
        subdir = core_config.as_relative_subdir(item.get("subdir", name), f"{where}subdir")
        output_subdir = core_config.as_relative_subdir(
            item.get("output_subdir", subdir), f"{where}output_subdir"
        )
        if output_subdir in seen_outputs:
            raise ConfigError(f"批次输出子目录重复：{output_subdir}")
        seen_outputs.add(output_subdir)
        description = item.get("description", "")
        if not isinstance(description, str):
            raise ConfigError(f"配置项 {where}description 必须是字符串")
        expected = item.get("expected_cadence_seconds")
        if expected is not None and (isinstance(expected, bool) or not isinstance(expected, int)):
            raise ConfigError(f"配置项 {where}expected_cadence_seconds 必须是整数或留空")
        batch_dir = input_root / subdir
        if not batch_dir.is_dir():
            raise ConfigError(f"批次 {name} 的输入目录不存在：{batch_dir}")
        parsed.append(BatchConfig(name, subdir, output_subdir, description, expected))
    return tuple(parsed)


# 读取 yaml 并完成全部校验，返回不可变配置对象
def load_config(config_path: Path, *, data_root_override: Path | None = None) -> PreprocessConfig:
    path = Path(config_path).expanduser().resolve()
    raw = core_config.load_yaml(path)

    # 数据根：命令行覆盖 > 配置（支持 ${CML_DATA_ROOT}）> 必须存在
    if data_root_override is not None:
        data_root = Path(data_root_override).expanduser().resolve()
    else:
        data_root = core_config.as_path(
            core_config.require_key(raw, "data_root"), "data_root"
        )
    if not data_root.is_dir():
        raise ConfigError(f"数据根目录不存在：{data_root}")

    input_root = (data_root / core_config.as_relative_subdir(raw.get("input_root", "00_original"), "input_root")).resolve()
    output_root = (data_root / core_config.as_relative_subdir(raw.get("output_root", "01_database"), "output_root")).resolve()
    if not input_root.is_dir():
        raise ConfigError(f"输入根目录不存在：{input_root}")
    core_config.ensure_disjoint(input_root, output_root, "input_root", "output_root")

    batches = _parse_batches(core_config.require_key(raw, "batches"), input_root)

    # 高级参数：可选，缺省使用 constants.py 默认值
    valid_row_min = core_config.as_int(
        raw.get("valid_row_min", C.DEFAULT_VALID_ROW_MIN), "valid_row_min", minimum=1
    )
    header_raw = raw.get("output_header", list(C.OUTPUT_HEADER))
    if not isinstance(header_raw, list) or tuple(header_raw) != C.OUTPUT_HEADER:
        raise ConfigError(f"output_header 固定为 {list(C.OUTPUT_HEADER)}，当前值为：{header_raw!r}")
    value_decimals = core_config.as_int(
        raw.get("value_decimals", C.DEFAULT_VALUE_DECIMALS), "value_decimals", minimum=0, maximum=6
    )
    phase_min = core_config.as_fraction(
        raw.get("phase_min_concentration", C.DEFAULT_PHASE_MIN_CONCENTRATION),
        "phase_min_concentration",
    )
    multi_ratio = core_config.as_fraction(
        raw.get("multi_value_max_ratio", C.DEFAULT_MULTI_VALUE_MAX_RATIO), "multi_value_max_ratio"
    )
    multi_policy = raw.get("multi_value_policy", C.DEFAULT_MULTI_VALUE_POLICY)
    if multi_policy not in ("discard", "keep"):
        raise ConfigError(f"multi_value_policy 只能是 discard 或 keep，当前值为：{multi_policy!r}")
    clock_policy = raw.get("clock_policy", C.DEFAULT_CLOCK_POLICY)
    if clock_policy not in ("reconstruct", "keep_raw"):
        raise ConfigError(f"clock_policy 只能是 reconstruct 或 keep_raw，当前值为：{clock_policy!r}")
    max_workers = core_config.as_int(raw.get("max_workers", C.DEFAULT_MAX_WORKERS), "max_workers", minimum=0)
    if max_workers == 0:
        max_workers = max(1, (os.cpu_count() or 4) - 1)
    log_level = raw.get("log_level", "INFO")
    if log_level not in ("DEBUG", "INFO", "WARNING", "ERROR"):
        raise ConfigError(f"log_level 只能是 DEBUG/INFO/WARNING/ERROR，当前值为：{log_level!r}")

    return PreprocessConfig(
        config_path=path,
        data_root=data_root,
        input_root=input_root,
        output_root=output_root,
        batches=batches,
        valid_row_min=valid_row_min,
        output_header=C.OUTPUT_HEADER,
        value_decimals=value_decimals,
        phase_min_concentration=phase_min,
        multi_value_max_ratio=multi_ratio,
        multi_value_policy=multi_policy,
        clock_policy=clock_policy,
        max_workers=max_workers,
        log_level=log_level,
    )
