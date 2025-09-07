
-- 1 STATISTIC: aggregation by users
WITH pushes AS (
    SELECT
        e.application_id,
        d.gadid,
        d.tag,
        d.country_name,
        e.created_at
    FROM event AS e
    INNER JOIN device AS d ON e.device_id = d.id
    WHERE e.type = 1                 -- Android
      AND e.event_type = 7           -- SendPush
      AND e.created_at >= toDateTime('2025-05-22 00:00:00')
      AND e.created_at <  toDateTime('2025-05-30 00:00:00')
      AND d.gadid IS NOT NULL
)
SELECT
    application_id,
    gadid,
    tag,
    anyLast(country_name)       AS country_name,
    count()                     AS pushes_total,
    min(created_at)             AS first_push_ts
FROM pushes
GROUP BY application_id, gadid, tag
ORDER BY pushes_total DESC
LIMIT 1000000;

-- 2 Keitaro: aggregation by users with keitaro data

SELECT
    sub_id_14                        AS gadid,
    any(country)                     AS country,
    max(is_reg)                      AS was_reg,
    max(is_lead)                     AS was_lead,
    max(is_sale)                     AS was_deposit,
    minIf(datetime, is_reg  = 1)     AS first_reg_ts,
    minIf(datetime, is_lead = 1)     AS first_lead_ts,
    minIf(datetime, is_sale = 1)     AS first_deposit_ts,
    any(parent_campaign_id)          AS parent_campaign_id,
    any(campaign_id)                 AS campaign_id
FROM keitaro_clicks
WHERE datetime >= toDateTime('2025-05-22 00:00:00')
  AND datetime <  toDateTime('2025-05-30 00:00:00')
  AND sub_id_14 IS NOT NULL
  AND sub_id_14 != ''
GROUP BY sub_id_14
ORDER BY was_deposit DESC, first_deposit_ts ASC
LIMIT 1000000;


-- 3 STATISTIC: aggregation by country
SELECT
    country_name,
    countDistinct(gadid) AS users
FROM default.device
WHERE type = 1 AND gadid IS NOT NULL
GROUP BY country_name
ORDER BY users DESC
LIMIT 50;

-- 4 STATISTIC: aggregation by tags
WITH pushes AS (
    SELECT d.gadid, d.tag
    FROM event e
    JOIN device d ON e.device_id = d.id
    WHERE e.type = 1 AND e.event_type = 7
      AND e.created_at >= toDateTime('2025-05-22 00:00:00')
      AND e.created_at <  toDateTime('2025-05-30 00:00:00')
      AND d.gadid IS NOT NULL
)
SELECT tag, count() AS pushes, countDistinct(gadid) AS users
FROM pushes
GROUP BY tag
ORDER BY users DESC;


-- 5 STATISTIC: daily aggregation
SELECT
  e.application_id,
  d.gadid,
  d.tag,
  toDate(e.created_at) AS dt,
  count()              AS pushes_day
FROM event e
JOIN device d ON e.device_id = d.id
WHERE e.type = 1
  AND e.event_type = 7
  AND e.created_at >= toDateTime('2025-05-22 00:00:00')
  AND e.created_at <  toDateTime('2025-05-30 00:00:00')
  AND d.gadid IS NOT NULL
GROUP BY e.application_id, d.gadid, d.tag, dt
ORDER BY dt
LIMIT 1000000;

-- 6 Keitaro: list of campaigns with group names
SELECT
    c.id        AS campaign_id,
    c.name      AS campaign_name,
    c.group_id  AS group_id,
    g.name      AS group_name
FROM keitaro_campaigns c
LEFT JOIN keitaro_groups g ON c.group_id = g.id
ORDER BY group_name, campaign_name;

-- 7 STATISTIC: count of empty gaid
SELECT
  sum(d.gadid IS NULL OR d.gadid = '00000000-0000-0000-0000-000000000000') AS empty_gaid,
  count() AS total_rows
FROM event e
JOIN device d ON e.device_id = d.id
WHERE e.type=1 AND e.event_type=7
  AND e.created_at >= toDateTime('2025-05-22 00:00:00')
  AND e.created_at <  toDateTime('2025-05-30 00:00:00');