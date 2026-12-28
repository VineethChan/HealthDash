"""
insights.py
-----------
Writes a few plain sentences about the data: recent averages against the
previous period, how often goals were met, the resting heart rate trend and
weekday against weekend activity.

The sentences are templates filled with computed numbers, so the same data
always gives the same text.

Run:  python insights.py
Output: data/processed/insights.md (also printed)
"""

import pandas as pd

CSV = "data/processed/health_daily.csv"
OUT = "data/processed/insights.md"

DEFAULT_GOALS = {"sleep_hours": 8.0, "steps": 10000, "exercise_minutes": 30}


def _pct_change(recent, prior):
    if prior in (0, None) or pd.isna(prior) or pd.isna(recent):
        return None
    return 100 * (recent - prior) / prior


def _direction(delta, up="up", down="down", flat="about the same"):
    if delta is None:
        return flat
    if abs(delta) < 2:
        return flat
    return up if delta > 0 else down


def generate_insights(df, goals=None, window=30):
    goals = goals or DEFAULT_GOALS
    df = df.sort_values("date").reset_index(drop=True)
    if "valid_day" in df.columns:
        valid = df[df["valid_day"]]
    elif "is_gap" in df.columns:
        valid = df[~df["is_gap"]]
    else:
        valid = df

    recent = valid.tail(window)
    prior = valid.iloc[-2 * window:-window] if len(valid) >= 2 * window else valid.head(0)
    lines = []

    # 1. Sleep: recent average vs. the previous window (skip if no recent data)
    if "sleep_hours" in valid.columns and recent["sleep_hours"].notna().any():
        r = recent["sleep_hours"].mean()
        p = prior["sleep_hours"].mean() if len(prior) else None
        change = _pct_change(r, p)
        if change is None:
            lines.append(f"You averaged **{r:.1f} hours** of sleep over the last {window} days.")
        else:
            d = _direction(change)
            lines.append(
                f"You averaged **{r:.1f} hours** of sleep over the last {window} days, "
                f"{d}" + (f" ({change:+.0f}%) from the previous {window}." if d != "about the same"
                         else f" as the previous {window} days.")
            )

    # 2. Steps: goal hit-rate
    if "steps" in valid.columns and recent["steps"].notna().any():
        goal = goals.get("steps", 10000)
        days = recent["steps"].dropna()
        hit = 100 * (days >= goal).mean()
        avg = days.mean()
        lines.append(
            f"You hit your {goal:,}-step goal on **{hit:.0f}% of days** recently, "
            f"averaging {avg:,.0f} steps a day."
        )

    # 3. Resting heart rate: trend over the whole period (needs enough readings)
    rhr_series = valid["resting_heart_rate"].dropna() if "resting_heart_rate" in valid.columns else pd.Series(dtype=float)
    if len(rhr_series) >= 2 * window:
        first = rhr_series.head(window).mean()
        last = rhr_series.tail(window).mean()
        delta = last - first
        if abs(delta) < 1:
            lines.append(f"Your resting heart rate has held steady around **{last:.0f} bpm**.")
        else:
            trend = "down" if delta < 0 else "up"
            note = "a positive sign" if delta < 0 else "worth keeping an eye on"
            lines.append(
                f"Your resting heart rate is trending **{trend}** "
                f"({delta:+.0f} bpm over the period, now ~{last:.0f} bpm), {note}."
            )

    # 4. Weekday vs. weekend activity pattern
    if {"steps", "is_weekend"}.issubset(valid.columns):
        wk = valid.loc[~valid["is_weekend"], "steps"].mean()
        we = valid.loc[valid["is_weekend"], "steps"].mean()
        if pd.notna(wk) and pd.notna(we):
            more = "weekends" if we > wk else "weekdays"
            hi, lo = (we, wk) if we > wk else (wk, we)
            lines.append(
                f"You're most active on **{more}**, averaging {hi:,.0f} steps "
                f"vs. {lo:,.0f} on {'weekdays' if more == 'weekends' else 'weekends'}."
            )

    return lines


def main():
    df = pd.read_csv(CSV, parse_dates=["date"])
    lines = generate_insights(df)

    md = "# Your health insights\n\n" + "\n".join(f"- {ln}" for ln in lines) + "\n"
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(md)

    print(f"Generated {len(lines)} insights -> {OUT}\n")
    for ln in lines:
        print("  - " + ln.replace("**", ""))


if __name__ == "__main__":
    main()
