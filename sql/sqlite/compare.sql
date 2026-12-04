-- One row per day x campaign present in either feed, with the differences and a status.
-- Parameters (bound by parity_check.py):
--   :settled_until   last day that counts as settled (as_of minus settle_days minus 1)
--   :spend_abs, :spend_pct, :impr_abs, :impr_pct, :clicks_abs, :clicks_pct, :conv_abs, :conv_pct
--                    loose tolerance for recent days: a difference passes if it is within
--                    MAX(abs, pct * old value)
-- Status values:
--   match             every metric equal (spend to the cent)
--   only in old       the new feed has no row for this day and campaign
--   only in new       the old feed has no row for this day and campaign
--   mismatch          settled day and something differs
--   within tolerance  recent day, differs, but inside the loose tolerance
--   beyond tolerance  recent day, differs by more than the loose tolerance (watch it, it may still settle)
WITH o AS (SELECT * FROM old_campaign_daily),
     n AS (SELECT * FROM v2_campaign_daily),
     k AS (SELECT report_date, campaign_id FROM o UNION SELECT report_date, campaign_id FROM n),
     j AS (
       SELECT k.report_date, k.campaign_id,
              COALESCE(o.campaign_name, n.campaign_name)                       AS campaign_name,
              CASE WHEN k.report_date <= :settled_until THEN 'settled' ELSE 'recent' END AS period,
              o.campaign_id IS NOT NULL AS in_old, n.campaign_id IS NOT NULL AS in_new,
              o.spend AS old_spend, n.spend AS new_spend,
              o.impressions AS old_impressions, n.impressions AS new_impressions,
              o.clicks AS old_clicks, n.clicks AS new_clicks,
              o.conversions AS old_conversions, n.conversions AS new_conversions
       FROM k
       LEFT JOIN o ON o.report_date = k.report_date AND o.campaign_id = k.campaign_id
       LEFT JOIN n ON n.report_date = k.report_date AND n.campaign_id = k.campaign_id)
SELECT j.*,
       CASE
         WHEN NOT in_new THEN 'only in old'
         WHEN NOT in_old THEN 'only in new'
         WHEN ABS(new_spend - old_spend) < 0.005
              AND new_impressions = old_impressions
              AND new_clicks = old_clicks
              AND ABS(new_conversions - old_conversions) < 0.005 THEN 'match'
         WHEN period = 'settled' THEN 'mismatch'
         WHEN ABS(new_spend - old_spend)             <= MAX(:spend_abs,  :spend_pct  * old_spend)
              AND ABS(new_impressions - old_impressions) <= MAX(:impr_abs,   :impr_pct   * old_impressions)
              AND ABS(new_clicks - old_clicks)           <= MAX(:clicks_abs, :clicks_pct * old_clicks)
              AND ABS(new_conversions - old_conversions) <= MAX(:conv_abs,   :conv_pct   * old_conversions)
           THEN 'within tolerance'
         ELSE 'beyond tolerance'
       END AS status
FROM j
ORDER BY report_date, campaign_id;
