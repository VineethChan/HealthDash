"""
run_pipeline.py
---------------
Runs the whole pipeline in order:

  1. (optional) generate sample data        generate_sample_data.py
  2. clean & transform                        clean_transform.py
  3. estimate hours the watch was off         estimate_gaps.py
  4. data-quality checks (gate)               checks.py
  5. load into DuckDB                          build_database.py
  6. train/evaluate predictive model          predict.py
  7. generate natural-language insights        insights.py

If the quality checks fail, the pipeline stops before loading the database,
so the database keeps the last good version.

Usage:
  python run_pipeline.py --sample   # generate sample data first (overwrites data/raw)
  python run_pipeline.py            # use whatever is already in data/raw
"""

import sys

import build_database
import checks
import clean_transform
import estimate_gaps
import insights
import predict


def main(use_sample=False):
    if use_sample:
        import generate_sample_data
        print("== 1. Generating sample data ==")
        generate_sample_data.main()
        print()

    print("== 2. Cleaning & transforming ==")
    clean_transform.main()
    print()

    print("== 3. Estimating hours the watch was off ==")
    estimate_gaps.main()
    print()

    print("== 4. Data-quality checks ==")
    if not checks.run_checks():
        print("\nPipeline stopped: data-quality checks failed.")
        sys.exit(1)
    print()

    print("== 5. Loading into DuckDB ==")
    build_database.build()
    print()

    print("== 6. Predictive model ==")
    predict.main()
    print()

    print("== 7. Natural-language insights ==")
    insights.main()
    print()

    print("Pipeline complete.")
    print("  Streamlit:  streamlit run dashboard.py")
    print("  Power BI:   python setup_powerbi.py")


if __name__ == "__main__":
    main(use_sample="--sample" in sys.argv)
