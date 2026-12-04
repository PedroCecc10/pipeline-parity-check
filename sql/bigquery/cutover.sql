-- BigQuery reference: the cutover and its rollback. Run by hand, once the parity check has passed
-- for long enough (in practice: several weeks of daily PASS, so every settled day has been seen at least once).
-- Placeholder names as in v2_view.sql.

-- 1. Keep a frozen copy of the old table, for comparison and rollback.
CREATE TABLE `your-project.legacy_ads.campaign_daily_frozen`
COPY `your-project.legacy_ads.campaign_daily`;

-- 2. Stop the old connector in its own UI, so it cannot write the table back.

-- 3. Replace the old table with a view of the same name. Dashboards keep the name they already read,
--    and now get the new pipeline's numbers.
DROP TABLE `your-project.legacy_ads.campaign_daily`;
CREATE VIEW `your-project.legacy_ads.campaign_daily` AS
SELECT * FROM `your-project.ads_v2.campaign_daily`;

-- 4. Open each dashboard once and compare a settled week with the frozen copy.

-- ROLLBACK (if something is wrong): put the frozen table back and restart the old connector.
-- DROP VIEW `your-project.legacy_ads.campaign_daily`;
-- CREATE TABLE `your-project.legacy_ads.campaign_daily`
-- COPY `your-project.legacy_ads.campaign_daily_frozen`;
