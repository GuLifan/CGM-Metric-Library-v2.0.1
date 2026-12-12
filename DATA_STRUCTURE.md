# 数据根目录说明（CML_DATA_ROOT）

> PATH: DATA_STRUCTURE.md
> VERSION: CGM Metric Library v2.0.1
> LAST UPDATED: 2026-12-12 LIFANGU
> INTRODUCTION: 说明仓库外的数据根目录如何创建、每个子目录放什么、如何与配置对接。

本仓库**只放代码与文档，不放任何患者数据**。所有原始数据、request list、清洗结果、运行日志、计算结果与交付文件都放在仓库外的**数据根目录**（下称 `CML_DATA_ROOT`）。

## 1. 如何创建数据根

在任意磁盘位置新建一个目录，例如 Windows：

```text
D:\LifanDataAgent\CGM-Metric-Library-v2.0.1\CML_DATA_ROOT_local
```

然后把它的绝对路径填到 `configs/*.yaml` 的 `data_root`（或设置环境变量 `CML_DATA_ROOT`，并在 yaml 中写 `data_root: ${CML_DATA_ROOT}`）。运行脚本时也可用 `--data-root` 临时覆盖。

## 2. 目录结构（需要手动建立一级目录）

```text
CML_DATA_ROOT/
├── 00_original/                 # 原始导出（只读）
│   └── <数据源>/
│       ├── export_<日期>/       # 按上游交付批次分目录（可选）
│       └── ...
├── 01_database/                 # 规范化数据（预处理输出，或上游已清洗数据）
│   ├── _meta/                   # 预处理任务目录（日志/QC/manifest/配置快照）
│   │   └── preprocess_<YYYYMMDD_HHMMSS>/
│   │       ├── configs/
│   │       ├── logs/
│   │       ├── qc/
│   │       ├── manifest.json
│   │       └── checksums.sha256
│   └── <数据源>/
│       ├── batch01/             # 与配置 output_subdir 对应，内部镜像输入结构
│       ├── batch02/
│       └── manifest.json        # 数据源级别说明（来源/批次/最近任务，可选）
├── 02_requests/                 # request list 及一次性合法性校验结果
│   └── <批次>/
│       ├── RL_<request>.csv      # request list（输入，只读）
│       └── _validated/
│           └── <request_stem>/   # 一次校验的完整产物
│               ├── parquet/      # 扁平 Parquet（*.parquet）
│               ├── index.sqlite  # 六列计算索引
│               ├── logs/         # 校验日志
│               ├── qc/           # qc_records.jsonl、qc_summary.json、soft_error_cgm/
│               └── reports/      # validation_report.csv、manifest.json、配置快照
├── 03_runs/                     # 每次计算一个自包含目录（见第 4 节）
│   └── <日期>_<数据源>_<request_list>_<批次号>/
├── 04_archive/                  # 已交付/冻结：整个 run 目录移入
│   └── <run_id>/
└── 05_temp/                     # 临时文件/可清理内容
```

## 3. 一次预处理 job 的目录内容

```text
01_database/_meta/preprocess_<YYYYMMDD_HHMMSS>/
├── configs/preprocess.yaml      # 本次配置快照（只读）
├── logs/<批次名>.log            # 每批一个日志
├── qc/qc_records.jsonl          # 逐文件 QC 记录
├── qc/qc_summary.json           # 批次汇总
├── manifest.json                # 输入/输出、配置哈希、统计、输出文件哈希
└── checksums.sha256             # 输出 CSV 的 SHA-256 清单
```

> 一次运行一个 job 目录；复制/归档只需拿这一个目录，不需要去多个文件夹拷贝日志和 QC。

## 4. 一次计算 run 的目录内容

```text
03_runs/<YYYYMMDD>_<数据源>_<request_list>_<批次号>/
├── run_manifest.json            # 运行的元数据与输入/输出哈希
├── checksums.sha256
├── configs/                     # 本次三份配置快照
├── inputs/                      # 输入引用（如校验索引路径；不复制原始数据）
├── logs/                        # 本次全部日志
├── qc/                          # 本次 QC 记录与报告
├── work/                        # 时间窗口等中间数据
├── results/                     # 计算结果原始数据
└── export/                      # 交付表格、报告、压缩包与 SHA256SUMS
```

命名规则：`<日期>_<数据源>_<request list>_<批次号>`；同一数据和 request list 的多个批次用 `batch01`、`batch02` 区分，互不覆盖。

## 5. 使用约定

1. `00_original/` 只读；程序绝不修改原始文件。
2. 上游已清洗的数据可直接放到 `01_database/<数据源>/`，跳过预处理板块。
3. request list 属敏感数据，只放 `02_requests/`，不要放进仓库。
4. `03_runs/` 下的目录是计算与交付的最小单元：日志、QC、结果、导出都在同一个目录里。
5. `04_archive/` 用于冻结已交付结果（整个 run 目录移入）。
6. 本数据根目录**不得**提交到 Git；仓库的 `.gitignore` 已忽略数据类扩展名与相关目录。

## 6. 最小创建命令（Windows PowerShell）

```powershell
$root = "D:\LifanDataAgent\CGM-Metric-Library-v2.0.1\CML_DATA_ROOT_local"
foreach ($d in "00_original","01_database","02_requests","03_runs","04_archive","05_temp") {
    New-Item -ItemType Directory -Path (Join-Path $root $d) -Force | Out-Null
}
```
