"""
generate_sample_data.py
-----------------------
Creates about two and a half years of made-up Apple Health data, so the project
runs without an export of your own.

It writes the same raw CSVs the parser does (sleep, activity, vitals and hourly
heart rate), with some days and values missing so the cleaning step has work to
do. It overwrites whatever is in data/raw.

Run:  python generate_sample_data.py
"""

import os

import numpy as np
import pandas as pd

# Reproducible randomness so you get the same data every run
RNG = np.random.default_rng(42)

START = "2023-01-01"
END = "2025-05-31"


def _date_index():
    return pd.date_range(START, END, freq="D")


def _seasonal(dates, amplitude, phase_days=0):
    """A gentle yearly wave (more activity in summer, etc.)."""
    day_of_year = dates.dayofyear.to_numpy()
    return amplitude * np.sin(2 * np.pi * (day_of_year - phase_days) / 365.25)


def make_sleep(dates):
    n = len(dates)
    is_weekend = dates.weekday.to_numpy() >= 5
    base = 7.0 + np.where(is_weekend, 0.6, 0.0)          # sleep in more on weekends
    trend = np.linspace(-0.4, 0.3, n)                    # slowly improving over time
    noise = RNG.normal(0, 0.7, n)
    hours = np.clip(base + trend + noise, 3.5, 11).round(2)

    df = pd.DataFrame({
        "date": dates,
        "sleep_hours": hours,
        "deep_sleep_hours": (hours * RNG.uniform(0.13, 0.22, n)).round(2),
        "rem_sleep_hours": (hours * RNG.uniform(0.18, 0.26, n)).round(2),
    })
    return df


def make_activity(dates):
    n = len(dates)
    is_weekend = dates.weekday.to_numpy() >= 5
    base_steps = 7800 + np.where(is_weekend, 1500, 0)
    season = _seasonal(dates, amplitude=1200, phase_days=80)   # peak ~late spring
    trend = np.linspace(0, 900, n)                             # getting more active
    noise = RNG.normal(0, 1800, n)
    steps = np.clip(base_steps + season + trend + noise, 500, 28000).round().astype(int)

    df = pd.DataFrame({
        "date": dates,
        "steps": steps,
        "active_energy_kcal": (steps * RNG.uniform(0.03, 0.05, n)).round().astype(int),
        "exercise_minutes": np.clip((steps / 220) + RNG.normal(0, 6, n), 0, 180).round().astype(int),
        "distance_km": (steps * RNG.uniform(0.00065, 0.00078, n)).round(2),
    })
    return df


def make_vitals(dates, activity, sleep):
    """Vitals depend partly on recent activity and sleep, so there is a real
    (noisy) relationship for the predictive model to learn:
    more activity and better sleep -> lower resting heart rate, higher HRV."""
    n = len(dates)

    # Trailing 7-day context (standardized), computed on the full series
    steps7 = activity["steps"].rolling(7, min_periods=1).mean()
    steps_z = ((steps7 - steps7.mean()) / steps7.std()).to_numpy()
    sleep7 = sleep["sleep_hours"].rolling(7, min_periods=1).mean()
    sleep_dev = (sleep7 - 7.0).to_numpy()

    base = 62 - _seasonal(dates, 2.5) - np.linspace(0, 4, n)
    rhr = np.clip(base - 1.8 * steps_z - 0.6 * sleep_dev + RNG.normal(0, 2.0, n), 45, 85).round()
    hrv = np.clip(45 + np.linspace(0, 12, n) + 3.0 * steps_z + RNG.normal(0, 6, n), 15, 110).round(1)

    # Watch wear time. Most days the watch is worn ~13-17h; some days it's
    # barely worn (left on the charger / at home). Resting HR and HRV come only
    # from the watch, so on low-wear days they are simply absent (NaN) rather
    # than a real low reading -- the pipeline must not treat them as zeros.
    wear_hours = np.clip(RNG.normal(15, 2.5, n), 0, 24)
    not_worn = RNG.random(n) < 0.06
    wear_hours[not_worn] = RNG.uniform(0, 3.5, int(not_worn.sum()))

    rhr = rhr.astype(float)
    hrv = hrv.astype(float)
    rhr[not_worn] = np.nan
    hrv[not_worn] = np.nan

    df = pd.DataFrame({
        "date": dates,
        "resting_heart_rate": rhr,
        "hrv_ms": hrv,
        "weight_kg": (78 - np.linspace(0, 5, n) + RNG.normal(0, 0.4, n)).round(1),
        "wear_hours": wear_hours.round(1),
    })
    return df


def _add_realistic_gaps(df, drop_fraction=0.04):
    """Apple Health data is never perfectly complete. Drop some rows and
    blank out a few values to give the cleaning step something to fix."""
    keep_mask = RNG.random(len(df)) > drop_fraction
    df = df.loc[keep_mask].copy()

    # Blank out a handful of individual cells (not the date column)
    for col in df.columns:
        if col == "date":
            continue
        blank_mask = RNG.random(len(df)) < 0.01
        df.loc[blank_mask, col] = np.nan
    return df


def make_heart_rate_hours(vitals):
    """Which hours the watch was worn, matching each day's wear_hours.
    Uses its own random generator so the other sample files stay the same."""
    rng = np.random.default_rng(7)
    rows = []
    for date, hours in vitals[["date", "wear_hours"]].dropna().itertuples(index=False):
        n = int(np.floor(hours + 0.5))
        first = int(np.clip(rng.integers(6, 10), 0, 24 - n))
        for h in range(first, first + n):
            rows.append((date.date(), h, 12, round(float(rng.normal(78, 9)), 1)))
    return pd.DataFrame(rows, columns=["date", "hour", "samples", "mean_bpm"])


def main():
    dates = _date_index()

    # Build full (gap-free) series first so vitals can depend on recent
    # activity and sleep, then introduce realistic gaps independently.
    sleep_full = make_sleep(dates)
    activity_full = make_activity(dates)
    vitals_full = make_vitals(dates, activity_full, sleep_full)

    sleep = _add_realistic_gaps(sleep_full)
    activity = _add_realistic_gaps(activity_full)
    vitals = _add_realistic_gaps(vitals_full)

    os.makedirs("data/raw", exist_ok=True)
    sleep.to_csv("data/raw/sleep.csv", index=False)
    activity.to_csv("data/raw/activity.csv", index=False)
    vitals.to_csv("data/raw/vitals.csv", index=False)
    make_heart_rate_hours(vitals).to_csv("data/raw/heart_rate_hourly.csv", index=False)

    print("Sample raw data written to data/raw/")
    print(f"  sleep.csv     {len(sleep):>4} rows")
    print(f"  activity.csv  {len(activity):>4} rows")
    print(f"  vitals.csv    {len(vitals):>4} rows")
    print(f"  date range:   {START} to {END}")


if __name__ == "__main__":
    main()
