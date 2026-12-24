<div align="center">

# db-gen-stock

**按配置清单抓取 A 股历史分红方案，生成可直接分发的 SQLite 数据库**

[![Python](https://img.shields.io/badge/Python-%E2%89%A53.14-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Dependencies](https://img.shields.io/badge/dependencies-0-4CAF50)](#)
[![SQLite](https://img.shields.io/badge/storage-SQLite-003B57?logo=sqlite&logoColor=white)](https://www.sqlite.org/)
[![License](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

</div>

## 目录

- [简介](#简介)
- [特性](#特性)
- [快速开始](#快速开始)
- [配置](#配置)
- [命令行](#命令行)
- [输出数据库](#输出数据库)
- [数据来源与字段映射](#数据来源与字段映射)
- [增量更新机制](#增量更新机制)
- [在业务代码中使用](#在业务代码中使用)
- [项目结构](#项目结构)
- [开发与规范](#开发与规范)
- [已知限制](#已知限制)
- [许可证](#许可证)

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

`db/` 下已包含本次生成的数据库文件并纳入版本管理；也可随时运行 `update` 重新生成或更新，SQLite 临时文件已在 `.gitignore` 中忽略。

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
db-gen-ticket update [--config PATH] [--output-dir DIR] [--force]
```

| 参数 | 默认值 | 说明 |
|---|---|---|
| `--config` | `config.toml` | 股票清单配置文件路径 |
| `--output-dir` | `db` | 数据库输出目录，不存在时自动创建 |
| `--force` | 关闭 | 忽略已有数据，强制重新抓取并更新 |

退出码：

| 退出码 | 含义 |
|---|---|
| `0` | 全部股票处理成功 |
| `1` | 至少一只股票抓取失败（其余股票已正常处理） |
| `2` | 命令行参数错误 |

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
  key   TEXT PRIMARY KEY,     -- dividend_ref:<type>
  value TEXT NOT NULL         -- 类型库文件名
);
```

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

## 数据来源与字段映射

数据来自东方财富公开接口 `RPT_SHAREBONUS_DET`（`datacenter-web.eastmoney.com/api/data/v1/get`），按 `SECURITY_CODE` 查询，每页 50 条，按 `REPORT_DATE` 倒序分页取全。

| 表字段 | 接口字段 | 说明 |
|---|---|---|
| `code` | `SECUCODE` | 如 `600938.SH` |
| `report_date` | `REPORT_DATE` | 取日期部分 |
| `plan_no` | — | 同一 `(code, report_date)` 按 `NOTICE_DATE` 升序编号 `1..n` |
| `ex_date` | `EX_DIVIDEND_DATE` | 取日期部分 |
| `record_date` | `EQUITY_RECORD_DATE` | 取日期部分 |
| `pay_date` | — | 接口无此字段，留空 |
| `cash_per_10` | `PRETAX_BONUS_RMB` | 每 10 股税前派现 |
| `bonus_per_10` | `BONUS_RATIO` | 每 10 股送股 |
| `transfer_per_10` | `IT_RATIO` | 每 10 股转增 |
| `status` | `ASSIGN_PROGRESS` | 实施分配 / 预案等 |
| `source` | 固定 `eastmoney` | |
| `fetched_at` | 本地抓取时间 | UTC ISO8601 |

约定：日期统一为 `YYYY-MM-DD`；数值空值存 `NULL`；时间戳统一为 UTC ISO8601（`Z` 结尾）。

## 增量更新机制

```mermaid
flowchart LR
    A[config.toml] --> B[校验配置并按 type 分组]
    B --> C{已有成功抓取记录<br/>且未指定 --force?}
    C -- 是 --> D[跳过该股票]
    C -- 否 --> E[东方财富接口分页抓取]
    E --> F[字段规范化]
    F --> G[按主键 upsert 到 type 库]
    G --> H[写入 fetch_log]
    D --> I[更新 list.db 清单]
    H --> I
    I --> J[输出统计并返回退出码]
```

1. 读取并校验配置，按 `type` 分组，打开或创建对应的 `<type>.db`，并确保 `list.db` 结构存在。
2. 对每只股票：若未加 `--force`，且 `fetch_log` 中有成功记录、`dividend` 中已有数据，则跳过。
3. 否则分页请求接口，每页最多尝试 3 次、每次间隔 1 秒；仍失败则输出 `FAILED` 并继续处理下一只。
4. 规范化数据后按 `(code, report_date, plan_no)` upsert：新增计入 `inserted`，字段有变化计入 `updated` 并刷新 `fetched_at`，无变化计入 `unchanged` 且不改动时间戳。
5. 抓取成功才写入 `fetch_log`；失败不写入，因此下次运行会自动重试。
6. 处理完成后 upsert `list.db.stock_list` 和 `kv`（`dividend_ref:<type>`）。
7. 输出汇总统计；存在失败时退出码为 `1`。

## 在业务代码中使用

通过清单库定位类型库，再查询分红明细：

```python
import sqlite3

list_conn = sqlite3.connect("db/list.db")
row = list_conn.execute(
    "SELECT name, db_file FROM stock_list WHERE code = ?", ("600938.SH",)
).fetchone()
name, db_file = row

conn = sqlite3.connect(f"db/{db_file}")
rows = conn.execute(
    """
    SELECT report_date, ex_date, record_date, cash_per_10, status
    FROM dividend
    WHERE code = ?
    ORDER BY report_date DESC, plan_no
    """,
    ("600938.SH",),
).fetchall()
```

也可以直接通过 `kv` 表读取类型库引用：

```sql
SELECT value FROM kv WHERE key = 'dividend_ref:type_energy';
```

## 项目结构

```text
db-gen-stock/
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
└── src/db_gen_ticket/
    ├── __init__.py              # 导出 main 入口
    ├── cli.py                   # 参数解析、配置校验、流程编排
    ├── source.py                # 接口抓取与数据规范化
    └── store.py                 # SQLite 建表、upsert、增量状态
```

## 开发与规范

- 仅使用 Python 标准库，新增第三方依赖需在评审中说明理由。
- 模块依赖保持单向：`cli → source`、`cli → store`，`source` 不触碰数据库，`store` 不发起网络请求。
- 数据契约、编码约定、验收步骤与变更清单见 [docs/project-standards.md](docs/project-standards.md)。
- 设计背景与字段口径见 [docs/design.md](docs/design.md)。
- 修改后可先在隔离目录验证，避免污染本地数据库：

  ```bash
  uv run db-gen-ticket update --output-dir /tmp/db-gen-test
  ```

## 已知限制

- 仅支持 A 股市场（`.SH` / `.SZ` 等），港股 `.HK` 在设计上预留但尚未实现。
- `pay_date`（派息日）数据源未提供，当前恒为 `NULL`。
- `store.REFRESH_DAYS = 30` 尚未生效：已成功抓取的股票在未加 `--force` 时会持续跳过，不会按 30 天自动刷新。
- 目前没有自动化测试套件，按 [docs/project-standards.md](docs/project-standards.md) 第 7 节手工验收。

## 许可证

本项目基于 [MIT License](LICENSE) 开源。
