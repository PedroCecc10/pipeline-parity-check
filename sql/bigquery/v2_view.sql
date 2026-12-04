-- BigQuery reference: the v2 view. Placeholder names, replace before use:
--   your-project          GCP project
--   legacy_ads            dataset the old connector writes to (dashboards read legacy_ads.campaign_daily)
--   raw_ads               dataset the new connector writes to
--   ads_v2                dataset for the replacement views
--   UTC                   the ad account's time zone
--
-- Rule: same table name, same columns, same order, same types, same grain as the old table.
-- Anything the old connector did on purpose (rounding, stopping at yesterday) is reproduced here,
-- so the numbers on the dashboards do not move at cutover.

CREATE OR REPLACE VIEW `your-project.ads_v2.campaign_daily`
OPTIONS (description = 'Replacement for legacy_ads.campaign_daily, built on the new connector. Same columns, types and grain.')
AS
SELECT
  segments_date                                            AS report_date,
  campaign_id,
  ANY_VALUE(campaign_name HAVING MAX segments_date)       AS campaign_name,   -- latest name; the id is the key
  ROUND(SUM(cost_micros) / 1e6, 2)                         AS spend,
  SUM(impressions)                                         AS impressions,
  SUM(clicks)                                              AS clicks,
  CAST(SUM(conversions) AS FLOAT64)                        AS conversions
FROM `your-project.raw_ads.campaign_stats`                 -- one row per day x campaign x network
WHERE segments_date < CURRENT_DATE('UTC')         -- the old feed stops at yesterday
GROUP BY report_date, campaign_id;

-- Check before trusting it: the column lists must be identical (name, position, type).
SELECT
  COALESCE(o.column_name, v.column_name) AS column_name,
  o.ordinal_position AS old_position, v.ordinal_position AS v2_position,
  o.data_type AS old_type, v.data_type AS v2_type
FROM (SELECT * FROM `your-project.legacy_ads.INFORMATION_SCHEMA.COLUMNS` WHERE table_name = 'campaign_daily') o
FULL OUTER JOIN (SELECT * FROM `your-project.ads_v2.INFORMATION_SCHEMA.COLUMNS` WHERE table_name = 'campaign_daily') v
  USING (column_name)
WHERE o.column_name IS NULL OR v.column_name IS NULL
   OR o.ordinal_position != v.ordinal_position OR o.data_type != v.data_type;
-- Expect zero rows.
