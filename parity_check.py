#!/usr/bin/env python3
"""Checks that a new ingestion pipeline reproduces the old one before dashboards are switched over.

Loads the two feeds (CSV files) into an in-memory SQLite database, builds the v2 view on the new feed,
compares it with the old table day by day and campaign by campaign, and prints a report.

  python3 parity_check.py                      # sample data in sample_data/
  python3 parity_check.py --data-dir DIR --as-of 2025-03-31 --csv out/differences.csv

Exit code: 0 = PASS (safe to switch), 1 = FAIL (keep the old feed).
Needs only the Python 3 standard library.
"""
import argparse
import csv
import datetime as dt
import pathlib
import sqlite3
import sys

HERE = pathlib.Path(__file__).resolve().parent
SQL_DIR = HERE / "sql" / "sqlite"

# Days younger than this are "recent": ad platforms still restate them (late clicks, conversions
# attributed days after the click), so the two feeds may disagree for a while without anything being wrong.
SETTLE_DAYS = 7

# Loose tolerance for recent days. A difference passes if it is within MAX(abs, pct * old value).
# Settled days get no tolerance: they must match exactly (spend to the cent).
RECENT_TOLERANCE = {
    "spend_abs": 3.0,   "spend_pct": 0.02,
    "impr_abs": 20,     "impr_pct": 0.01,
    "clicks_abs": 2,    "clicks_pct": 0.02,
    "conv_abs": 1.0,    "conv_pct": 0.10,
}

FILES = {"old_campaign_daily": "old_campaign_daily.csv", "raw_campaign_stats": "new_campaign_stats_raw.csv"}
FAILING = {"mismatch", "only in old", "only in new"}


def load(db, data_dir):
    db.executescript((SQL_DIR / "schema.sql").read_text())
    for table, name in FILES.items():
        with open(pathlib.Path(data_dir) / name, newline="") as f:
            reader = csv.DictReader(f)
            cols = reader.fieldnames
            db.executemany(f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                           ([row[c] for c in cols] for row in reader))


def run_check(data_dir, as_of=None, settle_days=SETTLE_DAYS):
    """Returns a dict with everything the report needs."""
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    load(db, data_dir)

    old_last = db.execute("SELECT MAX(report_date) FROM old_campaign_daily").fetchone()[0]
    as_of = dt.date.fromisoformat(as_of) if as_of else dt.date.fromisoformat(old_last) + dt.timedelta(days=1)
    settled_until = as_of - dt.timedelta(days=settle_days + 1)
    db.execute("INSERT INTO run_settings VALUES (?)", (as_of.isoformat(),))

    # 1. Same columns, same order, so dashboards do not notice the switch.
    def columns(name):
        return [r["name"] for r in db.execute(f"PRAGMA table_info({name})")]
    old_cols, v2_cols = columns("old_campaign_daily"), columns("v2_campaign_daily")

    # 2. Freshness: the new feed must already have yesterday.
    new_last = db.execute("SELECT MAX(report_date) FROM v2_campaign_daily").fetchone()[0]
    yesterday = (as_of - dt.timedelta(days=1)).isoformat()

    # 3. Day x campaign comparison.
    params = dict(RECENT_TOLERANCE, settled_until=settled_until.isoformat())
    rows = [dict(r) for r in db.execute((SQL_DIR / "compare.sql").read_text(), params)]
    db.close()

    problems = []
    if old_cols != v2_cols:
        problems.append(f"v2 view columns {v2_cols} differ from the old table {old_cols}")
    if new_last is None or new_last < yesterday:
        problems.append(f"new feed is late: latest day {new_last}, expected {yesterday}")
    problems += [r for r in rows if r["period"] == "settled" and r["status"] in FAILING]

    return {
        "as_of": as_of, "settled_until": settled_until, "settle_days": settle_days,
        "first_day": rows[0]["report_date"] if rows else None, "last_day": yesterday,
        "columns_match": old_cols == v2_cols, "columns": v2_cols, "new_last": new_last,
        "rows": rows, "problems": problems,
        "watch": [r for r in rows if r["period"] == "recent" and r["status"] in FAILING | {"beyond tolerance"}],
        "passed": not problems,
    }


def _day_status(rows):
    """Worst status of a day's rows: one summary line per day."""
    order = ["match", "within tolerance", "beyond tolerance", "mismatch", "only in new", "only in old"]
    return max((r["status"] for r in rows), key=order.index)


