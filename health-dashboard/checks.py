"""
checks.py
---------
Data-quality checks on the cleaned dataset, run before it is loaded into the
database.

There are two severities:
  critical  stops the pipeline: empty data, unsorted or duplicate dates,
            missing calendar days, values out of range
  warning   worth knowing but normal in real data, such as a metric that is
            rarely logged

run_checks() prints a report and returns False only if a critical check fails.

Run:  python checks.py
"""

import pandas as pd

CSV = "data/processed/health_daily.csv"

# Plausible physical ranges; values outside these indicate a data problem
# (corruption, or a units mismatch such as pounds vs kg / miles vs km).
RANGES = {
    "sleep_hours": (0, 24),
    "steps": (0, 100000),
    "resting_heart_rate": (25, 220),
    "hrv_ms": (0, 300),
    "weight_kg": (20, 400),
    # recorded + estimated for unworn hours (estimate_gaps.py)
    "steps_est": (0, 100000),
    "active_energy_kcal_est": (0, 10000),
    "exercise_minutes_est": (0, 1440),
    "resting_heart_rate_est": (25, 220),
}

# Too many blanks is a warning only, because real exports are incomplete.
MAX_NULL_FRACTION = 0.30


def run_checks(csv=CSV):
    df = pd.read_csv(csv, parse_dates=["date"])
    results = []  # (name, ok, detail, critical)

    def add(name, ok, detail="", critical=True):
        results.append((name, bool(ok), detail, critical))

    # --- critical: structural integrity ---
    add("non-empty dataset", len(df) > 0, f"{len(df)} rows")

    monotonic = df["date"].is_monotonic_increasing and df["date"].is_unique
    add("dates sorted & unique", monotonic)

    full = pd.date_range(df["date"].min(), df["date"].max(), freq="D")
    missing = len(full) - df["date"].nunique()
    add("no missing calendar days", missing == 0, f"{missing} missing")

    # --- critical: values within plausible ranges (catches unit mismatches) ---
    for col, (lo, hi) in RANGES.items():
        if col not in df.columns:
            continue
        s = df[col].dropna()
        bad = int(((s < lo) | (s > hi)).sum())
        add(f"{col} in [{lo}, {hi}]", bad == 0, f"{bad} out-of-range")

    # --- warning: null fraction (expected with incomplete data) ---
    watch_only = {"resting_heart_rate", "hrv_ms"}
    worn = df[df["watch_worn"]] if "watch_worn" in df.columns else df
    for col in RANGES:
        if col.endswith("_est"):
            continue
        if col not in df.columns:
            continue
        scope = worn if col in watch_only else df
        frac = scope[col].isna().mean() if len(scope) else 0.0
        label = f"{col} nulls under {MAX_NULL_FRACTION:.0%}"
        if col in watch_only:
            label += " (worn days)"
        add(label, frac <= MAX_NULL_FRACTION, f"{frac:.0%} null", critical=False)

    # Pipeline only stops for critical failures
    passed = all(ok for _, ok, _, crit in results if crit)

    print("Data-quality checks:")
    for name, ok, detail, critical in results:
        mark = "PASS" if ok else ("FAIL" if critical else "WARN")
        tail = f"  ({detail})" if detail else ""
        print(f"  [{mark}] {name}{tail}")
    if "watch_worn" in df.columns:
        nw = int((~df["watch_worn"]).sum())
        exc = int(df["excluded"].sum()) if "excluded" in df.columns else 0
        print(f"  info: {nw} low-wear day(s); {exc} excluded day(s)")

    warns = sum(1 for _, ok, _, crit in results if not ok and not crit)
    if passed:
        extra = f" ({warns} warning(s), not blocking)" if warns else ""
        print(f"  => all critical checks passed{extra}")
    else:
        print("  => CRITICAL CHECKS FAILED")
    return passed


if __name__ == "__main__":
    import sys
    sys.exit(0 if run_checks() else 1)
