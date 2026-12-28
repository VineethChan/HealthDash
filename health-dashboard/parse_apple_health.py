"""
parse_apple_health.py
---------------------
Parses an Apple Health export (export.xml) into the raw CSVs in data/raw:
sleep, activity, vitals and hourly heart rate.

How to get export.xml:
  iPhone -> Health app -> tap your profile picture -> "Export All Health Data"
  -> unzip the archive -> you'll find apple_health_export/export.xml

Run:  python parse_apple_health.py path/to/export.xml

The file is streamed, because exports can be close to a gigabyte.
"""

import os
import sys
from collections import defaultdict
from datetime import datetime, timedelta
import xml.etree.ElementTree as ET

import pandas as pd

from parse_heart_rate_hours import write_hourly

# Apple's internal type strings -> the friendly column names we use
SLEEP_TYPE = "HKCategoryTypeIdentifierSleepAnalysis"

QUANTITY_TYPES = {
    "HKQuantityTypeIdentifierStepCount": "steps",
    "HKQuantityTypeIdentifierActiveEnergyBurned": "active_energy_kcal",
    "HKQuantityTypeIdentifierAppleExerciseTime": "exercise_minutes",
    "HKQuantityTypeIdentifierDistanceWalkingRunning": "distance_km",
    "HKQuantityTypeIdentifierRestingHeartRate": "resting_heart_rate",
    "HKQuantityTypeIdentifierHeartRateVariabilitySDNN": "hrv_ms",
    "HKQuantityTypeIdentifierBodyMass": "weight_kg",
}

# The watch logs heart rate continuously while worn, so the spread of
# heart-rate samples across the hours of a day is a good proxy for wear time.
HEART_RATE_TYPE = "HKQuantityTypeIdentifierHeartRate"

# Which friendly columns belong in which output file
ACTIVITY_COLS = ["steps", "active_energy_kcal", "exercise_minutes", "distance_km"]
VITALS_COLS = ["resting_heart_rate", "hrv_ms", "weight_kg"]
# steps/energy/exercise/distance are summed per day; vitals are averaged per day
SUM_COLS = {"steps", "active_energy_kcal", "exercise_minutes", "distance_km"}

# Values are exported in the units chosen in the Health app; convert to ours.
UNIT_FACTORS = {
    "distance_km": {"km": 1.0, "mi": 1.609344, "m": 0.001},
    "weight_kg": {"kg": 1.0, "lb": 0.45359237, "g": 0.001},
}

# The iPhone and the watch both record the same walk, so adding every record
# counts it twice. Each day is cut into slots this long, and in each slot only
# the device that recorded the most is counted.
SLOT_MINUTES = 15
EPOCH = datetime(2000, 1, 1)


class ActivityTotals:
    """Daily totals of summed metrics, without counting two devices twice."""

    def __init__(self):
        # metric -> slot number -> source name -> amount
        self.slots = defaultdict(lambda: defaultdict(lambda: defaultdict(float)))

    def add(self, metric, source, start, end, value):
        """Spread a record over the slots it covers, in proportion to time."""
        first = (start - EPOCH).total_seconds() / 60 / SLOT_MINUTES
        last = (end - EPOCH).total_seconds() / 60 / SLOT_MINUTES
        slots = self.slots[metric]
        if int(last) <= int(first):     # also covers zero-length records
            slots[int(first)][source] += value
            return
        for slot in range(int(first), int(last) + 1):
            share = (min(last, slot + 1) - max(first, slot)) / (last - first)
            if share > 0:
                slots[slot][source] += value * share

    def daily_rows(self):
        rows = []
        for metric, slots in self.slots.items():
            days, everything = defaultdict(float), 0.0
            for slot, by_source in slots.items():
                day = (EPOCH + timedelta(minutes=slot * SLOT_MINUTES)).date().isoformat()
                days[day] += max(by_source.values())
                everything += sum(by_source.values())
            kept = sum(days.values())
            if everything:
                print(f"  {metric}: {100 * (1 - kept / everything):.1f}% removed as "
                      "duplicates between devices")
            rows += [(day, metric, total) for day, total in days.items()]
        return rows


