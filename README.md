# pipeline-parity-check

A small check that proves a new data ingestion pipeline gives the same numbers as the old one before reporting is switched over to it. It compares two feeds of the same ad-platform data day by day and campaign by campaign, allows for days the platform is still restating, and prints a pass/fail report that a non-engineer can read. It runs offline on invented sample data with Python and SQLite, and the same SQL is included for BigQuery.

This is a generic version of a system I built and run in production. Names and data are invented.

## The problem

An online school moved its ad data (Google Ads, Meta) from one connector to another, for example to Airbyte. Dashboards read the old connector's tables. Switching them over is only safe if the new pipeline gives the same spend, clicks, impressions and conversions, day by day, and if the tables the dashboards read keep their names and columns.

Two things make a plain "do the totals match" check misleading:

- **Recent days still move.** Ad platforms restate the last few days: late clicks arrive, conversions are attributed days after the click. Two feeds pulled a few hours apart disagree on those days even when both are correct.
- **The new feed has a different shape.** Here it lands one row per network instead of per campaign, spend in micros instead of currency, and it already holds today's partial day.

## How it works

```mermaid
flowchart TD
    A[Ad platform] --> B[Old connector]
    A --> C[New connector]
    B --> D[Old table<br/>what dashboards read today]
    C --> E[Raw table<br/>finer grain, spend in micros]
    E --> F[v2 view<br/>same name, columns and grain as the old table]
    D --> G[Compare per day and campaign]
    F --> G
    G --> H{Day is settled?<br/>8 or more days back}
    H -- yes --> I[Must match exactly]
    H -- no --> J[Loose tolerance<br/>platform may still restate]
    I --> K[Report: PASS or FAIL,<br/>list of days and rows that disagree]
    J --> K
    K --> L[Cutover: old table name becomes a view on v2]
```

The rules:

- **Settled days** (8 or more days back) must match exactly: impressions, clicks and conversions equal, spend to the cent. Any difference, or a campaign-day present in only one feed, fails the check.
- **Recent days** (the 7 days before today) pass if each difference is within `MAX(absolute, percent of the old value)`: spend 3.00 or 2%, impressions 20 or 1%, clicks 2 or 2%, conversions 1 or 10%. A recent day beyond that is listed under "Watch", not as a failure, and is checked again once it settles.
- **Today** is left out. The old feed stops at yesterday, so the v2 view does too.
- **Columns**: the v2 view must have the old table's column names in the same order.
- **Freshness**: the new feed must already have yesterday.

The tolerances and the settle window are constants at the top of `parity_check.py`.

## Run it

Needs Python 3.9 or later. Nothing to install.

```bash
python3 parity_check.py                          # sample data, prints the report
python3 parity_check.py --csv out/differences.csv   # also writes every non-matching row
python3 -m unittest discover tests               # checks that the planted differences are found
```

Exit code 0 means PASS, 1 means FAIL, so it can run from a scheduler and alert on failure.

To use your own data, put two CSV files with the same columns as the ones in `sample_data/` in a folder and pass `--data-dir FOLDER --as-of YYYY-MM-DD`.

## Sample report

The sample data has five planted differences: three on settled days, two on recent days.

```text
Pipeline parity report, as of 2025-03-31

FAIL. 3 problem(s) on 3 settled day(s). Keep the dashboards on the old pipeline and look at the list below.

What was compared
  Old feed (what dashboards read now) vs v2 view (built on the new feed), per day and campaign.
  Settled days 2025-03-01 to 2025-03-23: must match exactly.
  Recent days  2025-03-24 to 2025-03-30: the platform may still restate them, so a small difference is allowed.
  Today (2025-03-31) is left out: the old feed stops at yesterday and so does the v2 view.

Results
  Columns:       same names and order as the old table
  Freshness:     new feed has data up to 2025-03-30
  Settled days:  23 days, 20 match, 2 mismatch, 1 only in old
  Recent days:   7 days, 5 match, 1 beyond tolerance, 1 within tolerance

Problems (these block the switch)
  2025-03-05  Generic search   spend 21.71 old vs 7.12 new (-14.59), impressions 5818 old vs 3642 new (-2176), ...
  2025-03-12  Retargeting      only in old
  2025-03-18  Brand search     conversions 4 old vs 6 new (+2)

Watch (recent days beyond tolerance; re-check once they settle)
  2025-03-29  Generic search   clicks 99 old vs 124 new (+25)

Within tolerance (recent days, no action)
  2025-03-27  Display          spend 17.70 old vs 17.97 new (+0.27), clicks 21 old vs 22 new (+1)
```

On real data, the first FAIL is usually a modelling gap in the v2 view, not a broken connector: a missing network, a rounding rule, a campaign that was renamed. Fix the view, run the check again, and keep it running daily until every settled day has passed at least once.

## Code layout

| Path | What it is |
|---|---|
| `parity_check.py` | Loads the two CSV feeds into in-memory SQLite, runs the SQL, prints the report, sets the exit code. |
| `sql/sqlite/schema.sql` | The two landed tables and the v2 view. |
| `sql/sqlite/compare.sql` | The day x campaign comparison with the settled window and the tolerance rules. |
| `sql/bigquery/v2_view.sql` | The v2 view for BigQuery, plus a query that checks its columns against the old table. |
| `sql/bigquery/parity_daily.sql` | The comparison for BigQuery: the rows that disagree and a pass/fail line per period. |
| `sql/bigquery/cutover.sql` | The switch: freeze the old table, replace it with a view of the same name on v2, and the rollback. |
| `make_sample_data.py` | Writes the invented sample feeds, with or without the planted differences. |
| `sample_data/` | The two sample CSV files. |
| `tests/test_parity_check.py` | Checks that the planted differences are found, that clean data passes and that a late feed fails. |

The BigQuery files use placeholder names (`your-project`, `legacy_ads`, `raw_ads`, `ads_v2`). Replace them before running.

## Limits

- One ad platform and one table. In practice there is one v2 view per old table, and the check runs once per view.
- Conversions on some platforms keep moving for weeks. If that is the case for yours, raise `SETTLE_DAYS` or check conversions on a separate, longer window.
- The check compares the feeds with each other, not with the ad platform's own UI. If both connectors are wrong in the same way, it passes.

## License

MIT. See [LICENSE](LICENSE).
