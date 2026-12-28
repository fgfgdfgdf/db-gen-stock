"""CLI: `db-gen-ticket update [--force | --incremental [--since DATE]] [--config PATH] [--output-dir DIR]`."""

import argparse
import datetime
import os
import re
import sys
import tomllib

from . import source, store

TYPE_RE = re.compile(r"^[a-z0-9_]+$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
INCREMENTAL_KEY = "incremental_last_check"


def load_config(path):
    with open(path, "rb") as f:
        data = tomllib.load(f)
    stocks = data.get("stocks") or []
    if not stocks:
        raise ValueError("config has no [[stocks]] entries")
    seen = set()
    for s in stocks:
        code, name, typ = s.get("code"), s.get("name"), s.get("type")
        if not code or not name or not typ:
            raise ValueError(f"stock entry incomplete: {s}")
        if code in seen:
            raise ValueError(f"duplicate code: {code}")
        if not TYPE_RE.fullmatch(typ):
            raise ValueError(f"invalid type for {code}: {typ!r}")
        seen.add(code)
    return stocks


def _cst_today():
    """Current date in UTC+8 (Chinese announcement dates)."""
    return (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=8)).date()


def _parse_date(value, label):
    if not isinstance(value, str) or not DATE_RE.fullmatch(value):
        raise ValueError(f"invalid {label} (expected YYYY-MM-DD): {value!r}")
    try:
        return datetime.date.fromisoformat(value)
    except ValueError as err:
        raise ValueError(f"invalid {label} (expected YYYY-MM-DD): {value!r}") from err


def _resolve_since(conn, since, today):
    """Start date of a notice scan: explicit date, or previous check date minus one day."""
    if since is not None:
        start = _parse_date(since, "--since")
        if start > today:
            raise ValueError(f"--since cannot be in the future: {since}")
        return start
    cursor = store.get_kv(conn, INCREMENTAL_KEY)
    if cursor:
        return _parse_date(cursor, INCREMENTAL_KEY) - datetime.timedelta(days=1)
    return today - datetime.timedelta(days=1)


def run(config_path, output_dir, force=False, incremental=False, since=None):
    if force and incremental:
        raise ValueError("--force and --incremental are mutually exclusive")
    if since is not None and not incremental:
        raise ValueError("--since requires --incremental")

    stocks = load_config(config_path)
    os.makedirs(output_dir, exist_ok=True)

    type_names = sorted({s["type"] for s in stocks})
    type_files = {t: f"{t}.db" for t in type_names}

    list_conn = store.connect(os.path.join(output_dir, "list.db"))
    store.ensure_list(list_conn)

    stats = {"fetched": 0, "skipped": 0, "failed": 0, "inserted": 0, "updated": 0, "unchanged": 0}
    type_conns = {}
    try:
        since_date = _resolve_since(list_conn, since, _cst_today()) if incremental else None

        for t in type_names:
            conn = store.connect(os.path.join(output_dir, type_files[t]))
            store.ensure_type(conn)
            type_conns[t] = conn

        def fetch_stock(s):
            code, conn = s["code"], type_conns[s["type"]]
            try:
                rows = source.fetch_dividends(code)
            except Exception as err:
                stats["failed"] += 1
                print(f"FAILED {code}: {err}", file=sys.stderr)
                return
            ins, upd, same = store.upsert_dividends(conn, rows)
            store.log_success(conn, code, len(rows))
            stats["fetched"] += 1
            stats["inserted"] += ins
            stats["updated"] += upd
            stats["unchanged"] += same
            print(f"fetch  {code}: {len(rows)} rows (+{ins} ~{upd} ={same})")

        recent = None
        if incremental:
            since_str = since_date.isoformat()
            try:
                recent = source.fetch_recent_codes(since_str)
            except Exception as err:
                stats["failed"] += 1
                print(f"FAILED incremental scan since {since_str}: {err}", file=sys.stderr)
            else:
                targets = [s for s in stocks if s["code"] in recent]
                print(
                    f"incremental since={since_str}: announced={len(recent)} "
                    f"configured={len(targets)}"
                )
                for s in targets:
                    fetch_stock(s)
        else:
            for s in stocks:
                code, conn = s["code"], type_conns[s["type"]]
                if not force and store.has_data(conn, code):
                    stats["skipped"] += 1
                    print(f"skip   {code} (already in db)")
                    continue
                fetch_stock(s)

        store.upsert_list(list_conn, stocks, type_files)
        store.refresh_data_version(list_conn, type_conns)
        if incremental and recent is not None and stats["failed"] == 0:
            store.set_kv(list_conn, INCREMENTAL_KEY, _cst_today().isoformat())
    finally:
        list_conn.close()
        for c in type_conns.values():
            c.close()

    print(
        "done: fetched={fetched} skipped={skipped} failed={failed} "
        "inserted={inserted} updated={updated} unchanged={unchanged}".format(**stats)
    )
    return 1 if stats["failed"] else 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="db-gen-ticket")
    sub = parser.add_subparsers(dest="command", required=True)
    upd = sub.add_parser("update", help="fetch and upsert dividend data")
    upd.add_argument("--config", default="config.toml")
    upd.add_argument("--output-dir", default="db")
    mode = upd.add_mutually_exclusive_group()
    mode.add_argument("--force", action="store_true", help="refetch and upsert every configured stock")
    mode.add_argument(
        "--incremental",
        action="store_true",
        help="only refetch configured stocks with dividend notices since the last check",
    )
    upd.add_argument(
        "--since",
        metavar="YYYY-MM-DD",
        help="start date for --incremental (default: last successful check date minus one day)",
    )
    args = parser.parse_args(argv)
    if args.command == "update":
        if args.since and not args.incremental:
            upd.error("--since requires --incremental")
        return run(
            args.config,
            args.output_dir,
            force=args.force,
            incremental=args.incremental,
            since=args.since,
        )
    return 2


if __name__ == "__main__":
    sys.exit(main())