def parse(export_path):
    quantity_rows = []   # (date, friendly_name, value)
    activity = ActivityTotals()
    sleep_rows = []      # (date, hours_asleep)
    wear_hours_seen = {}  # date -> set of hours (0-23) with a heart-rate sample

    # iterparse streams the file element by element and frees memory as we go
    context = ET.iterparse(export_path, events=("end",))
    for _, elem in context:
        if elem.tag != "Record":
            elem.clear()
            continue

        rtype = elem.get("type")

        if rtype in QUANTITY_TYPES:
            date = elem.get("startDate", "")[:10]
            try:
                value = float(elem.get("value"))
            except (TypeError, ValueError):
                elem.clear()
                continue
            metric = QUANTITY_TYPES[rtype]
            if metric in UNIT_FACTORS:
                unit = elem.get("unit")
                if unit not in UNIT_FACTORS[metric]:
                    raise ValueError(f"Unexpected unit for {metric}: {unit!r}")
                value *= UNIT_FACTORS[metric][unit]
            if metric in SUM_COLS:
                try:
                    start = datetime.fromisoformat(elem.get("startDate", "")[:19])
                    end = datetime.fromisoformat(elem.get("endDate", "")[:19])
                except ValueError:
                    elem.clear()
                    continue
                activity.add(metric, elem.get("sourceName", ""), start, end, value)
            else:
                quantity_rows.append((date, metric, value))

        elif rtype == HEART_RATE_TYPE:
            # Record which hour of which day this sample lands in, to estimate
            # how many hours the watch was worn that day.
            start = elem.get("startDate", "")
            day, hour = start[:10], start[11:13]
            if day and hour.isdigit():
                wear_hours_seen.setdefault(day, set()).add(int(hour))

        elif rtype == SLEEP_TYPE:
            value = (elem.get("value") or "").lower()
            # Count only states that represent actual asleep time
            if "asleep" in value:
                start = pd.to_datetime(elem.get("startDate"), errors="coerce")
                end = pd.to_datetime(elem.get("endDate"), errors="coerce")
                if pd.notna(start) and pd.notna(end):
                    hours = (end - start).total_seconds() / 3600.0
                    sleep_rows.append((start.date().isoformat(), hours))

        elem.clear()

    quantity_rows += activity.daily_rows()

    # Collapse the per-day hour sets into an hour count
    wear_rows = [(day, len(hours)) for day, hours in wear_hours_seen.items()]
    return quantity_rows, sleep_rows, wear_rows


def build_frames(quantity_rows, sleep_rows, wear_rows):
    # --- quantities ---
    q = pd.DataFrame(quantity_rows, columns=["date", "metric", "value"])
    q["date"] = pd.to_datetime(q["date"], errors="coerce")
    q = q.dropna(subset=["date"])

    daily = []
    for metric, group in q.groupby("metric"):
        agg = "sum" if metric in SUM_COLS else "mean"
        s = group.groupby("date")["value"].agg(agg).rename(metric)
        daily.append(s)
    wide = pd.concat(daily, axis=1).reset_index() if daily else pd.DataFrame(columns=["date"])

    # round for tidiness
    for metric in SUM_COLS & set(wide.columns):
        wide[metric] = wide[metric].round(2)

    activity = wide[["date"] + [c for c in ACTIVITY_COLS if c in wide]].copy()
    vitals = wide[["date"] + [c for c in VITALS_COLS if c in wide]].copy()

    # --- wear time (hours with a heart-rate sample) ---
    if wear_rows:
        w = pd.DataFrame(wear_rows, columns=["date", "wear_hours"])
        w["date"] = pd.to_datetime(w["date"], errors="coerce")
        vitals = vitals.merge(w, on="date", how="outer")
        # Days with vitals/metrics but no HR samples at all = watch not worn
        vitals["wear_hours"] = vitals["wear_hours"].fillna(0)

    # --- sleep ---
    if sleep_rows:
        s = pd.DataFrame(sleep_rows, columns=["date", "sleep_hours"])
        s["date"] = pd.to_datetime(s["date"], errors="coerce")
        sleep = s.groupby("date")["sleep_hours"].sum().round(2).reset_index()
    else:
        sleep = pd.DataFrame(columns=["date", "sleep_hours"])

    return sleep, activity, vitals


def main():
    if len(sys.argv) < 2:
        print("Usage: python parse_apple_health.py path/to/export.xml")
        sys.exit(1)

    export_path = sys.argv[1]
    print(f"Parsing {export_path} (this can take a minute for large exports)...")
    quantity_rows, sleep_rows, wear_rows = parse(export_path)
    sleep, activity, vitals = build_frames(quantity_rows, sleep_rows, wear_rows)

    os.makedirs("data/raw", exist_ok=True)
    sleep.to_csv("data/raw/sleep.csv", index=False)
    activity.to_csv("data/raw/activity.csv", index=False)
    vitals.to_csv("data/raw/vitals.csv", index=False)

    print("Raw CSVs written to data/raw/")
    write_hourly(export_path)   # which hours the watch was worn, for estimate_gaps.py
    print(f"  sleep.csv     {len(sleep):>5} days")
    print(f"  activity.csv  {len(activity):>5} days")
    print(f"  vitals.csv    {len(vitals):>5} days")


if __name__ == "__main__":
    main()
