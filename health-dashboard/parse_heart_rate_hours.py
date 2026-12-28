"""
parse_heart_rate_hours.py
-------------------------
Works out WHICH hours of each day the watch was worn (vitals.csv only says how
many), by summarising heart-rate samples per hour. estimate_gaps.py needs this
to know which hours are missing.

Accepts either file from the Apple Health export:
  export.xml       (parse_apple_health.py runs this step for you)
  export_cda.xml   (heart rate is included there too)

Run:  python parse_heart_rate_hours.py path/to/export_cda.xml
Output: data/raw/heart_rate_hourly.csv  (date, hour, samples, mean_bpm)
"""

import os
import sys
import xml.etree.ElementTree as ET

import pandas as pd

OUT = "data/raw/heart_rate_hourly.csv"
HEART_RATE_TYPE = "HKQuantityTypeIdentifierHeartRate"
CDA = "{urn:hl7-org:v3}"


def _samples(path):
    """Yield (date 'YYYY-MM-DD', hour, bpm) for each heart-rate sample."""
    for _, elem in ET.iterparse(path, events=("end",)):
        if elem.tag == "Record":                      # export.xml
            if elem.get("type") == HEART_RATE_TYPE:
                ts = elem.get("startDate", "")        # 2024-03-15 08:30:00 -0500
                yield ts[:10], ts[11:13], elem.get("value")
            elem.clear()
        elif elem.tag == f"{CDA}component":           # export_cda.xml
            if elem.findtext(f".//{CDA}type") == HEART_RATE_TYPE:
                low = elem.find(f".//{CDA}low")
                ts = low.get("value", "") if low is not None else ""  # 20240315083000-0500
                yield (f"{ts[:4]}-{ts[4:6]}-{ts[6:8]}", ts[8:10],
                       elem.findtext(f".//{CDA}text/{CDA}value"))
            elem.clear()


def write_hourly(path, out=OUT):
    totals = {}  # (date, hour) -> [samples, sum of bpm]
    for day, hour, value in _samples(path):
        try:
            key, bpm = (day, int(hour)), float(value)
        except (TypeError, ValueError):
            continue
        t = totals.setdefault(key, [0, 0.0])
        t[0] += 1
        t[1] += bpm
    rows = [(d, h, n, round(s / n, 1)) for (d, h), (n, s) in sorted(totals.items())]
    df = pd.DataFrame(rows, columns=["date", "hour", "samples", "mean_bpm"])
    os.makedirs(os.path.dirname(out), exist_ok=True)
    df.to_csv(out, index=False)
    print(f"  {out}: {len(df)} worn hours across {df['date'].nunique()} days")
    return df


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python parse_heart_rate_hours.py path/to/export_cda.xml")
        sys.exit(1)
    write_hourly(sys.argv[1])
