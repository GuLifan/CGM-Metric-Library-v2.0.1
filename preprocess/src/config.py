# -*- coding: utf-8 -*-

# PATH: preprocess/src/config.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-08 LIFANGU
# INTRODUCTION: 读取并校验 preprocess_config.yaml 配置。

"""
    读取并校验 preprocess_config.yaml，输出不可变配置对象。
    路径安全：输入/输出/日志目录不得互相嵌套；批次子目录必须存在。
    依赖：PyYAML。
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from . import constants as C
from .errors import ConfigError


@dataclass(frozen=True)
class BatchConfig:
    """单个批次的配置（子目录名 + 来源说明 + 预期节奏）。"""

    name: str                       # 批次名（日志与输出目录使用）
    subdir: str                     # 相对 UNTREATED_FILES_PATH 的子目录
    description: str                # 数据来源说明（写入日志）
    expected_cadence_seconds: int | None  # 预期节奏（只用于日志提示，不参与判定）


@dataclass(frozen=True)
class PreprocessConfig:
    """一次预处理运行的完整配置（不可变，可安全传给 worker/日志）。"""

    config_path: Path
    untreated_files_path: Path      # 原始数据根目录（只读）
    cleaned_files_path: Path        # 清洗输出根目录
    preprocess_logs_path: Path    # 日志根目录
    batches: tuple[BatchConfig, ...]
    valid_row_min: int
    output_header: tuple[str, str]
    value_decimals: int
    phase_min_concentration: float
    multi_value_max_ratio: float
    multi_value_policy: str
    clock_policy: str
    max_workers: int

    # 输出可写入日志的配置快照（路径转字符串，避免日志里出现对象表示）
    def snapshot(self) -> dict[str, object]:
        return {
            "config_path": str(self.config_path),
            "UNTREATED_FILES_PATH": str(self.untreated_files_path),
            "CLEANED_FILES_PATH": str(self.cleaned_files_path),
            "preprocess_LOGS_PATH": str(self.preprocess_logs_path),
            "VALID_ROW_MIN": self.valid_row_min,
            "OUTPUT_HEADER": list(self.output_header),
            "VALUE_DECIMALS": self.value_decimals,
            "PHASE_MIN_CONCENTRATION": self.phase_min_concentration,
            "MULTI_VALUE_MAX_RATIO": self.multi_value_max_ratio,
            "MULTI_VALUE_POLICY": self.multi_value_policy,
            "CLOCK_POLICY": self.clock_policy,
            "MAX_WORKERS": self.max_workers,
            "BATCHES": [
                {
                    "name": b.name,
                    "subdir": b.subdir,
                    "description": b.description,
                    "expected_cadence_seconds": b.expected_cadence_seconds,
                }
                for b in self.batches
            ],
        }


# 从 yaml 映射里取必填键；缺失时给出带键名的中文错误
def _require_key(mapping: dict[str, Any], key: str, where: str) -> Any:
    if key not in mapping:
        raise ConfigError(f"配置缺少必填项 {where}{key}；请参考 preprocess_config.yaml 注释")
    return mapping[key]


# 校验并转换字符串项；空字符串视为缺失
def _as_non_empty_str(value: Any, key: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"配置项 {key} 必须是非空字符串，当前值为：{value!r}")
    return value.strip()


# 校验整数并给出范围提示；bool 是 int 子类，需要先排除
def _as_int(value: Any, key: str, *, minimum: int, maximum: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"配置项 {key} 必须是整数，当前值为：{value!r}")
    if value < minimum:
        raise ConfigError(f"配置项 {key} 不能小于 {minimum}，当前值为：{value}")
    if maximum is not None and value > maximum:
        raise ConfigError(f"配置项 {key} 不能大于 {maximum}，当前值为：{value}")
    return value


# 校验 0~1 之间的小数（允许 int 输入）
def _as_fraction(value: Any, key: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"配置项 {key} 必须是 0~1 之间的小数，当前值为：{value!r}")
    number = float(value)
    if not 0.0 <= number <= 1.0:
        raise ConfigError(f"配置项 {key} 必须在 0~1 之间，当前值为：{value}")
    return number


# 校验路径项：必须是字符串，展开 ~ 并解析为绝对路径；不要求目录已存在（输出目录稍后创建）
def _as_path(value: Any, key: str) -> Path:
    text = _as_non_empty_str(value, key)
    return Path(text).expanduser().resolve()


# 校验"输出/日志目录不得与原始数据目录互相嵌套"，防止覆盖源数据或把输出当输入
def _ensure_disjoint(untreated: Path, cleaned: Path, logs: Path) -> None:
    # 输出目录不能等于或位于原始数据目录内部（否则会污染源目录且可能被再次扫描）
    if cleaned == untreated or cleaned.is_relative_to(untreated):
        raise ConfigError(
            "CLEANED_FILES_PATH 不能等于或位于 UNTREATED_FILES_PATH 内部，"
            f"以免污染原始数据目录：{cleaned} vs {untreated}"
        )
    # 原始数据目录也不能位于输出目录内部（否则清理输出时可能误伤源数据）
    if untreated.is_relative_to(cleaned):
        raise ConfigError(
            "UNTREATED_FILES_PATH 不能位于 CLEANED_FILES_PATH 内部：" f"{untreated} vs {cleaned}"
        )
    # 日志目录同样不能放进原始数据目录，避免源目录被写入
    if logs == untreated or logs.is_relative_to(untreated):
        raise ConfigError(
            "preprocess_LOGS_PATH 不能等于或位于 UNTREATED_FILES_PATH 内部：" f"{logs} vs {untreated}"
        )


# 校验批次子目录：必须是相对路径、不含 ..、不得是绝对路径
def _validate_subdir(subdir: str, batch_name: str) -> str:
    candidate = Path(subdir)
    if candidate.is_absolute():
        raise ConfigError(f"批次 {batch_name} 的 subdir 不能是绝对路径：{subdir}")
    if ".." in candidate.parts:
        raise ConfigError(f"批次 {batch_name} 的 subdir 不能包含 '..'：{subdir}")
    return candidate.as_posix()


# 解析 BATCHES 列表；每个批次必须有唯一 name，subdir 默认等于 name
def _parse_batches(raw_batches: Any, untreated_root: Path) -> tuple[BatchConfig, ...]:
    if not isinstance(raw_batches, list) or not raw_batches:
        raise ConfigError("配置项 BATCHES 必须是非空列表，用于声明每个批次的来源子目录")
    parsed: list[BatchConfig] = []
    seen_names: set[str] = set()
    for index, item in enumerate(raw_batches):
        where = f"BATCHES[{index}]."
        if not isinstance(item, dict):
            raise ConfigError(f"配置项 BATCHES[{index}] 必须是映射（包含 name/subdir/description）")
        name = _as_non_empty_str(_require_key(item, "name", where), f"{where}name")
        if name in seen_names:
            raise ConfigError(f"批次名重复：{name}；每个批次的 name 必须唯一")
        seen_names.add(name)
        subdir_raw = item.get("subdir", name)
        subdir = _validate_subdir(
            _as_non_empty_str(subdir_raw, f"{where}subdir"), name
        )
        description = item.get("description", "")
        if not isinstance(description, str):
            raise ConfigError(f"配置项 {where}description 必须是字符串")
        expected = item.get("expected_cadence_seconds")
        if expected is not None and (isinstance(expected, bool) or not isinstance(expected, int)):
            raise ConfigError(f"配置项 {where}expected_cadence_seconds 必须是整数或留空")
        # 批次目录必须真实存在，否则整批不跑（属于配置错误而非单文件错误）
        batch_dir = untreated_root / subdir
        if not batch_dir.is_dir():
            raise ConfigError(
                f"批次 {name} 的输入目录不存在：{batch_dir}；"
                "请检查 UNTREATED_FILES_PATH 与 subdir 是否正确"
            )
        # 同一物理目录被两个批次重复声明时容易重复输出，直接拒绝
        for other in parsed:
            if other.subdir == subdir:
                raise ConfigError(f"批次 {name} 与 {other.name} 的 subdir 相同：{subdir}")
        parsed.append(BatchConfig(name, subdir, description, expected))
    return tuple(parsed)


# 读取 yaml 并完成全部校验，返回不可变配置对象
def load_config(config_path: Path) -> PreprocessConfig:
    path = Path(config_path).expanduser().resolve()
    if not path.is_file():
        raise ConfigError(f"配置文件不存在：{path}")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (yaml.YAMLError, OSError, UnicodeError) as exc:
        raise ConfigError(f"配置文件读取/解析失败：{path}；原因：{exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError(f"配置文件顶层必须是映射（键值对）：{path}")

    # 用户手填的三个路径
    untreated = _as_path(_require_key(raw, "UNTREATED_FILES_PATH", ""), "UNTREATED_FILES_PATH")
    cleaned = _as_path(_require_key(raw, "CLEANED_FILES_PATH", ""), "CLEANED_FILES_PATH")
    logs = _as_path(
        _require_key(raw, "preprocess_LOGS_PATH", ""), "preprocess_LOGS_PATH"
    )
    # 原始数据根目录必须存在；输出/日志目录允许不存在（运行时创建）
    if not untreated.is_dir():
        raise ConfigError(f"UNTREATED_FILES_PATH 不存在或不是目录：{untreated}")
    _ensure_disjoint(untreated, cleaned, logs)

    batches = _parse_batches(_require_key(raw, "BATCHES", ""), untreated)

    # 高级参数：全部可选，未填写时使用 constants.py 中的默认值
    valid_row_min = _as_int(raw.get("VALID_ROW_MIN", C.DEFAULT_VALID_ROW_MIN), "VALID_ROW_MIN", minimum=1)
    header_raw = raw.get("OUTPUT_HEADER", list(C.OUTPUT_HEADER))
    if (
        not isinstance(header_raw, list)
        or len(header_raw) != 2
        or tuple(header_raw) != C.OUTPUT_HEADER
    ):
        raise ConfigError(
            f"OUTPUT_HEADER 固定为 {list(C.OUTPUT_HEADER)}，当前值为：{header_raw!r}"
        )
    value_decimals = _as_int(
        raw.get("VALUE_DECIMALS", C.DEFAULT_VALUE_DECIMALS), "VALUE_DECIMALS", minimum=0, maximum=6
    )
    phase_min = _as_fraction(
        raw.get("PHASE_MIN_CONCENTRATION", C.DEFAULT_PHASE_MIN_CONCENTRATION),
        "PHASE_MIN_CONCENTRATION",
    )
    multi_ratio = _as_fraction(
        raw.get("MULTI_VALUE_MAX_RATIO", C.DEFAULT_MULTI_VALUE_MAX_RATIO), "MULTI_VALUE_MAX_RATIO"
    )
    multi_policy = raw.get("MULTI_VALUE_POLICY", C.DEFAULT_MULTI_VALUE_POLICY)
    if multi_policy not in ("discard", "keep"):
        raise ConfigError(
            f"MULTI_VALUE_POLICY 只能是 discard 或 keep，当前值为：{multi_policy!r}"
        )
    clock_policy = raw.get("CLOCK_POLICY", C.DEFAULT_CLOCK_POLICY)
    if clock_policy not in ("reconstruct", "keep_raw"):
        raise ConfigError(
            f"CLOCK_POLICY 只能是 reconstruct 或 keep_raw，当前值为：{clock_policy!r}"
        )
    max_workers = _as_int(raw.get("MAX_WORKERS", C.DEFAULT_MAX_WORKERS), "MAX_WORKERS", minimum=0)
    if max_workers == 0:
        # 0 表示按 CPU 自动：保留 1 个核给父进程（日志/汇总），避免全占满
        max_workers = max(1, (os.cpu_count() or 4) - 1)

    return PreprocessConfig(
        config_path=path,
        untreated_files_path=untreated,
        cleaned_files_path=cleaned,
        preprocess_logs_path=logs,
        batches=batches,
        valid_row_min=valid_row_min,
        output_header=C.OUTPUT_HEADER,
        value_decimals=value_decimals,
        phase_min_concentration=phase_min,
        multi_value_max_ratio=multi_ratio,
        multi_value_policy=multi_policy,
        clock_policy=clock_policy,
        max_workers=max_workers,
    )
