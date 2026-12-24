# 股票分红数据库生成器设计

> 注：本文件为初版设计（5 只股票、单一 `type_cash` 类型）。当前 `config.toml` 已扩展为按股息率与连续分红筛选的股票池，并归并为 9 个类型库，核心表结构、字段口径与增量规则保持不变。

## 目的

按配置清单抓取指定 A 股的历史分红数据，生成 SQLite 数据文件，供业务服务按需读取。
数据增量维护：重复执行只写入变化，不重复抓取。

## 范围

- 5 只 A 股：600938.SH 中国海油、600941.SH 中国移动、601088.SH 中国神华、600900.SH 长江电力、600036.SH 招商银行
- 全部归入一个类型 `type_cash`，数据存 `type_cash.db`；清单存 `list.db`
- 港股（.HK）本版不做，代码格式已预留
- 分红方案数据（每 10 股派现/送股/转增、登记日、除权除息日、进度）；不抓股价、不复权

## 数据源

东方财富公开接口 `RPT_SHAREBONUS_DET`（datacenter-web.eastmoney.com/api/data/v1/get），按 `SECURITY_CODE` 查询。
已实测 5 只均返回数据。表字段映射：

| 表字段 | 来源 | 备注 |
|---|---|---|
| code | SECUCODE | 如 600938.SH |
| report_date | REPORT_DATE | 取日期部分 |
| plan_no | — | 同一 (code, report_date) 按 NOTICE_DATE 升序编号 1..n，公告缺失排最后 |
| ex_date | EX_DIVIDEND_DATE | 取日期部分 |
| record_date | EQUITY_RECORD_DATE | 取日期部分 |
| pay_date | — | 接口无直接字段，留空 |
| cash_per_10 | PRETAX_BONUS_RMB | 每 10 股税前派现 |
| bonus_per_10 | BONUS_RATIO | 每 10 股送股 |
| transfer_per_10 | IT_RATIO | 每 10 股转增 |
| status | ASSIGN_PROGRESS | 实施分配/预案等 |
| source | 固定 `eastmoney` | |
| fetched_at | 抓取时间 | UTC ISO8601 |

数值字段空值存 NULL。日期统一 `YYYY-MM-DD`。

## 配置

`config.toml`（项目根目录，可用 `--config` 指定）：

```toml
[[stocks]]
code = "600938.SH"
name = "中国海油"
type = "type_cash"
```

校验：code 非空且唯一、name 非空、type 非空且只含 `[a-z0-9_]`（防止路径注入）。

## 输出

```
list.db          清单
type_cash.db     类型分库
```

`list.db`:

```sql
CREATE TABLE stock_list (
  code TEXT PRIMARY KEY, name TEXT NOT NULL, type TEXT NOT NULL,
  db_file TEXT NOT NULL, updated_at TEXT NOT NULL
);
```

`type_cash.db`:

```sql
CREATE TABLE dividend (
  code TEXT NOT NULL, report_date TEXT NOT NULL, plan_no INTEGER NOT NULL DEFAULT 1,
  ex_date TEXT, record_date TEXT, pay_date TEXT,
  cash_per_10 REAL, bonus_per_10 REAL, transfer_per_10 REAL,
  status TEXT, source TEXT, fetched_at TEXT NOT NULL,
  PRIMARY KEY (code, report_date, plan_no)
);

CREATE TABLE fetch_log (
  code TEXT PRIMARY KEY, source TEXT NOT NULL,
  last_success_at TEXT NOT NULL, rows INTEGER NOT NULL
);
```

`dividend` 是稳定接口；`fetch_log` 是程序内部增量状态。

## 增量规则

1. 读配置校验，按 type 分组，每个 type 打开 `<type>.db`（自动创建表）。
2. 对每只股票：`fetch_log` 有记录且 `last_success_at` 在 30 天内且未加 `--force` → 跳过。
3. 请求接口、规范化，按 `(code, report_date, plan_no)` upsert；值未变化不更新 `fetched_at`。
4. 用 `kv`（写入 `list.db`）记录 `dividend_ref = <db_file>`，把 type 库与清单关联。
5. 写 `list.db` 的 `stock_list`（upsert）。
6. 输出统计：抓取/跳过/新增/更新/未变/失败；单只失败不中断，退出码非 0。
7. 重试：失败不写 `fetch_log`，下次自动重试。

## 命令行

`db-gen-ticket update [--force] [--config PATH] [--output-dir DIR]`

单条命令即完成初始化与增量更新。依赖仅标准库（urllib、tomllib、sqlite3）。

## 待实现时的选择（我的默认）

- `list.db` 中引用类型库用 `kv` 表 `dividend_ref`，不依赖动态 `ATTACH`/外键（SQLite 外键不能跨库指定文件名，需 ATTACH 才能用）。
- HTTP 超时 15 秒，失败重试 2 次，间隔 1 秒。
