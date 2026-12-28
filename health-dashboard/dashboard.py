"""
dashboard.py
------------
Streamlit dashboard for sleep, activity and vitals. You set personal goals in
the sidebar and it shows how your recent averages compare with them.

The daily charts read the cleaned CSV. Goal hit rates and the weekday and
monthly averages come from SQL queries against health.duckdb (db_queries.py).

Run:  streamlit run dashboard.py
Then open the URL it prints (usually http://localhost:8501).
"""

import json
import os

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import db_queries as dbq

DATA = "data/processed/health_daily.csv"
PREDICTIONS = "data/processed/predictions.csv"
METRICS = "data/processed/model_metrics.json"
INSIGHTS = "data/processed/insights.md"
GAP_METRICS = "data/processed/gap_estimate_metrics.json"

st.set_page_config(page_title="Health Management Dashboard", layout="wide")


@st.cache_data
def load_data():
    df = pd.read_csv(DATA, parse_dates=["date"])
    # Stored in kg, shown in pounds
    for c in ("weight_kg", "weight_kg_30d"):
        if c in df.columns:
            df[c.replace("_kg", "_lb")] = (df[c] / 0.45359237).round(1)
    return df


def metric_card(col, label, value, unit, goal=None):
    """Show a KPI; if a goal is set, show the gap to that goal."""
    if pd.isna(value):
        col.metric(label, "No data")
        return
    display = f"{value:,.0f} {unit}" if value >= 100 else f"{value:,.1f} {unit}"
    delta = None
    if goal:
        gap = value - goal
        delta = f"{gap:+,.0f} vs goal" if goal >= 1000 else f"{gap:+,.1f} vs goal"
    col.metric(label, display, delta)


def days(n, kind=""):
    return f"{n:,} {kind}day{'' if n == 1 else 's'}"


def data_first(items, has_data):
    """Same order, but with the items that have no data moved to the end."""
    return sorted(items, key=lambda item: not has_data(item))


def show_charts(charts):
    """Lay charts out two per row, given (name, has data, function that draws it).

    Charts with no data go last, as a short message in place of the chart.
    """
    for i, (name, has_data, draw) in enumerate(data_first(charts, lambda c: c[1])):
        if i % 2 == 0:
            row = st.columns(2)
        if has_data:
            row[i % 2].plotly_chart(draw())
        else:
            row[i % 2].info(f"**{name}:** no data in this date range")


def trend_chart(df, metric, title, color, estimated=False):
    """Daily points plus a smooth 30-day rolling average.

    With `estimated`, days completed by estimate_gaps.py are drawn as hollow
    markers and the average includes them.
    """
    fig = go.Figure()
    all_days = df
    roll = f"{metric}_30d"
    avg_name = "30-day avg"
    if estimated and f"{metric}_est" in df.columns:
        est = df[df[f"{metric}_is_estimated"]]
        df = df[~df[f"{metric}_is_estimated"]]
        fig.add_trace(go.Scatter(
            x=est["date"], y=est[f"{metric}_est"], mode="markers",
            marker=dict(size=5, color=color, opacity=0.45, symbol="circle-open"),
            name="includes estimate", customdata=est[[metric, "wear_hours"]],
            hovertemplate="%{x|%b %d, %Y}<br>%{y:,.0f} with estimate"
                          "<br>%{customdata[0]:,.0f} recorded"
                          "<br>%{customdata[1]:.0f}h worn<extra></extra>",
        ))
        roll, avg_name = f"{metric}_est_30d", "30-day avg with estimates"
    fig.add_trace(go.Scatter(
        x=df["date"], y=df[metric], mode="markers",
        marker=dict(size=3, color=color, opacity=0.25), name="recorded",
    ))
    if roll in all_days.columns:
        fig.add_trace(go.Scatter(
            x=all_days["date"], y=all_days[roll], mode="lines",
            line=dict(color=color, width=3), name=avg_name,
        ))
    fig.update_layout(
        title=title, height=340, margin=dict(l=10, r=10, t=40, b=10),
        legend=dict(orientation="h", yanchor="top", y=-0.12, x=0),
    )
    return fig


# ----------------------------------------------------------------------
# Load
# ----------------------------------------------------------------------
df = load_data()

st.title("Health Management Dashboard")
st.caption("Sleep, activity and vitals from Apple Health.")

# Auto-generated natural-language insights (from insights.py)
if os.path.exists(INSIGHTS):
    with open(INSIGHTS, encoding="utf-8") as f:
        insight_md = f.read()
    with st.expander("At a glance", expanded=True):
        # Drop the leading markdown title; show just the bullets
        body = "\n".join(l for l in insight_md.splitlines() if not l.startswith("# "))
        st.markdown(body)
        st.caption("Based on recorded values only, without estimates for watch gaps.")

# ----------------------------------------------------------------------
# Sidebar: date filter + personal goals
# ----------------------------------------------------------------------
st.sidebar.header("Filters")
min_d, max_d = df["date"].min().date(), df["date"].max().date()
date_range = st.sidebar.date_input(
    "Date range", value=(min_d, max_d), min_value=min_d, max_value=max_d,
)
if isinstance(date_range, tuple) and len(date_range) == 2:
    start, end = date_range
    mask = (df["date"].dt.date >= start) & (df["date"].dt.date <= end)
    view = df.loc[mask].copy()