def _describe(r):
    if r["status"] in ("only in old", "only in new"):
        return r["status"]
    parts = []
    for label, a, b, fmt in (("spend", "old_spend", "new_spend", "{:.2f}"),
                             ("impressions", "old_impressions", "new_impressions", "{:.0f}"),
                             ("clicks", "old_clicks", "new_clicks", "{:.0f}"),
                             ("conversions", "old_conversions", "new_conversions", "{:g}")):
        if abs(r[b] - r[a]) >= 0.005:
            diff = "{:+" + fmt[2:]
            parts.append(f"{label} {fmt.format(r[a])} old vs {fmt.format(r[b])} new ({diff.format(r[b] - r[a])})")
    return ", ".join(parts)


def render(res):
    rows = res["rows"]
    days = {}
    for r in rows:
        days.setdefault(r["report_date"], []).append(r)
    by_period = {"settled": {}, "recent": {}}
    for d, rs in days.items():
        status = _day_status(rs)
        period = rs[0]["period"]
        by_period[period][status] = by_period[period].get(status, 0) + 1

    def counts(period):
        c = by_period[period]
        total = sum(c.values())
        rest = ", ".join(f"{n} {s}" for s, n in sorted(c.items()) if s != "match")
        return f"{total} days, {c.get('match', 0)} match" + (f", {rest}" if rest else "")

    n_bad_days = len({p["report_date"] for p in res["problems"] if isinstance(p, dict)})
    if res["passed"]:
        verdict = ("PASS. Every settled day matches the old pipeline. "
                   "It is safe to point the dashboards at the v2 views.")
    else:
        verdict = (f"FAIL. {len(res['problems'])} problem(s) on {n_bad_days} settled day(s). "
                   "Keep the dashboards on the old pipeline and look at the list below.")

    out = [f"Pipeline parity report, as of {res['as_of']}", "", verdict, "",
           "What was compared",
           f"  Old feed (what dashboards read now) vs v2 view (built on the new feed), per day and campaign.",
           f"  Settled days {res['first_day']} to {res['settled_until']}: must match exactly.",
           f"  Recent days  {res['settled_until'] + dt.timedelta(days=1)} to {res['last_day']}: "
           f"the platform may still restate them, so a small difference is allowed.",
           f"  Today ({res['as_of']}) is left out: the old feed stops at yesterday and so does the v2 view.",
           "",
           "Results",
           f"  Columns:       {'same names and order as the old table' if res['columns_match'] else 'DIFFERENT, see problems'}",
           f"  Freshness:     new feed has data up to {res['new_last']}",
           f"  Settled days:  {counts('settled')}",
           f"  Recent days:   {counts('recent')}",
           ""]

    if res["problems"]:
        out.append("Problems (these block the switch)")
        for p in res["problems"]:
            if isinstance(p, dict):
                out.append(f"  {p['report_date']}  {p['campaign_name']:<16} {_describe(p)}")
            else:
                out.append(f"  {p}")
        out.append("")
    if res["watch"]:
        out.append("Watch (recent days beyond tolerance; re-check once they settle)")
        for r in res["watch"]:
            out.append(f"  {r['report_date']}  {r['campaign_name']:<16} {_describe(r)}")
        out.append("")
    within = [r for r in rows if r["status"] == "within tolerance"]
    if within:
        out.append("Within tolerance (recent days, no action)")
        for r in within:
            out.append(f"  {r['report_date']}  {r['campaign_name']:<16} {_describe(r)}")
        out.append("")
    return "\n".join(out).rstrip() + "\n"


def write_csv(res, path):
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    diff = [r for r in res["rows"] if r["status"] != "match"]
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(res["rows"][0].keys()))
        w.writeheader()
        w.writerows(diff)
    return len(diff)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data-dir", default=HERE / "sample_data", help="folder with the two CSV files")
    ap.add_argument("--as-of", help="YYYY-MM-DD, normally today (default: the day after the old feed's last day)")
    ap.add_argument("--settle-days", type=int, default=SETTLE_DAYS, help="days a platform may still restate")
    ap.add_argument("--csv", help="also write every row that is not an exact match to this CSV file")
    args = ap.parse_args(argv)

    res = run_check(args.data_dir, args.as_of, args.settle_days)
    print(render(res), end="")
    if args.csv:
        print(f"\n{write_csv(res, args.csv)} differing row(s) written to {args.csv}")
    return 0 if res["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
