"""CLI: `db-gen-ticket update [--force] [--config PATH] [--output-dir DIR]`."""

import argparse
import os
import re
import sys
import tomllib

from . import source, store

TYPE_RE = re.compile(r"^[a-z0-9_]+$")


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


def run(config_path, output_dir, force=False):
    stocks = load_config(config_path)
    os.makedirs(output_dir, exist_ok=True)

    type_names = sorted({s["type"] for s in stocks})
    type_files = {t: f"{t}.db" for t in type_names}

    list_conn = store.connect(os.path.join(output_dir, "list.db"))
    store.ensure_list(list_conn)

    stats = {"fetched": 0, "skipped": 0, "failed": 0, "inserted": 0, "updated": 0, "unchanged": 0}
    type_conns = {}
    try:
        for t in type_names:
            conn = store.connect(os.path.join(output_dir, type_files[t]))
            store.ensure_type(conn)
            type_conns[t] = conn

        for s in stocks:
            code, conn = s["code"], type_conns[s["type"]]
            if not force and store.has_data(conn, code):
                stats["skipped"] += 1
                print(f"skip   {code} (already in db)")
                continue
            try:
                rows = source.fetch_dividends(code)
            except Exception as err:
                stats["failed"] += 1
                print(f"FAILED {code}: {err}", file=sys.stderr)
                continue
            ins, upd, same = store.upsert_dividends(conn, rows)
            store.log_success(conn, code, len(rows))
            stats["fetched"] += 1
            stats["inserted"] += ins
            stats["updated"] += upd
            stats["unchanged"] += same
            print(f"fetch  {code}: {len(rows)} rows (+{ins} ~{upd} ={same})")

        store.upsert_list(list_conn, stocks, type_files)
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
    upd.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "update":
        return run(args.config, args.output_dir, args.force)
    return 2


if __name__ == "__main__":
    sys.exit(main())