else:
    view = df.copy()

has_estimates = "steps_est" in df.columns
show_est = False
if has_estimates:
    st.sidebar.header("Watch gaps")
    show_est = st.sidebar.toggle(
        "Estimate hours the watch was off", value=True,
        help="Fills in steps, exercise and resting heart rate on days with at least "
             "4 hours of wear. Sleep and weight are never estimated.",
    )


def col(metric):
    """The column to show for a metric, given the estimate switch."""
    return f"{metric}_est" if show_est and f"{metric}_est" in df.columns else metric


st.sidebar.header("Personal goals")
goal_sleep = st.sidebar.slider("Sleep goal (hours/night)", 5.0, 10.0, 8.0, 0.25)
goal_steps = st.sidebar.slider("Steps goal (per day)", 4000, 15000, 10000, 500)
goal_exercise = st.sidebar.slider("Exercise goal (min/day)", 0, 90, 30, 5)

# ----------------------------------------------------------------------
# KPI row: recent 30-day averages vs goals
# ----------------------------------------------------------------------
st.subheader("Recent averages (last 30 days in range) vs your goals")
recent = (view[view["valid_day"]] if "valid_day" in view.columns else view).tail(30)
kpis = [
    ("Avg sleep", recent["sleep_hours"].mean(), "h", goal_sleep),
    ("Avg steps", recent[col("steps")].mean(), "", goal_steps),
    ("Avg exercise", recent[col("exercise_minutes")].mean(), "min", goal_exercise),
    ("Avg resting HR", recent[col("resting_heart_rate")].mean(), "bpm", None),
]
for column, kpi in zip(st.columns(4), data_first(kpis, lambda k: pd.notna(k[1]))):
    metric_card(column, *kpi)

# Say which stats are empty, since they have been moved to the end
stats = {"sleep": "sleep_hours", "steps": col("steps"), "exercise": col("exercise_minutes"),
         "resting heart rate": col("resting_heart_rate"), "weight": "weight_lb"}
in_kpis = ["sleep", "steps", "exercise", "resting heart rate"]
empty = [name for name, c in stats.items() if view[c].isna().all()]
not_recent = [name for name in in_kpis if name not in empty and recent[stats[name]].isna().all()]
messages = []
if empty:
    messages.append(f"No data in this date range: {', '.join(empty)}.")
if not_recent:
    messages.append(f"No data in the last 30 days of this range: {', '.join(not_recent)}.")
if messages:
    st.warning(" ".join(messages) + " Anything without data is shown last.")

# Date bounds of the current view, passed to the SQL queries below
start_iso = view["date"].min().strftime("%Y-%m-%d")
end_iso = view["date"].max().strftime("%Y-%m-%d")

# ----------------------------------------------------------------------
# Gap analysis: % of days that met each goal (computed in SQL)
# ----------------------------------------------------------------------
st.subheader("How often you hit your goals")
rates = [
    ("Days meeting sleep goal",
     dbq.goal_hit_rate("sleep_hours", goal_sleep, start=start_iso, end=end_iso)),
    ("Days meeting steps goal",
     dbq.goal_hit_rate("steps", goal_steps, start=start_iso, end=end_iso, estimated=show_est)),
    ("Days meeting exercise goal",
     dbq.goal_hit_rate("exercise_minutes", goal_exercise, start=start_iso, end=end_iso,
                       estimated=show_est)),
]
for column, (label, rate) in zip(st.columns(3), data_first(rates, lambda r: r[1] is not None)):
    column.metric(label, "No data" if rate is None else f"{rate:.0f}%")

# Say what's missing or excluded in this range
gap_days = int(view["is_gap"].sum()) if "is_gap" in view.columns else 0
non_wear = int((~view["watch_worn"]).sum()) if "watch_worn" in view.columns else 0
excluded = int(view["excluded"].sum()) if "excluded" in view.columns else 0
notes = []
if gap_days:
    notes.append(f"{days(gap_days)} with no data")
if non_wear:
    notes.append(f"{days(non_wear, 'low-wear ')} (resting HR and HRV left out)")
if excluded:
    notes.append(f"{days(excluded)} excluded by hand")
if notes:
    st.info("This range has " + ", ".join(notes) +
            ". Wrong values? Edit **corrections.csv** and run the pipeline again.")

