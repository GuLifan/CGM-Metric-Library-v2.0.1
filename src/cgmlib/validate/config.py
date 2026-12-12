# -*- coding: utf-8 -*-

# PATH: src/cgmlib/validate/config.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-12 LIFANGU
# INTRODUCTION: 读取并校验 configs/validate.yaml。

"""
    读取合法性校验阶段配置，派生本次运行的输出目录：
        <data_root>/<output_root>/<request_list_stem>/
            ├── parquet/...
            ├── index.sqlite
            ├── logs/
            ├── qc/
            └── reports/

    request_list_path 支持：
        - 相对 data_root 的路径；
        - 绝对路径（允许在 data_root 外，运行时记 WARNING）。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..core import config as core_config
from ..core.errors import ConfigError
from . import rules as R


@dataclass(frozen=True)
class ValidateConfig:
    """一次合法性校验运行的完整配置（不可变）。"""

    config_path: Path
    data_root: Path
    request_list_path: Path
    output_root: Path
    run_dir: Path
    parquet_root: Path
    index_path: Path
    logs_dir: Path
    qc_dir: Path
    reports_dir: Path
    request_prefix: str
    required_columns: tuple[str, ...]
    pump_columns: tuple[str, ...]
    time_columns: tuple[str, ...]
    allowed_encodings: tuple[str, ...]
    cgm_header: tuple[str, str]
    cadence_seconds: int
    cadence_tolerance_seconds: int
    min_rows: int
    parquet_compression: str
    overwrite_parquet: bool
    overwrite_index: bool

    @property
    def request_stem(self) -> str:
        return self.request_list_path.stem

    def snapshot(self) -> dict[str, object]:
        return {
            "config_path": str(self.config_path),
            "data_root": str(self.data_root),
            "request_list_path": str(self.request_list_path),
            "output_root": str(self.output_root),
            "run_dir": str(self.run_dir),
            "parquet_root": str(self.parquet_root),
            "index_path": str(self.index_path),
            "request_prefix": self.request_prefix,
            "required_columns": list(self.required_columns),
            "pump_columns": list(self.pump_columns),
            "time_columns": list(self.time_columns),
            "allowed_encodings": list(self.allowed_encodings),
            "cgm_header": list(self.cgm_header),
            "cadence_seconds": self.cadence_seconds,
            "cadence_tolerance_seconds": self.cadence_tolerance_seconds,
            "min_rows": self.min_rows,
            "parquet_compression": self.parquet_compression,
            "overwrite_parquet": self.overwrite_parquet,
            "overwrite_index": self.overwrite_index,
        }


# 把 yaml 中的 request list 路径解析为绝对路径：相对路径按 data_root 解析
def _resolve_request_list_path(raw_value: Any, data_root: Path) -> Path:
    text = core_config.as_non_empty_str(raw_value, "request_list_path")
    candidate = Path(text).expanduser()
    if not candidate.is_absolute():
        candidate = data_root / candidate
    return candidate.resolve()


# 解析字符串列表；缺省时使用默认值
def _as_string_tuple(value: Any, key: str, default: tuple[str, ...]) -> tuple[str, ...]:
    if value is None:
        return default
    if not isinstance(value, list) or not value:
        raise ConfigError(f"配置项 {key} 必须是非空字符串列表，当前值为：{value!r}")
    result = tuple(core_config.as_non_empty_str(item, key) for item in value)
    if len(result) != len(set(result)):
        raise ConfigError(f"配置项 {key} 存在重复项：{result}")
    return result


# 读取 yaml 并完成全部校验
def load_config(
    config_path: Path,
    *,
    data_root_override: Path | None = None,
    request_list_override: Path | None = None,
) -> ValidateConfig:
    path = Path(config_path).expanduser().resolve()
    raw = core_config.load_yaml(path)

    if data_root_override is not None:
        data_root = Path(data_root_override).expanduser().resolve()
    else:
        data_root = core_config.as_path(core_config.require_key(raw, "data_root"), "data_root")
    if not data_root.is_dir():
        raise ConfigError(f"数据根目录不存在：{data_root}")

    if request_list_override is not None:
        request_list_path = Path(request_list_override).expanduser().resolve()
    else:
        request_list_path = _resolve_request_list_path(
            core_config.require_key(raw, "request_list_path"), data_root
        )
    if not request_list_path.is_file():
        raise ConfigError(f"request list 文件不存在：{request_list_path}")

    output_root = (
        data_root
        / core_config.as_relative_subdir(raw.get("output_root", "02_requests/_validated"), "output_root")
    ).resolve()
    if not output_root.is_relative_to(data_root):
        raise ConfigError(f"output_root 必须位于 data_root 内：{output_root}")

    request_stem = request_list_path.stem
    run_dir = (output_root / request_stem).resolve()
    parquet_root = run_dir / "parquet"
    index_name = core_config.as_non_empty_str(raw.get("index_name", "index.sqlite"), "index_name")
    if not index_name.endswith(".sqlite"):
        raise ConfigError(f"index_name 必须是 .sqlite 文件：{index_name}")
    index_path = run_dir / index_name
    logs_dir = run_dir / "logs"
    qc_dir = run_dir / "qc"
    reports_dir = run_dir / "reports"

    request_raw = raw.get("request_list", {})
    if not isinstance(request_raw, dict):
        raise ConfigError("配置项 request_list 必须是映射")
    request_prefix = core_config.as_non_empty_str(
        request_raw.get("filename_prefix", R.DEFAULT_REQUEST_PREFIX), "request_list.filename_prefix"
    )
    required_columns = _as_string_tuple(
        request_raw.get("required_columns"), "request_list.required_columns", R.DEFAULT_REQUIRED_COLUMNS
    )
    if "patient_id" not in required_columns:
        raise ConfigError("request_list.required_columns 必须包含 patient_id")
    missing_default = [column for column in R.DEFAULT_REQUIRED_COLUMNS if column not in required_columns]
    if missing_default:
        raise ConfigError(
            "request_list.required_columns 必须包含 "
            f"{list(R.DEFAULT_REQUIRED_COLUMNS)}，当前缺少：{missing_default}"
        )
    pump_columns = _as_string_tuple(
        request_raw.get("pump_columns"), "request_list.pump_columns", R.DEFAULT_PUMP_COLUMNS
    )
    time_columns = _as_string_tuple(
        request_raw.get("time_columns"), "request_list.time_columns", R.DEFAULT_TIME_COLUMNS
    )
    allowed_encodings = _as_string_tuple(
        request_raw.get("allowed_encodings"), "request_list.allowed_encodings", R.DEFAULT_ALLOWED_ENCODINGS
    )

    cgm_raw = raw.get("cgm_csv", {})
    if not isinstance(cgm_raw, dict):
        raise ConfigError("配置项 cgm_csv 必须是映射")
    header_raw = cgm_raw.get("header", list(R.DEFAULT_CGM_HEADER))
    if not isinstance(header_raw, list) or tuple(header_raw) != R.DEFAULT_CGM_HEADER:
        raise ConfigError(f"cgm_csv.header 固定为 {list(R.DEFAULT_CGM_HEADER)}，当前值为：{header_raw!r}")
    cadence_seconds = core_config.as_int(
        cgm_raw.get("cadence_seconds", R.DEFAULT_CADENCE_SECONDS), "cgm_csv.cadence_seconds", minimum=1
    )
    tolerance = core_config.as_int(
        cgm_raw.get("cadence_tolerance_seconds", R.DEFAULT_CADENCE_TOLERANCE_SECONDS),
        "cgm_csv.cadence_tolerance_seconds",
        minimum=0,
        maximum=60,
    )
    min_rows = core_config.as_int(
        cgm_raw.get("min_rows", R.DEFAULT_MIN_ROWS), "cgm_csv.min_rows", minimum=1
    )

    parquet_raw = raw.get("parquet", {})
    if not isinstance(parquet_raw, dict):
        raise ConfigError("配置项 parquet 必须是映射")
    compression = core_config.as_non_empty_str(
        parquet_raw.get("compression", R.DEFAULT_PARQUET_COMPRESSION), "parquet.compression"
    ).lower()
    if compression not in ("snappy", "zstd", "gzip", "brotli", "none"):
        raise ConfigError(f"不支持的 parquet.compression：{compression}")
    overwrite_parquet = parquet_raw.get("overwrite", True)
    if not isinstance(overwrite_parquet, bool):
        raise ConfigError("parquet.overwrite 必须是布尔值")
    overwrite_index = raw.get("index_overwrite", True)
    if not isinstance(overwrite_index, bool):
        raise ConfigError("index_overwrite 必须是布尔值")

    return ValidateConfig(
        config_path=path,
        data_root=data_root,
        request_list_path=request_list_path,
        output_root=output_root,
        run_dir=run_dir,
        parquet_root=parquet_root,
        index_path=index_path,
        logs_dir=logs_dir,
        qc_dir=qc_dir,
        reports_dir=reports_dir,
        request_prefix=request_prefix,
        required_columns=required_columns,
        pump_columns=pump_columns,
        time_columns=time_columns,
        allowed_encodings=allowed_encodings,
        cgm_header=R.DEFAULT_CGM_HEADER,
        cadence_seconds=cadence_seconds,
        cadence_tolerance_seconds=tolerance,
        min_rows=min_rows,
        parquet_compression=compression,
        overwrite_parquet=overwrite_parquet,
        overwrite_index=overwrite_index,
    )
