-- Offline copy of the warehouse: the two landed feeds and the v2 view.
-- The BigQuery version of the same view is in sql/bigquery/v2_view.sql.

-- What the old connector lands, and what dashboards read today.
CREATE TABLE old_campaign_daily (
  report_date   TEXT,     -- ISO date
  campaign_id   INTEGER,
  campaign_name TEXT,
  spend         REAL,     -- account currency, 2 decimals
  impressions   INTEGER,
  clicks        INTEGER,
  conversions   REAL
);

-- What the new connector lands: finer grain (one row per network), spend in micros, includes today's partial day.
CREATE TABLE raw_campaign_stats (
  segments_date TEXT,
  campaign_id   INTEGER,
  campaign_name TEXT,
  network       TEXT,
  cost_micros   INTEGER,
  impressions   INTEGER,
  clicks        INTEGER,
  conversions   REAL
);

-- The v2 view: built only on the new feed, but with the old table's columns, in the same order,
-- at the same grain (day x campaign). At cutover dashboards are pointed at it and nothing else changes.
-- run_settings holds the "as of" date (normally today). In BigQuery it is CURRENT_DATE(<account time zone>).
CREATE TABLE run_settings (as_of TEXT);

CREATE VIEW v2_campaign_daily AS
SELECT
  segments_date                          AS report_date,
  campaign_id,
  MAX(campaign_name)                     AS campaign_name,   -- latest name; the id is the key
  ROUND(SUM(cost_micros) / 1e6, 2)       AS spend,
  SUM(impressions)                       AS impressions,
  SUM(clicks)                            AS clicks,
  SUM(conversions)                       AS conversions
FROM raw_campaign_stats
WHERE segments_date < (SELECT as_of FROM run_settings)       -- stop at yesterday, like the old feed
GROUP BY segments_date, campaign_id;
