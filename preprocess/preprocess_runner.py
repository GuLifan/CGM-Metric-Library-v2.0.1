# -*- coding: utf-8 -*-

# PATH: preprocess/preprocess_runner.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-08 LIFANGU
# INTRODUCTION: 一键启动预处理：定位 .venv、自检依赖并在 preprocess 目录执行 python -m src。

"""
    一键启动脚本（仅用标准库，任何 Python 3.10+ 均可执行本启动器）：
        1) 定位 CML v2.0.1/.venv 与本目录的 preprocess_config.yaml；
        2) 用 venv 解释器自检依赖（PyYAML / openpyxl）；
        3) 在 preprocess 目录执行 `python -m src --config ...`，并汇总退出码。

    用法：
        双击本文件；或 `python preprocess_runner.py`
        `python preprocess_runner.py --no-pause` 供命令行/自动化使用
        也可把自定义 yaml 路径作为参数传入（支持拖拽文件到本脚本上）。

    目录关系（本项目约定）：
        CML v2.0.1/
        ├── .venv/
        └── preprocess/
            ├── src/                       # 包：python -m src
            ├── preprocess_config.yaml     # 默认配置
            ├── preprocess_guide.md        # 临床版流程说明
            └── preprocess_runner.py       # 本文件
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

# 以本文件位置推导目录关系：preprocess → 项目根（CML v2.0.1）
RUNNER_DIR = Path(__file__).resolve().parent          # preprocess/
SRC_DIR = RUNNER_DIR / "src"                          # preprocess/src/
PREPROCESS_DIR = RUNNER_DIR                           # preprocess/
PROJECT_ROOT = RUNNER_DIR.parent                      # CML v2.0.1/

# 默认配置与虚拟环境解释器（Windows 与 POSIX 两种布局都尝试）
DEFAULT_CONFIG = PREPROCESS_DIR / "preprocess_config.yaml"
VENV_CANDIDATES = (
    PROJECT_ROOT / ".venv" / "Scripts" / "python.exe",   # Windows
    PROJECT_ROOT / ".venv" / "bin" / "python",           # POSIX/macOS
)


# 打印启动横幅：明确当前目录、项目根、默认配置与虚拟环境解释器
def _print_banner() -> None:
    print("=" * 78)
    print("CGM 数据预处理 一键启动（preprocess_runner.py）")
    print(f"预处理目录 : {PREPROCESS_DIR}")
    print(f"源代码目录 : {SRC_DIR}")
    print(f"项目根目录 : {PROJECT_ROOT}")
    print(f"默认配置   : {DEFAULT_CONFIG}")
    print("=" * 78, flush=True)


# 找出可用的虚拟环境解释器；找不到返回 None（由调用方给出中文错误提示）
def _locate_python() -> Path | None:
    for candidate in VENV_CANDIDATES:
        if candidate.is_file():
            return candidate
    return None


# 用目标解释器自检运行依赖：返回 True 表示 PyYAML/openpyxl 均可导入
def _check_dependencies(python_exe: Path) -> bool:
    check = subprocess.run(
        [str(python_exe), "-c", "import yaml, openpyxl"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return check.returncode == 0


# 解析命令行参数：支持位置参数/--config 指定配置，--no-pause 供自动化调用
def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="CGM 数据预处理一键启动（定位 .venv 后执行 python -m src）"
    )
    parser.add_argument(
        "config",
        nargs="?",
        default=None,
        help="配置文件路径（可选；也支持把 yaml 拖拽到本脚本上）",
    )
    parser.add_argument(
        "--config",
        dest="config_option",
        default=None,
        help="配置文件路径（等价于位置参数）",
    )
    parser.add_argument(
        "--no-pause",
        action="store_true",
        help="结束后不等待回车（命令行/自动化使用）",
    )
    return parser.parse_args(argv)


# 在 preprocess 目录调用 venv 解释器执行 `python -m src`，返回子进程退出码
def _run_preprocess(python_exe: Path, config_path: Path) -> int:
    command = [str(python_exe), "-m", "src", "--config", str(config_path)]
    print(f"[执行] {python_exe} -m src --config {config_path}", flush=True)
    print(f"[工作目录] {PREPROCESS_DIR}", flush=True)
    print("-" * 78, flush=True)
    completed = subprocess.run(command, cwd=str(PREPROCESS_DIR))
    return completed.returncode


# 结束前暂停，便于双击运行时查看结果；--no-pause 时跳过（自动化不阻塞）
def _pause(no_pause: bool) -> None:
    if no_pause:
        return
    try:
        input("按回车键退出...")
    except EOFError:
        # 没有交互终端（如重定向输入）时不阻塞
        pass


# 主流程：定位解释器/配置 → 自检依赖 → 执行预处理 → 返回退出码
def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    config_path = Path(args.config_option or args.config or DEFAULT_CONFIG).expanduser().resolve()
    _print_banner()

    # 1) 定位虚拟环境解释器
    python_exe = _locate_python()
    if python_exe is None:
        print(f"[错误] 未找到项目虚拟环境，请确认存在：{VENV_CANDIDATES[0]}")
        print("       请先在 CML v2.0.1 根目录创建 .venv 并执行：uv sync --frozen")
        _pause(args.no_pause)
        return 2
    print(f"[环境] 使用解释器：{python_exe}", flush=True)

    # 2) 配置与依赖前置检查，避免子进程跑到一半才报错
    if not config_path.is_file():
        print(f"[错误] 配置文件不存在：{config_path}")
        _pause(args.no_pause)
        return 2
    if not _check_dependencies(python_exe):
        print("[错误] 缺少运行依赖，请在 CML v2.0.1 目录执行：")
        print("       uv sync --frozen")
        _pause(args.no_pause)
        return 3

    # 3) 执行预处理；KeyboardInterrupt 视为用户中断，不打印异常堆栈
    try:
        exit_code = _run_preprocess(python_exe, config_path)
    except KeyboardInterrupt:
        print("\n[中断] 用户取消运行。")
        _pause(args.no_pause)
        return 130
    except OSError as exc:
        print(f"[错误] 启动子进程失败：{exc}")
        _pause(args.no_pause)
        return 4

    # 4) 结果提示与退出码（0=全部批次完成；其它见预处理日志）
    print("-" * 78)
    if exit_code == 0:
        print("[完成] 预处理结束；日志位于配置中 PRETREATMENT_LOGS_PATH 指定目录。")
    else:
        print(f"[失败] 预处理退出码 {exit_code}；请查看上方错误与日志文件。")
    _pause(args.no_pause)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
