# HealthDash

HealthDash turns the data from your iPhone and Apple Watch into charts of your sleep, activity, heart rate and weight. It runs on your own Mac or Windows computer, and your health data stays there.

You don't need to know how to code. You'll copy a few commands into a terminal, which is a window where you type instructions for your computer. Sample data is included, so you can try it before using your own.

![HealthDash showing sample data](health-dashboard/docs/streamlit-dashboard.png)

*The screenshot shows made-up sample data.*

## What you can see

- Your average sleep, steps, exercise and resting heart rate over the last 30 days
- How often you meet goals that you set
- Trends over months and years, and how weekdays compare
- Estimated activity for hours when your watch was off, which you can turn on or off

HealthDash is for personal interest and isn't medical advice.

## Set it up

You only need to do this once. You'll need an internet connection.

### 1. Install Python

Python is the free program that runs HealthDash. Go to [python.org/downloads](https://www.python.org/downloads/), click the download button, open the downloaded file and follow the instructions.

### 2. Download and unzip HealthDash

At the top of this GitHub page, click the green **Code** button, then **Download ZIP**. The download is a ZIP file, and you need to unzip it before HealthDash will work.

- **Mac:** double-click the ZIP in your Downloads folder.
- **Windows:** right-click the ZIP and choose **Extract All**. Double-clicking only shows you what's inside without unzipping it.

Open the unzipped folder until you see a folder called `health-dashboard`, and open that too. It has a file called `requirements.txt` in it. The rest of this guide uses this `health-dashboard` folder. You can ignore `health-dashboard-github.zip`, which is another copy of the same project. If you downloaded only that file, unzip it the same way.

### 3. Open a terminal in that folder

- **Mac:** press Command+Space, type `Terminal` and press Return. Type `cd` and a space, drag the `health-dashboard` folder into the Terminal window, then press Return.
- **Windows:** in File Explorer, click the address bar at the top of the `health-dashboard` folder, type `powershell` and press Enter.

### 4. Install the parts HealthDash needs

Copy these commands one at a time. Paste each into the terminal, press Return or Enter, and wait for it to finish. The second can take a few minutes.

**Mac**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

**Windows**

```powershell
py -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

## Try it with sample data

The first command prepares the sample data. The second opens the dashboard. When the first one finishes, it suggests a shorter command, but use the one shown here.

**Mac**

```bash
.venv/bin/python run_pipeline.py --sample
.venv/bin/python -m streamlit run dashboard.py
```

**Windows**

```powershell
.venv\Scripts\python run_pipeline.py --sample
.venv\Scripts\python -m streamlit run dashboard.py
```

If the terminal asks for your email address, leave it blank and press Return or Enter. The dashboard should open in your browser. If it doesn't, go to http://localhost:8501.

Keep the terminal open while you use the dashboard. To stop it, click in the terminal and press Control+C.

To open it again later, repeat step 3 and run only the second command.

## Use your own Apple Health data

1. On your iPhone, open the Health app and tap your profile picture. Choose **Export All Health Data**. This can take a few minutes.
2. Send the exported file to your computer, for example with AirDrop or a cloud drive. It's a ZIP file too, usually called `export.zip`.
3. Unzip it the same way you unzipped HealthDash. HealthDash can't read the export while it's still zipped.
4. Find the unzipped folder called `apple_health_export` and move it into your `health-dashboard` folder.
5. Open a terminal in the `health-dashboard` folder, as in step 3 above, and run these commands. Large exports can take several minutes.

**Mac**

```bash
.venv/bin/python parse_apple_health.py apple_health_export/export.xml
.venv/bin/python run_pipeline.py
.venv/bin/python -m streamlit run dashboard.py
```

**Windows**

```powershell
.venv\Scripts\python parse_apple_health.py apple_health_export\export.xml
.venv\Scripts\python run_pipeline.py
.venv\Scripts\python -m streamlit run dashboard.py
```

Your data replaces the sample data. To update it later, export from your iPhone again and repeat these steps. Running the command with `--sample` switches back to the sample data.

## Use Power BI (optional, Windows only)

There's also a report for Power BI Desktop, Microsoft's free app for charts. Prepare the sample data or your own data first, then run:

```powershell
.venv\Scripts\python setup_powerbi.py
```

Open `HealthDashboard.pbip` in the `powerbi` folder inside `health-dashboard` and click **Refresh**. If Power BI asks about privacy levels, choose **Private**.

## Keep your health data private

Your export can include years of health records and maps of where you've exercised. If you share your copy of HealthDash or put it on GitHub, leave out:

- the `apple_health_export` and `data` folders inside `health-dashboard`
- any `.pbix` files, and the `.pbi` folders inside `powerbi`, because Power BI saves your data in them

## Common problems

| What you see | What to do |
|--------------|------------|
| `python3` or `py` isn't found | Install Python (step 1), then close the terminal and open a new one |
| `No such file or directory` or `cannot find the path` | Check that you've unzipped both HealthDash and your health export. If you have, the terminal is probably in the wrong folder. Repeat step 3, then step 4 if you haven't done it yet |
| `No module named ...` | Run the second command in step 4 again |
| `health_daily.csv` or `health.duckdb` is missing | Run the `run_pipeline.py` command before opening the dashboard |
| The browser says it can't connect | Check that the terminal is still open, then run the dashboard command again |
| Power BI can't find a file | Close Power BI, run the `setup_powerbi.py` command, then open the report and refresh |

Still stuck? Open the **Issues** tab at the top of this GitHub page and describe what happened. Include the error message, but leave out any health data.

## How it started

I started this project a long time ago, and back then it was only a Power BI report. I kept adding to it, and it eventually grew into what's here now: a dashboard that runs in the browser on Mac or Windows, sample data to try it with, estimates for the hours my watch was off, and a model that predicts resting heart rate. The Power BI report is still here too.

## More details

The [technical README](health-dashboard/README.md) covers the files, the SQL database, how missing data is handled, the prediction model and its accuracy.

## License

HealthDash is free to use, change and share, including for commercial purposes, as long as you keep the copyright and license notice. It comes with no warranty. See the [MIT License](LICENSE).
