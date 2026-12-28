# Health dashboard

This project turns an Apple Health export into a dashboard of sleep, activity and vitals. You can open it in the browser with Streamlit or in Power BI Desktop, and both read the same processed files. It runs on your own computer, with no account or cloud service, and comes with a sample data generator so you can try it without an export.

![Streamlit dashboard showing sample data](docs/streamlit-dashboard.png)

*The screenshot shows generated sample data.*

## Quick start

You need Python 3.9 or newer. If you downloaded the project from GitHub as a ZIP, unzip it first. Then, in the unzipped project folder, run:

```bash
pip install -r requirements.txt
python run_pipeline.py --sample
```

The second command creates the sample data, cleans and checks it, loads it into DuckDB, trains the model and writes the insights. Then open either dashboard. `--sample` overwrites anything in `data/raw`, so leave it off once you've loaded your own export.

### Streamlit

```bash
streamlit run dashboard.py
```

Open the address it prints, usually http://localhost:8501.

### Power BI

You need a current version of Power BI Desktop, which is free and Windows only.

```bash
python setup_powerbi.py
```

This tells the Power BI project where your data folder is. Open `powerbi/HealthDashboard.pbip` and click **Refresh**. If Power BI asks about privacy levels for the folder, choose Private or Organizational.

To set the folder by hand, go to **Transform data > Edit parameters** and enter the full path of `data\processed\`, including the last backslash.

The report is one scrolling page laid out like the Streamlit dashboard, with the same filters, numbers and charts. The filters sit at the top left and scroll with the page, and goals are dropdowns instead of sliders. The accuracy details for the estimates are only in Streamlit.

Before you commit changes to the report, run `python setup_powerbi.py --reset` to take your folder path back out.

## Using your own Apple Health data

1. On your iPhone, open the Health app, tap your profile picture and choose **Export All Health Data**.
2. Send the exported ZIP to your computer and unzip it. The parser can't read it while it's zipped. The file you need is `apple_health_export/export.xml`.
3. Parse it and run the pipeline without `--sample`:

```bash
python parse_apple_health.py path/to/export.xml
python run_pipeline.py
```

Then refresh Power BI or reload the Streamlit page.

### Keep your data out of git

`.gitignore` covers the export, workout routes, everything generated in `data/`, `.pbix` files and the `.pbi` folder where Power BI caches loaded data. It only works when you add files with git or GitHub Desktop. Dragging the folder onto the GitHub website ignores it and uploads everything. `corrections.csv` is tracked, so check it before committing if you've added your own dates.

## How it works

| File | What it does |
|------|--------------|
| `run_pipeline.py` | Runs the steps below in order |
| `generate_sample_data.py` | Creates about 2.5 years of sample data |
| `parse_apple_health.py` | Reads `export.xml` into CSVs in `data/raw` |
| `parse_heart_rate_hours.py` | Works out which hours the watch was worn, from `export.xml` or `export_cda.xml` |
| `clean_transform.py` | Merges the CSVs, applies corrections, adds 7-day and 30-day averages |
| `corrections.csv` | Manual fixes: exclude a day or replace a value |
| `estimate_gaps.py` | Estimates activity and resting heart rate for hours the watch was off |
| `checks.py` | Stops the pipeline if dates or values look wrong |
| `build_database.py` | Loads the cleaned data into `data/processed/health.duckdb` |
| `db_queries.py`, `queries.sql` | SQL used by the Streamlit dashboard, and versions to run by hand |
| `predict.py` | Predicts resting heart rate from earlier sleep and steps |
| `insights.py` | Writes short sentences about recent changes |
| `dashboard.py` | Streamlit dashboard |
| `powerbi/`, `setup_powerbi.py` | Power BI report, and the script that points it at your data |
| `storage.py` | Read and write helpers for S3 and Azure Blob |

The database has two tables: `dim_day`, with one row per calendar day and its flags, and `fact_daily`, with that day's values. To look at it directly, run `python db_queries.py`, or `duckdb data/processed/health.duckdb < queries.sql` if you have the DuckDB command line tool.

### Missing and duplicate data

When the selected dates have no data for a stat, both dashboards say so and move that stat to the end of its section. In Power BI the empty chart keeps its space, with the message in its title.

Resting heart rate and HRV come only from the watch. A day counts as worn when at least 8 different hours have heart rate samples, and on other days those two metrics are left blank. Steps and sleep are kept, since the phone can record them too.

Missing days stay missing and are flagged. Rolling averages skip them. To fill gaps of up to two days by interpolation, set `FILL_SHORT_GAPS = True` in `clean_transform.py`; filled rows are marked `imputed`.

The iPhone and the watch both record the same walk. The parser cuts each day into 15-minute slots and counts only the device that recorded the most in each one, so totals can differ slightly from the Health app.

Distance and weight are converted to km and kg from the units in the export. Both dashboards show weight in pounds.

To fix a value you know is wrong, add a line to `corrections.csv` and run the pipeline again:

```csv
date,metric,action,value
2024-03-15,,exclude,
2024-04-01,steps,set,8000
```

The first line drops a whole day. The second replaces that day's step count. The averages, SQL queries, model and insights all leave out excluded days and days with no data.

### Estimates for hours the watch was off

`estimate_gaps.py` learns what each hour of the day usually adds, then fills the waking hours (7:00 to midnight) when the watch was off, scaled by how active the rest of that day was. Resting heart rate is estimated from the hours the watch was worn and from nearby days. The results go in separate `_est` columns, and the recorded values never change.

Only days with at least 4 hours of wear are filled. Sleep, weight and HRV are never estimated. The method assumes you were about as active with the watch off as you usually are with it on, so if you take it off to rest, the estimates will be too high.

You can turn the estimates off in both dashboards. The insights and the model use recorded values only. An accuracy test is saved to `data/processed/gap_estimate_metrics.json`.

### The model

`predict.py` trains a scikit-learn random forest on the previous day's sleep and steps, their 7-day averages, the weekday and the time of year. It is tested with `TimeSeriesSplit`, which always trains on earlier days and tests on later ones, and compared with always guessing the average.

On the sample data its average error is 2.75 bpm, against 3.35 for the baseline (18% lower). The sample data has a link between activity, sleep and heart rate built in, so expect less from real data. On a real export with sleep missing on most days, the model did worse than the baseline.

The predicted line in both dashboards comes from a final model trained on every day, so it fits the data more closely than those errors suggest.

## Cloud storage

`storage.py` can save and load files on AWS S3 or Azure Blob Storage, but the pipeline doesn't call it yet. To use it in your own code, install the SDK and set these variables:

```bash
# AWS S3
pip install boto3
export HEALTH_STORAGE_BACKEND=s3
export HEALTH_S3_BUCKET=your-bucket-name

# Azure Blob
pip install azure-storage-blob
export HEALTH_STORAGE_BACKEND=azure
export AZURE_STORAGE_CONNECTION_STRING="your connection string"
export HEALTH_AZURE_CONTAINER=health-dashboard
```

## Troubleshooting

| Problem | Fix |
|---------|-----|
| `streamlit` is not recognized | Run `python -m streamlit run dashboard.py` |
| `health_daily.csv` or `health.duckdb` not found | Run `python run_pipeline.py`, with `--sample` if you have no export |
| `ModuleNotFoundError` | Run `python -m pip install -r requirements.txt` |
| Power BI can't find a file | Close Power BI, run `python setup_powerbi.py`, open the project again and refresh |
| `python` is not recognized | Try `python3` and `pip3` |
