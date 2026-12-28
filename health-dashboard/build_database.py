"""
build_database.py
-----------------
Loads the cleaned daily dataset (data/processed/health_daily.csv) into a DuckDB
database with two tables:

  dim_day     one row per calendar day (date, weekday, month, year, flags)
  fact_daily  one row per day of metric values (sleep, activity, vitals)

DuckDB needs no server and keeps everything in a single file. It is columnar,
which suits the GROUP BY and window queries this dashboard runs.

Run:  python build_database.py
Output: data/processed/health.duckdb
"""

import duckdb
import pandas as pd

CSV = "data/processed/health_daily.csv"
DB = "data/processed/health.duckdb"

FACT_COLS = [
    "sleep_hours", "deep_sleep_hours", "rem_sleep_hours",
    "steps", "active_energy_kcal", "exercise_minutes", "distance_km",
    "resting_heart_rate", "hrv_ms", "weight_kg", "wear_hours",
    # recorded + estimated for hours the watch was off (estimate_gaps.py)
    "steps_est", "active_energy_kcal_est", "exercise_minutes_est",
    "distance_km_est", "resting_heart_rate_est",
]

SCHEMA = """
DROP TABLE IF EXISTS fact_daily;
DROP TABLE IF EXISTS dim_day;

CREATE TABLE dim_day (
    date        DATE PRIMARY KEY,
    weekday     VARCHAR NOT NULL,
    month       VARCHAR NOT NULL,      -- YYYY-MM
    year        INTEGER NOT NULL,
    is_weekend  BOOLEAN NOT NULL,
    is_gap      BOOLEAN NOT NULL,       -- day had no recorded data
    watch_worn  BOOLEAN NOT NULL,       -- watch worn enough to trust vitals
    valid_day   BOOLEAN NOT NULL        -- real data, not manually excluded
);

CREATE TABLE fact_daily (
    date                DATE PRIMARY KEY REFERENCES dim_day(date),
    sleep_hours         DOUBLE,
    deep_sleep_hours    DOUBLE,
    rem_sleep_hours     DOUBLE,
    steps               DOUBLE,
    active_energy_kcal  DOUBLE,
    exercise_minutes    DOUBLE,
    distance_km         DOUBLE,
    resting_heart_rate  DOUBLE,
    hrv_ms              DOUBLE,
    weight_kg           DOUBLE,
    wear_hours          DOUBLE,
    steps_est               DOUBLE,
    active_energy_kcal_est  DOUBLE,
    exercise_minutes_est    DOUBLE,
    distance_km_est         DOUBLE,
    resting_heart_rate_est  DOUBLE
);
"""


def build():
    df = pd.read_csv(CSV, parse_dates=["date"])

    dim = df[["date", "weekday", "month", "year", "is_weekend",
              "is_gap", "watch_worn", "valid_day"]].copy()
    for c in ["is_weekend", "is_gap", "watch_worn", "valid_day"]:
        dim[c] = dim[c].astype(bool)

    fact = df[["date"] + [c for c in FACT_COLS if c in df.columns]].copy()

    con = duckdb.connect(DB)
    try:
        con.execute(SCHEMA)
        # Register the DataFrames and load them with INSERT ... SELECT
        con.register("dim_df", dim)
        con.register("fact_df", fact)
        con.execute("INSERT INTO dim_day SELECT * FROM dim_df")
        con.execute(f"INSERT INTO fact_daily BY NAME SELECT * FROM fact_df")

        day_count = con.execute("SELECT COUNT(*) FROM dim_day").fetchone()[0]
        fact_count = con.execute("SELECT COUNT(*) FROM fact_daily").fetchone()[0]
    finally:
        con.close()

    print(f"Database written to {DB}")
    print(f"  dim_day     {day_count:>4} rows")
    print(f"  fact_daily  {fact_count:>4} rows")


if __name__ == "__main__":
    build()
