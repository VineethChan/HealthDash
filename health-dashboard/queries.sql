-- queries.sql
-- Queries against health.duckdb (dim_day + fact_daily) to run in the DuckDB CLI:
--   duckdb data/processed/health.duckdb < queries.sql
-- 1 to 3 match what the dashboard runs with recorded values (db_queries.py).

-- 1. Average sleep and steps by weekday.
SELECT d.weekday,
       ROUND(AVG(f.sleep_hours), 2) AS avg_sleep_hours,
       ROUND(AVG(f.steps), 0)       AS avg_steps
FROM   fact_daily f
JOIN   dim_day d ON d.date = f.date
WHERE  d.valid_day = TRUE
GROUP  BY d.weekday;

-- 2. Monthly trend of key metrics.
SELECT d.month,
       ROUND(AVG(f.sleep_hours), 2)        AS avg_sleep_hours,
       ROUND(AVG(f.steps), 0)              AS avg_steps,
       ROUND(AVG(f.resting_heart_rate), 1) AS avg_resting_hr
FROM   fact_daily f
JOIN   dim_day d ON d.date = f.date
WHERE  d.valid_day = TRUE
GROUP  BY d.month
ORDER  BY d.month;

-- 3. Percentage of days meeting an 8-hour sleep goal.
--    (db_queries.py parameterizes the goal; here it is inlined for the CLI.)
SELECT ROUND(100.0 * AVG(CASE WHEN sleep_hours >= 8.0 THEN 1 ELSE 0 END), 1)
         AS pct_days_meeting_sleep_goal
FROM   fact_daily f
JOIN   dim_day d ON d.date = f.date
WHERE  f.sleep_hours IS NOT NULL
  AND  d.valid_day = TRUE;

-- 4. 7-day and 30-day rolling averages computed in SQL with window functions.
SELECT date,
       steps,
       ROUND(AVG(steps) OVER (ORDER BY date
             ROWS BETWEEN 6 PRECEDING AND CURRENT ROW), 0)  AS steps_7d,
       ROUND(AVG(steps) OVER (ORDER BY date
             ROWS BETWEEN 29 PRECEDING AND CURRENT ROW), 0) AS steps_30d
FROM   fact_daily
ORDER  BY date;
