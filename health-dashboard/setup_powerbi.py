"""
setup_powerbi.py
----------------
Points the Power BI project at this copy of the data.

Power BI needs the full path of the folder it reads, and that path is different
on every computer. This script writes the location of data/processed into the
project's DataFolder parameter.

Run:  python setup_powerbi.py          then open powerbi/HealthDashboard.pbip
      python setup_powerbi.py --reset  puts the placeholder back before a commit

Close Power BI Desktop first, or it will overwrite the change when it saves.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EXPRESSIONS = ROOT / "powerbi/HealthDashboard.SemanticModel/definition/expressions.tmdl"
PLACEHOLDER = "C:\\path\\to\\health-dashboard\\data\\processed\\"


def main(reset=False):
    data = ROOT / "data" / "processed"
    if not reset and not (data / "health_daily.csv").exists():
        print("No processed data yet. Run this first:  python run_pipeline.py --sample")
        sys.exit(1)

    folder = PLACEHOLDER if reset else str(data) + "\\"
    text = EXPRESSIONS.read_bytes().decode("utf-8")
    new, found = re.subn(r'(expression DataFolder =\s*")[^"]*(")',
                         lambda m: m[1] + folder + m[2], text)
    if found != 1:
        print(f"Could not find the DataFolder parameter in {EXPRESSIONS}")
        sys.exit(1)
    EXPRESSIONS.write_bytes(new.encode("utf-8"))   # keeps line endings as they are

    print(f"DataFolder set to {folder}")
    if not reset:
        print("Open powerbi/HealthDashboard.pbip in Power BI Desktop and click Refresh.")


if __name__ == "__main__":
    main(reset="--reset" in sys.argv)
