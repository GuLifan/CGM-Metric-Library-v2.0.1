# -*- coding: utf-8 -*-

# PATH: src/cgmlib/core/config.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-10 LIFANGU
# INTRODUCTION: 通用 yaml 读取、环境变量展开与基础校验工具。

"""
    三个板块共用的配置读取工具：YAML 解析、${VAR} 环境变量展开、
    标量/整数/小数/路径校验，以及输入输出目录互不嵌套的检查。
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import yaml

from .errors import ConfigError

_ENV_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


# 读取 yaml 文件；失败统一转为 ConfigError（含文件名与原因）
def load_yaml(path: Path) -> dict[str, Any]:
    config_path = Path(path).expanduser().resolve()
    if not config_path.is_file():
        raise ConfigError(f"配置文件不存在：{config_path}")
    try:
        raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    except (yaml.YAMLError, OSError, UnicodeError) as exc:
        raise ConfigError(f"配置文件读取/解析失败：{config_path}；原因：{exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError(f"配置文件顶层必须是键值对映射：{config_path}")
    return raw


# 展开字符串中的 ${ENV_VAR}；缺少环境变量时报配置错误
def expand_env(value: str) -> str:
    def _replace(match: re.Match[str]) -> str:
        name = match.group(1)
        resolved = os.environ.get(name)
        if not resolved:
            raise ConfigError(f"环境变量 {name} 未设置，无法解析配置值：{value}")
        return resolved

    return _ENV_PATTERN.sub(_replace, value)


# 从映射里取必填键；缺失时给出带键名的中文错误
def require_key(mapping: dict[str, Any], key: str, where: str = "") -> Any:
    if key not in mapping:
        raise ConfigError(f"配置缺少必填项 {where}{key}")
    return mapping[key]


# 校验并转换非空字符串
def as_non_empty_str(value: Any, key: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"配置项 {key} 必须是非空字符串，当前值为：{value!r}")
    return expand_env(value.strip())


# 校验整数并给出范围提示；bool 是 int 子类，需要先排除
def as_int(value: Any, key: str, *, minimum: int, maximum: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"配置项 {key} 必须是整数，当前值为：{value!r}")
    if value < minimum:
        raise ConfigError(f"配置项 {key} 不能小于 {minimum}，当前值为：{value}")
    if maximum is not None and value > maximum:
        raise ConfigError(f"配置项 {key} 不能大于 {maximum}，当前值为：{value}")
    return value


# 校验 0~1 之间的小数（允许 int 输入）
def as_fraction(value: Any, key: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"配置项 {key} 必须是 0~1 之间的小数，当前值为：{value!r}")
    number = float(value)
    if not 0.0 <= number <= 1.0:
        raise ConfigError(f"配置项 {key} 必须在 0~1 之间，当前值为：{value}")
    return number


# 校验路径：展开 ~ 与环境变量后解析为绝对路径；不要求目录已存在
def as_path(value: Any, key: str) -> Path:
    return Path(as_non_empty_str(value, key)).expanduser().resolve()


# 校验相对子目录：必须是相对路径、不含 ..；返回 POSIX 形式
def as_relative_subdir(value: Any, key: str) -> str:
    text = as_non_empty_str(value, key)
    candidate = Path(text)
    if candidate.is_absolute():
        raise ConfigError(f"配置项 {key} 必须是相对路径：{text}")
    if ".." in candidate.parts:
        raise ConfigError(f"配置项 {key} 不能包含 '..'：{text}")
    return candidate.as_posix()


# 校验两个目录互不嵌套（输入只读，输出/元数据不能污染输入目录）
def ensure_disjoint(first: Path, second: Path, first_key: str, second_key: str) -> None:
    if first == second or first.is_relative_to(second) or second.is_relative_to(first):
        raise ConfigError(f"{first_key} 与 {second_key} 不能相同或互相嵌套：{first} vs {second}")