if show_est:
    n_est = int(view["steps_is_estimated"].sum())
    recent_est = int(recent["steps_is_estimated"].sum())
    too_little = int((view["wear_hours"].fillna(0) < 4).sum())
    st.info(f"Step totals on {days(n_est)} in this range include an estimate for hours the "
            f"watch was off ({recent_est} of the {len(recent)} days in the averages above). "
            f"{days(too_little)} with under 4 hours of wear {'is' if too_little == 1 else 'are'} "
            "left as recorded, so the totals may still be low. The estimate assumes you were about as active with the "
            "watch off as you usually are with it on.")
    if os.path.exists(GAP_METRICS):
        with open(GAP_METRICS) as f:
            gap_metrics = json.load(f)
        with st.expander("How accurate are the estimates?"):
            st.caption("Tested by hiding hours from days when the watch was worn almost all day, "
                       "then comparing the estimate with the real total. Activity in each hidden "
                       "hour is approximated from heart rate.")
            names = {"steps": "Steps", "exercise_minutes": "Exercise",
                     "active_energy_kcal": "Active energy", "distance_km": "Distance"}
            for m, label in names.items():
                if m in gap_metrics and "error_pct" in gap_metrics[m]:
                    g = gap_metrics[m]
                    st.markdown(f"- **{label}:** off by {g['error_pct']:.0f}% on average, "
                                f"against {g['error_pct_unfilled']:.0f}% with the gaps left in")
            if "error_bpm" in gap_metrics.get("resting_heart_rate", {}):
                g = gap_metrics["resting_heart_rate"]
                st.markdown(f"- **Resting heart rate:** off by {g['error_bpm']} bpm on average, "
                            f"against {g['error_bpm_average_only']} bpm for guessing your average")

# ----------------------------------------------------------------------
# Trend charts
# ----------------------------------------------------------------------
st.subheader("Trends")
trends = [("sleep_hours", "Sleep (hours)", "#6366f1", False),
          ("steps", "Steps", "#10b981", show_est),
          ("resting_heart_rate", "Resting heart rate (bpm)", "#ef4444", show_est),
          ("weight_lb", "Weight (lb)", "#f59e0b", False)]
show_charts([
    (title, view[col(metric)].notna().any(),
     lambda metric=metric, title=title, color=color, est=est:
         trend_chart(view, metric, title, color, est))
    for metric, title, color, est in trends
])

# ----------------------------------------------------------------------
# Monthly trend (SQL GROUP BY month)
# ----------------------------------------------------------------------
st.subheader("Monthly averages")
monthly = dbq.monthly_trend(start=start_iso, end=end_iso, estimated=show_est)
show_charts([
    (title, monthly[y].notna().any(),
     lambda y=y, title=title, color=color:
         px.line(monthly, x="month", y=y, title=title, markers=True,
                 color_discrete_sequence=[color])
           .update_layout(height=300, xaxis_title=None, yaxis_title=None))
    for y, title, color in [("avg_sleep_hours", "Avg sleep by month (hours)", "#6366f1"),
                            ("avg_steps", "Avg steps by month", "#10b981")]
])

# ----------------------------------------------------------------------
# Weekday breakdown (SQL GROUP BY weekday)
# ----------------------------------------------------------------------
st.subheader("Averages by weekday")
by_day = dbq.avg_by_weekday(start=start_iso, end=end_iso, estimated=show_est)
show_charts([
    (title, by_day[y].notna().any(),
     lambda y=y, title=title, color=color:
         px.bar(by_day, x="weekday", y=y, title=title, color_discrete_sequence=[color])
           .update_layout(height=300, xaxis_title=None, yaxis_title=None))
    for y, title, color in [("avg_sleep_hours", "Avg sleep by weekday (hours)", "#6366f1"),
                            ("avg_steps", "Avg steps by weekday", "#10b981")]
])

# ----------------------------------------------------------------------
# Predictive model: resting heart rate estimated from recent behavior
# ----------------------------------------------------------------------
if os.path.exists(PREDICTIONS):
    st.subheader("Predicting resting heart rate from recent behavior")

    if os.path.exists(METRICS):
        with open(METRICS) as f:
            m = json.load(f)
        k1, k2, k3 = st.columns(3)
        k1.metric("Model MAE", f"{m['model_mae']} bpm")
        k2.metric("Baseline MAE", f"{m['base_mae']} bpm")
        k3.metric("MAE improvement", f"{m['mae_improvement_pct']:.0f}%")
        st.caption("RandomForest compared with always guessing the average, using TimeSeriesSplit "
                   "cross-validation. A negative improvement means the guess was closer. The "
                   "line below comes from a final model trained on every day, so it follows the "
                   "data more closely than these errors suggest.")

    preds = pd.read_csv(PREDICTIONS, parse_dates=["date"])
    pmask = (preds["date"].dt.date >= view["date"].min().date()) & \
            (preds["date"].dt.date <= view["date"].max().date())
    pv = preds.loc[pmask]
    if pv.empty:
        st.info("**Resting heart rate model:** no data in this date range")
    else:
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=pv["date"], y=pv["actual"], mode="markers",
                                 marker=dict(size=3, color="#ef4444", opacity=0.3), name="actual"))
        fig.add_trace(go.Scatter(x=pv["date"], y=pv["predicted"], mode="lines",
                                 line=dict(color="#111827", width=2), name="predicted"))
        fig.update_layout(title="Resting heart rate: actual vs. model estimate", height=320,
                          margin=dict(l=10, r=10, t=40, b=10),
                          legend=dict(orientation="h", yanchor="top", y=-0.12, x=0))
        st.plotly_chart(fig)

st.caption("Daily charts read the cleaned CSV. Goal rates, monthly and weekday averages are SQL "
           "queries against DuckDB.")
