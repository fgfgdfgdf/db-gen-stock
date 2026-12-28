"""SQLite storage for list.db and per-type dividend databases."""

import sqlite3
import time

REFRESH_DAYS = 30

DIVIDEND_COLS = (
    "code", "report_date", "plan_no", "ex_date", "record_date", "pay_date",
    "cash_per_10", "bonus_per_10", "transfer_per_10", "status", "source", "fetched_at",
)

SCHEMA_LIST = [
    """CREATE TABLE IF NOT EXISTS stock_list (
        code TEXT PRIMARY KEY, name TEXT NOT NULL, type TEXT NOT NULL,
        db_file TEXT NOT NULL, updated_at TEXT NOT NULL)""",
    "CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
]

SCHEMA_TYPE = [
    f"""CREATE TABLE IF NOT EXISTS dividend (
        code TEXT NOT NULL, report_date TEXT NOT NULL, plan_no INTEGER NOT NULL,
        ex_date TEXT, record_date TEXT, pay_date TEXT,
        cash_per_10 REAL, bonus_per_10 REAL, transfer_per_10 REAL,
        status TEXT, source TEXT, fetched_at TEXT NOT NULL,
        PRIMARY KEY (code, report_date, plan_no))""",
    """CREATE TABLE IF NOT EXISTS fetch_log (
        code TEXT PRIMARY KEY, source TEXT NOT NULL,
        last_success_at TEXT NOT NULL, rows INTEGER NOT NULL)""",
]


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def connect(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def ensure_list(conn):
    for sql in SCHEMA_LIST:
        conn.execute(sql)
    conn.commit()


def ensure_type(conn):
    for sql in SCHEMA_TYPE:
        conn.execute(sql)
    conn.commit()


def get_kv(conn, key):
    """Return the kv value for key, or None when absent."""
    row = conn.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
    return row[0] if row else None


def set_kv(conn, key, value):
    conn.execute(
        "INSERT INTO kv (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, value),
    )
    conn.commit()


def has_data(conn, code):
    """True when this code already has a successful fetch recorded and rows in dividend."""
    logged = conn.execute("SELECT 1 FROM fetch_log WHERE code=?", (code,)).fetchone()
    rows = conn.execute("SELECT 1 FROM dividend WHERE code=? LIMIT 1", (code,)).fetchone()
    return bool(logged and rows)


def upsert_dividends(conn, rows, fetched_at=None):
    """Upsert by (code, report_date, plan_no). Return (inserted, updated, unchanged)."""
    fetched_at = fetched_at or _now()
    inserted = updated = unchanged = 0
    for r in rows:
        old = conn.execute(
            "SELECT * FROM dividend WHERE code=? AND report_date=? AND plan_no=?",
            (r["code"], r["report_date"], r["plan_no"]),
        ).fetchone()
        if old is None:
            conn.execute(
                f"INSERT INTO dividend ({','.join(DIVIDEND_COLS)}) VALUES ({','.join('?' * len(DIVIDEND_COLS))})",
                tuple(r.get(c) if c != "fetched_at" else fetched_at for c in DIVIDEND_COLS),
            )
            inserted += 1
            continue
        old_vals = tuple(old[c] for c in DIVIDEND_COLS if c != "fetched_at")
        new_vals = tuple(r.get(c) for c in DIVIDEND_COLS if c != "fetched_at")
        if old_vals == new_vals:
            unchanged += 1
            continue
        conn.execute(
            f"UPDATE dividend SET {', '.join(f'{c}=?' for c in DIVIDEND_COLS[2:])} "
            "WHERE code=? AND report_date=? AND plan_no=?",
            tuple(r.get(c) if c != "fetched_at" else fetched_at for c in DIVIDEND_COLS[2:])
            + (r["code"], r["report_date"], r["plan_no"]),
        )
        updated += 1
    conn.commit()
    return inserted, updated, unchanged


def log_success(conn, code, rows, source="eastmoney"):
    conn.execute(
        "INSERT INTO fetch_log (code, source, last_success_at, rows) VALUES (?,?,?,?) "
        "ON CONFLICT(code) DO UPDATE SET source=excluded.source, "
        "last_success_at=excluded.last_success_at, rows=excluded.rows",
        (code, source, _now(), rows),
    )
    conn.commit()


def upsert_list(conn, stocks, type_files, now=None):
    """Upsert stock_list rows and the per-type dividend_ref kv entries."""
    now = now or _now()
    for s in stocks:
        conn.execute(
            "INSERT INTO stock_list (code, name, type, db_file, updated_at) VALUES (?,?,?,?,?) "
            "ON CONFLICT(code) DO UPDATE SET name=excluded.name, type=excluded.type, "
            "db_file=excluded.db_file, updated_at=excluded.updated_at "
            "WHERE name IS NOT excluded.name OR type IS NOT excluded.type OR db_file IS NOT excluded.db_file",
            (s["code"], s["name"], s["type"], type_files[s["type"]], now),
        )
    for t, f in type_files.items():
        conn.execute(
            "INSERT INTO kv (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (f"dividend_ref:{t}", f),
        )
    conn.commit()


DATA_VERSION_KEY = "data_version"


def refresh_data_version(list_conn, type_conns):
    """Record the newest dividend fetched_at across type dbs into list.db kv.data_version.

    Clients compare this value to decide whether dividend data changed: it only moves
    when a dividend row is inserted or updated (unchanged rows keep their old fetched_at).
    Returns the version string, or None when no dividend rows exist.
    """
    latest = None
    for conn in type_conns.values():
        row = conn.execute("SELECT MAX(fetched_at) FROM dividend").fetchone()
        if row and row[0] and (latest is None or row[0] > latest):
            latest = row[0]
    if latest is None:
        return None
    if get_kv(list_conn, DATA_VERSION_KEY) != latest:
        set_kv(list_conn, DATA_VERSION_KEY, latest)
    return latest
