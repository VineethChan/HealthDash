"""
estimate_gaps.py
----------------
Fills in the hours the watch was off, using the hours it was on.

Recorded columns are never changed. For each metric below this adds:
  <metric>_est            recorded value plus the estimate for unworn hours
                          (identical to the recorded value if nothing was added)
  <metric>_is_estimated   True where the two differ
  <metric>_est_30d        30-day rolling average of <metric>_est

Activity totals (steps, active energy, exercise, distance)
  1. Learn what each hour of the day typically adds to the daily total, by
     comparing days when the watch was on in that hour with days it was off.
     For steps and distance the baseline is what the phone counts by itself, so
     steps the phone already recorded are not added twice.
  2. For the waking hours the watch was off, add those typical amounts, scaled
     up or down by how active the worn part of that same day was.

Resting heart rate
  Estimated from the heart rate seen in the worn hours plus the average of
  nearby days.

Deliberately not estimated:
  - sleep and weight: worn hours say nothing about them
  - HRV: tested, and barely better than guessing the average
  - days with under MIN_WEAR_HOURS of wear: too little of the day to go on

Run:  python estimate_gaps.py      (after clean_transform.py)
Also writes data/processed/gap_estimate_metrics.json (accuracy test).
"""

import json
import os

import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression
from sklearn.model_selection import KFold, cross_val_predict

CSV = "data/processed/health_daily.csv"
HOURLY = "data/raw/heart_rate_hourly.csv"
METRICS_OUT = "data/processed/gap_estimate_metrics.json"

MIN_WEAR_HOURS = 4
# Only these hours are filled in (7:00 to midnight). Night hours are left alone:
# wearing the watch at 2am usually means being up late, so it isn't "typical".
WAKING = np.arange(24) >= 7
# How strongly to pull a day towards "typical", as a share of a typical day.
# Stops one busy or quiet worn hour from being blown up into a whole day.
SHRINK = 0.5
# Never assume the unworn hours were more than this many times a typical day.
MAX_PACE = 1.5

# metric -> does the phone also record it while the watch is off?
ACTIVITY = {"steps": True, "distance_km": True,
            "active_energy_kcal": False, "exercise_minutes": False}
RHR = "resting_heart_rate"
ESTIMATED_METRICS = [*ACTIVITY, RHR]
DECIMALS = {"distance_km": 2}


# ----------------------------------------------------------------------
# Activity totals
# ----------------------------------------------------------------------
def fit_profile(worn, totals, phone):
    """Return (baseline, per-hour amounts the watch typically adds)."""
    model = LinearRegression(positive=True, fit_intercept=phone).fit(worn, totals)
    return float(model.intercept_), model.coef_


def add_missing(recorded, worn, missing, baseline, profile):
    """Recorded total plus an estimate for the `missing` hours."""
    pull = SHRINK * (baseline + profile.sum())
    pace = (recorded + pull) / (baseline + worn @ profile + pull)  # 1.0 = typical day
    return recorded + (missing @ profile) * np.minimum(pace, MAX_PACE)


def test_activity(worn, totals, phone, hourly_bpm, seed=0):
    """Hide hours from nearly complete days and see how well they're recovered.

    Only daily totals are kept by the parser, so each test day's total is spread
    over its hours in proportion to how far heart rate was above that day's
    low. Hours are hidden using the wear pattern of a real partial day.
    """
    rng = np.random.default_rng(seed)
    hours = worn.sum(axis=1)
    partial = np.flatnonzero((hours >= MIN_WEAR_HOURS) & (hours < 14))
    truth, none, est = [], [], []
    for train, test in KFold(5).split(worn):
        full = test[(hours[test] >= 14) & (totals[test] > 0)]
        if not len(full) or not len(partial):
            continue
        baseline, profile = fit_profile(worn[train], totals[train], phone)
        for i in full:
            effort = np.nan_to_num(hourly_bpm[i] - np.nanmin(hourly_bpm[i]))
            if effort.sum() == 0:
                continue
            by_hour = totals[i] * effort / effort.sum()
            shown = worn[i] * worn[rng.choice(partial)]
            hidden = worn[i] * (1 - shown) * WAKING
            if shown.sum() < MIN_WEAR_HOURS or hidden.sum() == 0:
                continue
            # Night hours and hours the watch really was off stay out of the test
            keep = shown + worn[i] * (1 - shown) * ~WAKING
            recorded = by_hour @ keep + baseline * hidden.sum() / 24
            truth.append(totals[i])
            none.append(recorded)
            est.append(add_missing(recorded, keep, hidden, baseline, profile))
    if len(truth) < 30:
        return None
    truth, none, est = map(np.array, (truth, none, est))
    return {"test_days": len(truth),
            "error_pct": round(100 * np.abs(est - truth).mean() / truth.mean(), 1),
            "error_pct_unfilled": round(100 * np.abs(none - truth).mean() / truth.mean(), 1),
            "bias_pct": round(100 * (est - truth).mean() / truth.mean(), 1)}


# ----------------------------------------------------------------------
# Resting heart rate
# ----------------------------------------------------------------------
def _nearby_mean(dates, values, days):
    """Mean of readings within `days` either side, leaving out the day itself."""
    s = pd.Series(values.to_numpy(), index=dates)
    roll = s.rolling(2 * days + 1, center=True, min_periods=1)
    total, n = roll.sum(), roll.count()
    own = s.notna().astype(int)
    n_other = n - own
    return ((total - s.fillna(0)) / n_other.where(n_other >= 3)).to_numpy()


