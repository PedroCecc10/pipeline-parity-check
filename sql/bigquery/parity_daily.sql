-- BigQuery reference: the day x campaign comparison. Read-only.
-- Same logic as sql/sqlite/compare.sql; placeholder names as in v2_view.sql.
-- Settled = 8 or more days back (settle window of 7 days). Settled days must match exactly.
-- Recent days get a loose tolerance: a difference passes if it is within GREATEST(abs, pct * old value).

DECLARE as_of DATE DEFAULT CURRENT_DATE('UTC');
DECLARE settled_until DATE DEFAULT DATE_SUB(as_of, INTERVAL 8 DAY);

-- SECTION A: one row per day x campaign that is not an exact match
WITH o AS (SELECT *, TRUE AS present FROM `your-project.legacy_ads.campaign_daily` WHERE report_date < as_of),
     n AS (SELECT *, TRUE AS present FROM `your-project.ads_v2.campaign_daily`     WHERE report_date < as_of),
     j AS (
       SELECT report_date, campaign_id,
              COALESCE(o.campaign_name, n.campaign_name) AS campaign_name,
              IF(report_date <= settled_until, 'settled', 'recent') AS period,
              o.present IS NOT NULL AS in_old, n.present IS NOT NULL AS in_new,
              o.spend AS old_spend, n.spend AS new_spend,
              o.impressions AS old_impressions, n.impressions AS new_impressions,
              o.clicks AS old_clicks, n.clicks AS new_clicks,
              o.conversions AS old_conversions, n.conversions AS new_conversions
       FROM o FULL OUTER JOIN n USING (report_date, campaign_id)),
     s AS (
       SELECT j.*,
              CASE
                WHEN NOT in_new THEN 'only in old'
                WHEN NOT in_old THEN 'only in new'
                WHEN ABS(new_spend - old_spend) < 0.005 AND new_impressions = old_impressions
                     AND new_clicks = old_clicks AND ABS(new_conversions - old_conversions) < 0.005 THEN 'match'
                WHEN period = 'settled' THEN 'mismatch'
                WHEN ABS(new_spend - old_spend)             <= GREATEST(3,   0.02 * old_spend)
                     AND ABS(new_impressions - old_impressions) <= GREATEST(20,  0.01 * old_impressions)
                     AND ABS(new_clicks - old_clicks)           <= GREATEST(2,   0.02 * old_clicks)
                     AND ABS(new_conversions - old_conversions) <= GREATEST(1,   0.10 * old_conversions)
                  THEN 'within tolerance'
                ELSE 'beyond tolerance'
              END AS status
       FROM j)
SELECT * FROM s WHERE status != 'match'
ORDER BY period DESC, report_date, campaign_id;

-- SECTION B: one line per period, the pass/fail summary
WITH o AS (SELECT report_date, campaign_id, spend, impressions, clicks, conversions, TRUE AS present
           FROM `your-project.legacy_ads.campaign_daily` WHERE report_date < as_of),
     n AS (SELECT report_date, campaign_id, spend, impressions, clicks, conversions, TRUE AS present
           FROM `your-project.ads_v2.campaign_daily` WHERE report_date < as_of),
     d AS (
       SELECT report_date,
              IF(report_date <= settled_until, 'settled', 'recent') AS period,
              LOGICAL_AND(o.present IS NOT NULL AND n.present IS NOT NULL
                          AND ABS(n.spend - o.spend) < 0.005 AND n.impressions = o.impressions
                          AND n.clicks = o.clicks AND ABS(n.conversions - o.conversions) < 0.005) AS day_matches
       FROM o FULL OUTER JOIN n USING (report_date, campaign_id)
       GROUP BY report_date)
SELECT period, COUNT(*) AS days, COUNTIF(day_matches) AS days_matching, COUNTIF(NOT day_matches) AS days_differing,
       IF(period = 'settled', IF(COUNTIF(NOT day_matches) = 0, 'PASS', 'FAIL'), 'info only') AS verdict
FROM d GROUP BY period ORDER BY period DESC;
