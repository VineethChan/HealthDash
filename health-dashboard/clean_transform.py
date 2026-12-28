"""
clean_transform.py
------------------
Turns the raw CSVs in data/raw/ into one tidy daily file in data/processed/.

Real Apple Health data has holes: the watch isn't always worn, days are missed
and some values are wrong. This step avoids inventing data to cover them.

  1. Loads sleep, activity and vitals (vitals includes watch wear hours).
  2. Sorts, removes duplicate dates and fills out the calendar, so a missing
     day shows up as an empty row.
  3. Marks a day as "watch worn" only if wear_hours meets a threshold. Resting
     HR and HRV come only from the watch, so they are blanked on other days.
  4. Leaves missing values missing. Set FILL_SHORT_GAPS=True to fill gaps of up
     to 2 days by linear interpolation; those rows are marked as imputed.
  5. Applies corrections.csv if present (exclude a day or override a value).
  6. Adds 7-day and 30-day rolling averages that skip missing days.
  7. Adds calendar columns and the valid_day flag used by the later steps.

Run:  python clean_transform.py
"""

import os

import numpy as np
import pandas as pd

RAW = "data/raw"
OUT = "data/processed/health_daily.csv"
CORRECTIONS = "corrections.csv"

# A day counts as "watch worn" if the watch logged at least this many hours.
WEAR_THRESHOLD_HOURS = 8.0
# Metrics only the watch can measure, so not usable on low-wear days.
WATCH_ONLY_METRICS = ["resting_heart_rate", "hrv_ms"]
# If True, gaps of up to 2 days are linearly interpolated and flagged `imputed`.
FILL_SHORT_GAPS = False

ROLLING_METRICS = [
    "sleep_hours", "steps", "active_energy_kcal", "exercise_minutes",
    "distance_km", "resting_heart_rate", "hrv_ms", "weight_kg",
]


def _load(name):
    df = pd.read_csv(f"{RAW}/{name}.csv")
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.dropna(subset=["date"]).sort_values("date")
    # collapse any accidental duplicate dates by averaging
    df = df.groupby("date", as_index=False).mean(numeric_only=True)
    return df


def _apply_corrections(df):
    """Apply manual corrections from corrections.csv, if it exists.

    Format (lines starting with # are ignored):
        date,metric,action,value
        2024-03-15,,exclude,          # drop a whole day
        2024-04-01,steps,set,8000     # override one value
    """
    df["excluded"] = False
    df["corrected"] = False
    if not os.path.exists(CORRECTIONS):
        return df, 0

    try:
        corr = pd.read_csv(CORRECTIONS, comment="#")
    except pd.errors.EmptyDataError:
        return df, 0
    if corr.empty:
        return df, 0

    applied = 0
    for _, row in corr.iterrows():
        date = pd.to_datetime(row.get("date"), errors="coerce")
        if pd.isna(date):
            continue
        mask = df["date"] == date
        if not mask.any():
            print(f"  correction skipped (date not in range): {row.get('date')}")
            continue
        action = str(row.get("action", "")).strip().lower()

        if action == "exclude":
            df.loc[mask, "excluded"] = True
            applied += 1
        elif action == "set":
            metric = str(row.get("metric", "")).strip()
            if metric not in df.columns:
                print(f"  correction skipped (unknown metric '{metric}')")
                continue
            try:
                df.loc[mask, metric] = float(row.get("value"))
            except (TypeError, ValueError):
                print(f"  correction skipped (bad value for {metric}): {row.get('value')}")
                continue
            df.loc[mask, "corrected"] = True
            applied += 1
    return df, applied


def clean():
    sleep = _load("sleep")
    activity = _load("activity")
    vitals = _load("vitals")

    df = sleep.merge(activity, on="date", how="outer").merge(vitals, on="date", how="outer")
    df = df.sort_values("date").reset_index(drop=True)

    # Complete daily calendar so missing days are visible, not hidden
    full_range = pd.date_range(df["date"].min(), df["date"].max(), freq="D")
    df = df.set_index("date").reindex(full_range).rename_axis("date").reset_index()

    metric_cols = [c for c in ROLLING_METRICS if c in df.columns]

    # Days with no health data at all (before any filling)
    df["is_gap"] = df[metric_cols].isna().all(axis=1)

    # --- wear-time awareness ---
    if "wear_hours" not in df.columns:
        df["wear_hours"] = np.nan
    df["watch_worn"] = df["wear_hours"].fillna(0) >= WEAR_THRESHOLD_HOURS
    # Watch-only metrics are not trustworthy on low-wear days -> blank them
    for col in WATCH_ONLY_METRICS:
        if col in df.columns:
            df.loc[~df["watch_worn"], col] = np.nan

    # --- manual corrections ---
    df, n_corrections = _apply_corrections(df)

    # --- optional, off by default: fill only very short gaps ---
    df["imputed"] = False
    if FILL_SHORT_GAPS:
        before = df[metric_cols].isna()
        df[metric_cols] = df[metric_cols].interpolate(method="linear", limit=2,
                                                      limit_area="inside")
        filled = before & df[metric_cols].notna()
        df["imputed"] = filled.any(axis=1)

    # Round to sensible precision (leaves NaN as NaN)
    for col in ["steps", "active_energy_kcal", "exercise_minutes", "resting_heart_rate"]:
        if col in df.columns:
            df[col] = df[col].round()
    for col in ["sleep_hours", "distance_km", "hrv_ms", "weight_kg", "wear_hours"]:
        if col in df.columns:
            df[col] = df[col].round(2)

    # Rolling averages (missing days are skipped; min_periods sets how many are needed)
    for col in metric_cols:
        df[f"{col}_7d"] = df[col].rolling(7, min_periods=3).mean().round(2)
        df[f"{col}_30d"] = df[col].rolling(30, min_periods=10).mean().round(2)

    # Calendar helpers
    df["weekday"] = df["date"].dt.day_name()
    df["month"] = df["date"].dt.to_period("M").astype(str)
    df["year"] = df["date"].dt.year
    df["is_weekend"] = df["date"].dt.weekday >= 5

    # The flag downstream code filters on: real data, not manually excluded.
    df["valid_day"] = (~df["is_gap"]) & (~df["excluded"])

    return df, n_corrections


def main():
    df, n_corrections = clean()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    df.to_csv(OUT, index=False)

    total = len(df)
    gaps = int(df["is_gap"].sum())
    non_wear = int((~df["watch_worn"]).sum())
    excluded = int(df["excluded"].sum())
    print(f"Cleaned data written to {OUT}")
    print(f"  {total} daily rows  ({df['date'].min().date()} to {df['date'].max().date()})")
    print(f"  {gaps} day(s) with no data at all")
    print(f"  {non_wear} day(s) with watch under {WEAR_THRESHOLD_HOURS:.0f}h wear "
          f"(resting HR / HRV left blank)")
    print(f"  {excluded} day(s) excluded via corrections.csv, {n_corrections} correction(s) applied")
    print(f"  gap-filling: {'on (short gaps imputed)' if FILL_SHORT_GAPS else 'off (gaps kept as-is)'}")


if __name__ == "__main__":
    main()