def rhr_features(df, bpm):
    worn_bpm = pd.DataFrame(bpm)
    return pd.DataFrame({
        "low": worn_bpm.min(axis=1),
        "q25": worn_bpm.quantile(0.25, axis=1),
        "median": worn_bpm.median(axis=1),
        "nearby": _nearby_mean(df["date"], df[RHR], 30),
    })


# ----------------------------------------------------------------------
def _hour_grid(df):
    """(days x 24) mean heart rate per hour; NaN where the watch was off."""
    if not os.path.exists(HOURLY):
        return None
    h = pd.read_csv(HOURLY, parse_dates=["date"])
    return (h.pivot(index="date", columns="hour", values="mean_bpm")
             .reindex(index=df["date"], columns=range(24)).to_numpy(dtype=float))


def estimate(df):
    """Add estimate columns to the cleaned daily data. Returns (df, metrics)."""
    df = df.drop(columns=[c for c in df.columns if "_est" in c
                          or c.endswith("_is_estimated")]).copy()
    present = [m for m in ESTIMATED_METRICS if m in df.columns]
    for m in present:
        df[f"{m}_est"] = df[m].astype(float)
    metrics = {}

    bpm = _hour_grid(df)
    if bpm is None:
        print(f"  {HOURLY} not found, so nothing was estimated. "
              "Run parse_heart_rate_hours.py on your export first.")
    else:
        worn = (~np.isnan(bpm)).astype(float)
        hours = worn.sum(axis=1)
        # Ignore days where the hourly file disagrees with the recorded wear
        # time (e.g. it came from a different export).
        usable = (np.abs(hours - df["wear_hours"].fillna(-99)) <= 0.5).to_numpy()
        ok = usable & ~df["excluded"].to_numpy() & ~df["corrected"].to_numpy()
        enough = ok & (hours >= MIN_WEAR_HOURS)
        watch_era = np.arange(len(df)) >= (np.argmax(hours > 0) if hours.any() else len(df))

        for m, phone in ACTIVITY.items():
            if m not in present:
                continue
            total = df[m].astype(float)
            if m == "exercise_minutes":
                total = total.fillna(0)   # Apple writes nothing on a 0-minute day
            total = total.to_numpy()
            has = ~np.isnan(total)
            # Unworn days show what the phone records by itself
            train = has & ((ok & watch_era) if phone else enough)
            if (has & enough).sum() < 60:
                continue
            baseline, profile = fit_profile(worn[train], total[train], phone)
            fill = has & enough
            df.loc[fill, f"{m}_est"] = add_missing(
                total[fill], worn[fill], (1 - worn[fill]) * WAKING, baseline, profile)
            result = test_activity(worn[train], total[train], phone, bpm[train])
            if result:
                metrics[m] = result

        if RHR in present:
            X = rhr_features(df, bpm)
            ready = enough & X.notna().all(axis=1).to_numpy()
            train = ready & df[RHR].notna().to_numpy()
            fill = ready & df[RHR].isna().to_numpy()
            if train.sum() >= 60:
                y = df.loc[train, RHR]
                cv = cross_val_predict(LinearRegression(), X[train], y, cv=KFold(5))
                if fill.any():
                    guess = LinearRegression().fit(X[train], y).predict(X[fill])
                    # A short, active wear period can look like a very high resting
                    # HR, so stay within the range usually recorded.
                    df.loc[fill, f"{RHR}_est"] = np.clip(guess, *y.quantile([0.02, 0.98]))
                metrics[RHR] = {"test_days": int(train.sum()),
                                "error_bpm": round(float(np.abs(cv - y).mean()), 1),
                                "error_bpm_average_only":
                                    round(float(np.abs(y - y.mean()).mean()), 1)}

    for m in present:
        df[f"{m}_est"] = df[f"{m}_est"].round(DECIMALS.get(m, 0))
        changed = df[f"{m}_est"].notna() & (df[f"{m}_est"] != df[m])
        df[f"{m}_is_estimated"] = changed
        df[f"{m}_est_30d"] = df[f"{m}_est"].rolling(30, min_periods=10).mean().round(2)
        if m in metrics:
            metrics[m]["days_estimated"] = int(changed.sum())
    return df, metrics


def main():
    df = pd.read_csv(CSV, parse_dates=["date"])
    df, metrics = estimate(df)
    df.to_csv(CSV, index=False)
    with open(METRICS_OUT, "w") as f:
        json.dump(metrics, f, indent=2)

    print(f"Gap estimates added to {CSV} (recorded values unchanged)")
    for m, r in metrics.items():
        if m == RHR:
            detail = (f"typical error {r['error_bpm']} bpm "
                      f"(guessing the average: {r['error_bpm_average_only']})")
        else:
            detail = (f"typical error {r['error_pct']}% of the daily total "
                      f"(left unfilled: {r['error_pct_unfilled']}%), bias {r['bias_pct']:+}%")
        print(f"  {m:<20} {r['days_estimated']:>5} days estimated; {detail}")


if __name__ == "__main__":
    main()
