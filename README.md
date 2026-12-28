<div align="center">

# db-gen-stock

**按配置清单抓取 A 股历史分红方案，生成可直接分发的 SQLite 数据库**

[![Python](https://img.shields.io/badge/Python-%E2%89%A53.14-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Dependencies](https://img.shields.io/badge/dependencies-0-4CAF50)](#)
[![SQLite](https://img.shields.io/badge/storage-SQLite-003B57?logo=sqlite&logoColor=white)](https://www.sqlite.org/)
[![License](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

</div>

> 本项目为 [stock-rb-tree](https://github.com/fgfgdfgdf/stock-rb-tree) 仓库提供数据来源，生成的分红 SQLite 数据库可直接供其使用。

## 简介

`db-gen-stock` 是一套轻量的 A 股分红数据处理工具：读取 `config.toml` 中的股票清单，从东方财富公开接口抓取历史分红方案（每 10 股派现、送股、转增、登记日、除权除息日、分配进度等），规范化后写入 SQLite。产物按数据类型拆分为清单库 `list.db` 和类型分库（如 `type_energy.db`），业务服务可以直接拷贝数据库文件按需查询，无需额外部署数据库服务。

整个工具只使用 Python 标准库，无需安装任何第三方依赖。

## 特性

| 特性 | 说明 |
|---|---|
| 一条命令完成更新 | `db-gen-ticket update` 同时负责初始化、抓取、增量写入和清单维护 |
| 零第三方依赖 | 仅使用 `urllib`、`tomllib`、`sqlite3`、`argparse` 等标准库 |
| 按类型分库 | `list.db` 记录股票清单与类型库引用，各类型数据分别存放在 `<type>.db` |
| 幂等增量写入 | 按主键 `(code, report_date, plan_no)` upsert，内容未变化不更新时间戳 |
| 失败隔离 | 单只股票抓取失败不中断整批任务，不写入成功标记，下次运行自动重试 |
| 可重建产物 | 所有 SQLite 文件均可由命令重新生成，无需手工维护 |

## 快速开始

### 环境要求

- Python **3.14+**（见 `.python-version`）
- 包管理使用 [uv](https://docs.astral.sh/uv/)（可选）

### 安装与运行

```bash
git clone git@github.com:fgfgdfgdf/db-gen-stock.git
cd db-gen-stock

# 安装环境（uv 会自动创建 .venv 并安装当前项目）
uv sync

# 抓取并生成/更新数据库（默认读取 ./config.toml，输出到 ./db）
uv run db-gen-ticket update
```

也可以直接调用虚拟环境中的控制台脚本：

```bash
.venv/Scripts/db-gen-ticket.exe update   # Windows
.venv/bin/db-gen-ticket update           # macOS / Linux
```

执行时逐只输出状态，例如：

```text
skip   600938.SH (already in db)
fetch  600941.SH: 10 rows (+10 ~0 =0)
...
done: fetched=5 skipped=0 failed=0 inserted=91 updated=0 unchanged=0
```

`db/` 下已包含生成的数据库文件并纳入版本管理；也可随时运行 `update` 重新生成或更新，SQLite 临时文件已在 `.gitignore` 中忽略。

## 配置

默认读取项目根目录的 `config.toml`，可通过 `--config` 指定其他路径：

```toml
[[stocks]]
code = "600938.SH"   # 证券代码，格式 <代码>.<交易所>，如 600938.SH
name = "中国海油"     # 证券简称
type = "type_energy" # 数据类型，决定写入哪个分库；仅允许 [a-z0-9_]
```

配置校验规则（任一不满足将直接报错退出）：

- 至少存在一个 `[[stocks]]` 条目
- `code`、`name`、`type` 均不能为空
- `code` 不能重复
- `type` 只允许小写字母、数字和下划线（用于拼接文件名，防止路径注入）

仓库自带的 `config.toml` 收录 **1120 只** 满足以下条件的 A 股（截至 2026-12-24）：

- 近 12 个月已实施现金分红合计 ÷ 最新收盘价 > 2%；
- 2023、2024、2025 连续三个完整年度均有实施现金分红；
- 按东方财富行业一级分类归并为 9 个类型库，不做更细拆分。

| 类型 | 分组 | 数量 |
|---|---|---|
| `type_finance` | 金融 | 75 |
| `type_healthcare` | 医药生物 | 126 |
| `type_consumer` | 消费 | 240 |
| `type_energy` | 能源与公用事业 | 99 |
| `type_materials` | 材料 | 170 |
| `type_manufacturing` | 制造 | 257 |
| `type_tech` | 科技与传媒 | 61 |
| `type_transport` | 交通运输 | 58 |
| `type_realestate` | 地产与建筑 | 34 |

## 命令行

```text
db-gen-ticket update [--config PATH] [--output-dir DIR] [--force | --incremental [--since YYYY-MM-DD]]
```

| 参数 | 默认值 | 说明 |
|---|---|---|
| `--config` | `config.toml` | 股票清单配置文件路径 |
| `--output-dir` | `db` | 数据库输出目录，不存在时自动创建 |
| `--force` | 关闭 | 忽略已有数据，强制重新抓取并更新全部股票 |
| `--incremental` | 关闭 | 只刷新自上次检查以来有新分红公告的股票 |
| `--since YYYY-MM-DD` | 上次检查日期往前 1 天 | 配合 `--incremental` 指定公告起始日期 |

`--force` 与 `--incremental` 互斥；`--since` 必须与 `--incremental` 同时使用。

退出码：

| 退出码 | 含义 |
|---|---|
| `0` | 全部股票处理成功 |
| `1` | 公告扫描或至少一只股票抓取失败（其余股票已正常处理） |
| `2` | 命令行参数错误 |

### 每日增量检查

每天执行一次以下命令，只查询并更新有新增公告的股票：

```bash
uv run db-gen-ticket update --incremental

# 指定起始日期补查历史区间
uv run db-gen-ticket update --incremental --since 2026-12-01
```

执行逻辑：

1. 按 `NOTICE_DATE >= 起始日期` 分页查询东方财富分红公告，汇总涉及的 `SECUCODE`。
2. 只保留 `config.toml` 中配置的股票并逐只重新抓取，通过 upsert 写入新增或变化的记录。
3. 没有新增公告时通常只需 1～2 次接口请求；输出 `announced`（公告涉及股票数）和 `configured`（命中配置的股票数）。
4. 扫描与抓取全部成功后，将当天日期（UTC+8）写入 `list.db.kv` 的 `incremental_last_check`，下次默认从该日期往前 1 天重叠扫描；首次未指定 `--since` 时从昨天开始。
5. 扫描或抓取失败时不推进游标，下次运行自动重试。

### GitHub 每日自动更新

仓库内置 workflow `.github/workflows/daily-update.yml`：

- 每天北京时间 06:30（UTC 22:30）自动运行 `uv run db-gen-ticket update --incremental`；
- 若工作区有变化（包括 `db/` 数据库及其他变更文件），由 `github-actions[bot]` 一并提交并推送到 `main`，提交说明附带本次增量统计摘要；
- 支持在 GitHub 仓库的 **Actions → Daily Dividend Update → Run workflow** 手动触发。

首次启用需确认仓库 **Settings → Actions → General → Workflow permissions** 已允许读写（Read and write permissions）。

## 输出数据库

```text
db/
├── list.db          # 清单库：股票列表、类型库引用
└── type_energy.db   # 类型分库示例：分红明细、抓取记录
```

### `list.db`

```sql
CREATE TABLE stock_list (
  code       TEXT PRIMARY KEY,
  name       TEXT NOT NULL,
  type       TEXT NOT NULL,
  db_file    TEXT NOT NULL,   -- 所属类型库文件名，如 type_energy.db
  updated_at TEXT NOT NULL    -- UTC 时间，如 2026-12-23T09:28:27Z
);

CREATE TABLE kv (
  key   TEXT PRIMARY KEY,     -- dividend_ref:<type> / incremental_last_check / data_version
  value TEXT NOT NULL         -- 类型库文件名 / 最近一次增量检查日期 / 最新分红数据时间(UTC)
);
```

`kv.data_version`：所有行业库 `dividend.fetched_at` 的最大值（UTC，如 `2026-12-28T09:30:00Z`），每次 `update` 后写入，内容无变化时不改写。客户端只需下载 `list.db` 比较该值即可判断分红数据是否有更新（该值不变时无需下载任何 `type_*.db`）。

### `type_<type>.db`（如 `type_energy.db`）

```sql
CREATE TABLE dividend (
  code            TEXT    NOT NULL,
  report_date     TEXT    NOT NULL,  -- 报告期，YYYY-MM-DD
  plan_no         INTEGER NOT NULL,  -- 同报告期内的方案序号，从 1 开始
  ex_date         TEXT,              -- 除权除息日，YYYY-MM-DD
  record_date     TEXT,              -- 股权登记日，YYYY-MM-DD
  pay_date        TEXT,              -- 派息日，当前数据源未提供，恒为 NULL
  cash_per_10     REAL,              -- 每 10 股税前派现（元）
  bonus_per_10    REAL,              -- 每 10 股送股（股）
  transfer_per_10 REAL,              -- 每 10 股转增（股）
  status          TEXT,              -- 分配进度，如 实施分配 / 预案
  source          TEXT,              -- 数据来源，固定 eastmoney
  fetched_at      TEXT    NOT NULL,  -- 抓取时间，UTC ISO8601
  PRIMARY KEY (code, report_date, plan_no)
);

CREATE TABLE fetch_log (             -- 程序内部增量状态，不保证稳定
  code            TEXT PRIMARY KEY,
  source          TEXT NOT NULL,
  last_success_at TEXT NOT NULL,
  rows            INTEGER NOT NULL
);
```

`dividend` 是对外稳定的数据接口；`fetch_log` 仅用于记录抓取成功状态与判断是否跳过。

## 项目结构

```text
db-gen-stock/
├── .github/workflows/
│   └── daily-update.yml         # 每日增量更新并自动提交数据库
├── .gitignore
├── .python-version
├── LICENSE
├── README.md
├── config.toml                  # 股票清单配置
├── pyproject.toml               # 项目元数据与入口点 db-gen-ticket
├── uv.lock
├── docs/
│   ├── design.md                # 设计文档
│   └── project-standards.md     # 项目制作规范
├── db/                          # 生成的 SQLite 数据库
└── src/db_gen_ticket/
    ├── __init__.py              # 导出 main 入口
    ├── cli.py                   # 参数解析、配置校验、流程编排
    ├── source.py                # 接口抓取与数据规范化
    └── store.py                 # SQLite 建表、upsert、增量状态
```

## 已知限制

- 仅支持 A 股市场（`.SH` / `.SZ` 等），港股 `.HK` 在设计上预留但尚未实现。
- `pay_date`（派息日）数据源未提供，当前恒为 `NULL`。
- `store.REFRESH_DAYS = 30` 尚未生效：普通 `update` 模式下已成功抓取的股票仍会一直跳过；每日更新请使用 `--incremental`。
- 目前没有自动化测试套件。

## 许可证

本项目基于 [MIT License](LICENSE) 开源。
