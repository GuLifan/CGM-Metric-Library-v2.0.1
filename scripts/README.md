# scripts 使用说明

> PATH: scripts/README.md
> VERSION: CGM Metric Library v2.0.1
> LAST UPDATED: 2026-12-10 LIFANGU
> INTRODUCTION: 三个板块启动脚本的用途、运行顺序与可跳过情形。

## 三个入口

| 脚本 | 状态 | 用途 |
|---|---|---|
| `start_preprocess.py` | **已实现** | 预处理：原始导出 → 规范化 5 分钟 CSV |
| `start_validate_match.py` | 占位，待开发 | request list / 数据合法性校验 + 文件匹配 |
| `start_compute.py` | 占位，待开发 | 时间窗口、事件、指标计算、QC 报告与导出 |

## 运行顺序与可跳过情形

正常流程：`preprocess → validate_match → compute`。以下情况可跳过前面板块：

- 上游已提供规范化数据：把数据放到 `CML_DATA_ROOT/01_database/`，直接运行 `start_validate_match.py` / `start_compute.py`；
- 上游已提供匹配清单：直接运行 `start_compute.py`；
- 只更新预处理结果：只运行 `start_preprocess.py`。

## 通用约定

- 运行前先在仓库根执行 `uv sync` 安装依赖；
- 数据根由 `configs/*.yaml` 的 `data_root` 指定（也可 `--data-root` 或环境变量 `CML_DATA_ROOT`）；
- 所有脚本在仓库根运行，例如：
  `python scripts/start_preprocess.py --config configs/preprocess.yaml`
- 每次运行都会创建自包含的任务目录，日志/QC/manifest 都在其中，无需去多个目录复制；
- 退出码：`0` 成功，`2` 配置/运行级错误。
