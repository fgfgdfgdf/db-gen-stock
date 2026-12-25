"""Fetch Eastmoney dividend records (RPT_SHAREBONUS_DET) for an A-share code."""

import json
import time
import urllib.parse
import urllib.request

API = "https://datacenter-web.eastmoney.com/api/data/v1/get"
COLUMNS = (
    "SECUCODE,SECURITY_NAME_ABBR,REPORT_DATE,EX_DIVIDEND_DATE,EQUITY_RECORD_DATE,"
    "PRETAX_BONUS_RMB,BONUS_RATIO,IT_RATIO,ASSIGN_PROGRESS,NOTICE_DATE"
)
PAGE_SIZE = 50
RECENT_PAGE_SIZE = 500


class FetchError(RuntimeError):
    pass


def _get(params):
    url = API + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0", "Referer": "https://data.eastmoney.com/"},
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _fetch_page(sec_code, page):
    params = {
        "reportName": "RPT_SHAREBONUS_DET",
        "columns": COLUMNS,
        "filter": f'(SECURITY_CODE="{sec_code}")',
        "pageNumber": page,
        "pageSize": PAGE_SIZE,
        "sortColumns": "REPORT_DATE",
        "sortTypes": "-1",
    }
    last_err = None
    for attempt in range(3):
        try:
            body = _get(params)
            result = body.get("result") or {}
            return result.get("data") or [], int(result.get("pages") or 0)
        except Exception as err:  # network / json / schema errors all retryable
            last_err = err
            time.sleep(1)
    raise FetchError(f"fetch {sec_code} page {page} failed: {last_err}")


def _fetch_recent_page(since, page):
    params = {
        "reportName": "RPT_SHAREBONUS_DET",
        "columns": "SECUCODE",
        "filter": f"(NOTICE_DATE>='{since}')",
        "pageNumber": page,
        "pageSize": RECENT_PAGE_SIZE,
        "sortColumns": "NOTICE_DATE",
        "sortTypes": "-1",
    }
    last_err = None
    for attempt in range(3):
        try:
            body = _get(params)
            if body.get("success") is False:
                raise RuntimeError(body.get("message") or "eastmoney api error")
            result = body.get("result") or {}
            return result.get("data") or [], int(result.get("pages") or 0)
        except Exception as err:
            last_err = err
            time.sleep(1)
    raise FetchError(f"query notices since {since} page {page} failed: {last_err}")


def fetch_recent_codes(since):
    """Return SECUCODEs with dividend notices dated on/after since (YYYY-MM-DD)."""
    codes = set()
    page = 1
    while True:
        data, pages = _fetch_recent_page(since, page)
        for r in data:
            code = r.get("SECUCODE")
            if code:
                codes.add(code)
        if page >= pages:
            break
        page += 1
    return codes


def _date(value):
    return str(value)[:10] if value else None


def _num(value):
    return None if value is None else float(value)


def fetch_dividends(code):
    """Return normalized rows for a code like '600938.SH'."""
    sec_code = code.split(".")[0]
    raw = []
    page = 1
    while True:
        data, pages = _fetch_page(sec_code, page)
        raw.extend(data)
        if page >= pages:
            break
        page += 1

    rows = {}
    for r in raw:
        report_date = _date(r.get("REPORT_DATE"))
        if not report_date:
            continue
        key = (report_date, str(r.get("NOTICE_DATE") or "9999"))
        # Same report period can be announced several times; keep every announcement.
        seq = rows.setdefault(report_date, [])
        if key not in [k for k, _ in seq]:
            seq.append((key, r))

    out = []
    for report_date, entries in rows.items():
        entries.sort(key=lambda kv: kv[0])
        for plan_no, (_, r) in enumerate(entries, start=1):
            out.append(
                {
                    "code": code,
                    "report_date": report_date,
                    "plan_no": plan_no,
                    "ex_date": _date(r.get("EX_DIVIDEND_DATE")),
                    "record_date": _date(r.get("EQUITY_RECORD_DATE")),
                    "pay_date": None,
                    "cash_per_10": _num(r.get("PRETAX_BONUS_RMB")),
                    "bonus_per_10": _num(r.get("BONUS_RATIO")),
                    "transfer_per_10": _num(r.get("IT_RATIO")),
                    "status": r.get("ASSIGN_PROGRESS"),
                    "source": "eastmoney",
                }
            )
    out.sort(key=lambda d: (d["report_date"], d["plan_no"]))
    return out
