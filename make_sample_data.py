#!/usr/bin/env python3
"""Writes the two invented sample feeds in sample_data/.

Both feeds describe the same ad account for March 2025:

  old_campaign_daily.csv      the old connector: one row per day and campaign, the table dashboards read today.
                              It stops at yesterday.
  new_campaign_stats_raw.csv  the new connector: one row per day, campaign and network, spend in micros.
                              It also holds today's partial day.

Every number is invented. With plant=True a few differences are planted so the report has something to find:

  settled days (must match, so these fail the check)
    2025-03-05  Generic search   the new feed lost its "partner" network row
    2025-03-12  Retargeting      the campaign is missing from the new feed that day
    2025-03-18  Brand search     the new feed has 2 more conversions
  recent days (the platform may still restate them)
    2025-03-27  Display          spend +1.5% and 1 more click: within the loose tolerance
    2025-03-29  Generic search   25 more clicks: beyond tolerance, reported as "watch"

Run it to rebuild the CSVs:  python3 make_sample_data.py
"""
import csv
import datetime as dt
import pathlib
import random

FIRST_DAY = dt.date(2025, 3, 1)
TODAY = dt.date(2025, 3, 31)          # the "as of" date of the sample: the new feed has a partial day for it

# campaign_id, name, networks
CAMPAIGNS = [
    (1001, "Brand search", ["main", "partner"]),
    (1002, "Generic search", ["main", "partner"]),
    (1003, "Display", ["main"]),
    (1004, "Retargeting", ["main"]),
]

OLD_COLUMNS = ["report_date", "campaign_id", "campaign_name", "spend", "impressions", "clicks", "conversions"]
NEW_COLUMNS = ["segments_date", "campaign_id", "campaign_name", "network",
               "cost_micros", "impressions", "clicks", "conversions"]


def _truth(rng):
    """The 'real' platform numbers, one row per day x campaign x network."""
    rows = []
    day = FIRST_DAY
    while day <= TODAY:
        for cid, name, networks in CAMPAIGNS:
            for net in networks:
                impressions = rng.randint(800, 6000)
                clicks = rng.randint(10, max(11, impressions // 40))
                cents = rng.randint(clicks * 20, clicks * 90)     # whole cents, so rounding never differs
                conversions = rng.randint(0, 8) / 2               # attribution can give half conversions
                if day == TODAY:                                  # partial day: only the morning so far
                    impressions, clicks, cents, conversions = impressions // 3, clicks // 3, cents // 3, 0.0
                rows.append({"segments_date": day.isoformat(), "campaign_id": cid, "campaign_name": name,
                             "network": net, "cost_micros": cents * 10_000, "impressions": impressions,
                             "clicks": clicks, "conversions": conversions})
        day += dt.timedelta(days=1)
    return rows


def _old_from(new_rows):
    """The old connector's view of the same data: per day x campaign, spend in currency, stops at yesterday."""
    agg = {}
    for r in new_rows:
        if r["segments_date"] >= TODAY.isoformat():
            continue
        key = (r["segments_date"], r["campaign_id"])
        a = agg.setdefault(key, {"report_date": r["segments_date"], "campaign_id": r["campaign_id"],
                                 "campaign_name": r["campaign_name"], "micros": 0,
                                 "impressions": 0, "clicks": 0, "conversions": 0.0})
        a["micros"] += r["cost_micros"]
        a["impressions"] += r["impressions"]
        a["clicks"] += r["clicks"]
        a["conversions"] += r["conversions"]
    out = []
    for a in agg.values():
        a["spend"] = f"{a.pop('micros') / 1e6:.2f}"
        out.append(a)
    return out


def _find(rows, day, cid, network=None):
    return [r for r in rows if r["segments_date"] == day and r["campaign_id"] == cid
            and (network is None or r["network"] == network)]


def build(plant=True, seed=7):
    """Returns (old_rows, new_rows). With plant=False the two feeds agree everywhere."""
    rng = random.Random(seed)
    new_rows = _truth(rng)
    old_rows = _old_from(new_rows)        # the old feed is built before any plant, so plants only touch the new feed
    if plant:
        for r in _find(new_rows, "2025-03-05", 1002, "partner"):
            new_rows.remove(r)
        for r in _find(new_rows, "2025-03-12", 1004):
            new_rows.remove(r)
        _find(new_rows, "2025-03-18", 1001, "main")[0]["conversions"] += 2
        r = _find(new_rows, "2025-03-27", 1003, "main")[0]
        r["cost_micros"] = round(r["cost_micros"] * 1.015 / 10_000) * 10_000
        r["clicks"] += 1
        _find(new_rows, "2025-03-29", 1002, "main")[0]["clicks"] += 25
    return old_rows, new_rows


def write(folder, plant=True):
    folder = pathlib.Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    old_rows, new_rows = build(plant)
    for name, columns, rows in (("old_campaign_daily.csv", OLD_COLUMNS, old_rows),
                                ("new_campaign_stats_raw.csv", NEW_COLUMNS, new_rows)):
        with open(folder / name, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
    return folder


if __name__ == "__main__":
    out = write(pathlib.Path(__file__).resolve().parent / "sample_data")
    print(f"wrote {out}/old_campaign_daily.csv and {out}/new_campaign_stats_raw.csv")
