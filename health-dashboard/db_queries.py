"""
db_queries.py
-------------
Each function runs one SQL query against health.duckdb and returns a pandas
DataFrame. The dashboard uses these for goal hit rates and for the weekday and
monthly averages. queries.sql has versions you can run from the DuckDB CLI.
"""

import duckdb
import pandas as pd

DB = "data/processed/health.duckdb"

WEEKDAY_ORDER = ["Monday", "Tuesday", "Wednesday", "Thursday",
                 "Friday", "Saturday", "Sunday"]

# Metrics that also have a <metric>_est column
ESTIMATED = {"steps", "active_energy_kcal", "exercise_minutes",
             "distance_km", "resting_heart_rate"}


def _run(sql, params=None):
    con = duckdb.connect(DB, read_only=True)
    try:
        return con.execute(sql, params or {}).df()
    finally:
        con.close()


def _col(metric, estimated):
    """Column to read: with or without the estimates from estimate_gaps.py."""
    return f"{metric}_est" if estimated and metric in ESTIMATED else metric


def avg_by_weekday(start=None, end=None, estimated=False):
    """Average sleep and steps per weekday, optionally within a date range."""
    sql = f"""
        SELECT d.weekday,
               ROUND(AVG(f.sleep_hours), 2) AS avg_sleep_hours,
               ROUND(AVG(f.{_col("steps", estimated)}), 0)       AS avg_steps
        FROM   fact_daily f
        JOIN   dim_day d ON d.date = f.date
        WHERE  d.valid_day = TRUE
          AND  ($start IS NULL OR f.date >= $start)
          AND  ($end   IS NULL OR f.date <= $end)
        GROUP  BY d.weekday
    """
    df = _run(sql, {"start": start, "end": end})
    df["weekday"] = pd.Categorical(df["weekday"], WEEKDAY_ORDER, ordered=True)
    return df.sort_values("weekday").reset_index(drop=True)


def monthly_trend(start=None, end=None, estimated=False):
    """Monthly averages of key metrics for the longitudinal view."""
    sql = f"""
        SELECT d.month,
               ROUND(AVG(f.sleep_hours), 2)        AS avg_sleep_hours,
               ROUND(AVG(f.{_col("steps", estimated)}), 0)              AS avg_steps,
               ROUND(AVG(f.{_col("resting_heart_rate", estimated)}), 1) AS avg_resting_hr
        FROM   fact_daily f
        JOIN   dim_day d ON d.date = f.date
        WHERE  d.valid_day = TRUE
          AND  ($start IS NULL OR f.date >= $start)
          AND  ($end   IS NULL OR f.date <= $end)
        GROUP  BY d.month
        ORDER  BY d.month
    """
    return _run(sql, {"start": start, "end": end})


def goal_hit_rate(metric, goal, above=True, start=None, end=None,
                  estimated=False):
    """% of days meeting a goal for a metric, or None if no day has data.

    `metric` is validated against a whitelist so it can be interpolated as a
    column name safely (identifiers can't be passed as bound parameters).
    """
    allowed = {"sleep_hours", "steps", "exercise_minutes",
               "resting_heart_rate", "hrv_ms", "weight_kg"}
    if metric not in allowed:
        raise ValueError(f"Unknown metric: {metric}")

    col = _col(metric, estimated)
    op = ">=" if above else "<="
    sql = f"""
        SELECT ROUND(
                 100.0 * AVG(CASE WHEN f.{col} {op} $goal THEN 1 ELSE 0 END),
                 1) AS pct
        FROM   fact_daily f
        JOIN   dim_day d ON d.date = f.date
        WHERE  f.{col} IS NOT NULL
          AND  d.valid_day = TRUE
          AND  ($start IS NULL OR f.date >= $start)
          AND  ($end   IS NULL OR f.date <= $end)
    """
    result = _run(sql, {"goal": goal, "start": start, "end": end})
    value = result["pct"].iloc[0]
    return float(value) if pd.notna(value) else None


if __name__ == "__main__":
    print("Average by weekday:")
    print(avg_by_weekday().to_string(index=False))
    print("\nFirst 3 months of the monthly trend:")
    print(monthly_trend().head(3).to_string(index=False))
    print()
    for label, metric, goal in [("8h sleep", "sleep_hours", 8.0), ("10k step", "steps", 10000)]:
        rate = goal_hit_rate(metric, goal)
        print(f"% days meeting {label} goal: " + ("no data" if rate is None else f"{rate:.1f}%"))
