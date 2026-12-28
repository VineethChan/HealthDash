"""
predict.py
----------
Estimates a day's resting heart rate from sleep and steps on earlier days, plus
the weekday and time of year.

The features are yesterday's values and the 7-day averages up to yesterday.
Past resting heart rate is left out on purpose, so the model has to learn from
behavior instead of repeating the last reading.

Evaluation uses TimeSeriesSplit, which always trains on earlier days and tests
on later ones. A random split would let the model see the future. The score is
compared with a baseline that always predicts the training average.

Run:  python predict.py
Outputs:
  data/processed/predictions.csv        actual and predicted resting HR, from a
                                        final model trained on every day
  data/processed/feature_importance.csv ranked feature importances
  data/processed/model_metrics.json     cross-validated errors
"""

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.metrics import mean_absolute_error, mean_squared_error
from sklearn.model_selection import TimeSeriesSplit
from sklearn.pipeline import Pipeline

CSV = "data/processed/health_daily.csv"
TARGET = "resting_heart_rate"


def build_features(df):
    """Create leakage-free features for predicting each day's resting HR."""
    df = df.sort_values("date").reset_index(drop=True).copy()

    feat = pd.DataFrame({"date": df["date"]})
    # Prior-day behavior (what you knew yesterday)
    feat["steps_lag1"] = df["steps"].shift(1)
    feat["sleep_lag1"] = df["sleep_hours"].shift(1)
    # Trailing 7-day behavioral context, shifted so the current day is excluded
    feat["steps_7d"] = df["steps"].rolling(7, min_periods=3).mean().shift(1)
    feat["sleep_7d"] = df["sleep_hours"].rolling(7, min_periods=3).mean().shift(1)
    # Calendar signal (captures weekly / seasonal rhythm)
    feat["weekday_num"] = df["date"].dt.weekday
    feat["day_of_year"] = df["date"].dt.dayofyear

    feat[TARGET] = df[TARGET]
    # Keep every row where the target exists; missing *features* (e.g. sparse
    # sleep data) are imputed in the model below rather than dropping the row.
    feat = feat.dropna(subset=[TARGET]).reset_index(drop=True)
    return feat


def make_model():
    """Median-impute missing features, then a RandomForest. Imputation lets the
    model use rows even when a predictor (e.g. sparse sleep data) is missing,
    rather than discarding them."""
    return Pipeline([
        # keep_empty_features keeps a column even if a CV fold has no observations
        # for it (fills 0), so the feature set stays consistent across folds.
        ("impute", SimpleImputer(strategy="median", keep_empty_features=True)),
        ("rf", RandomForestRegressor(n_estimators=200, random_state=0, n_jobs=-1)),
    ])


def evaluate(feat):
    """TimeSeriesSplit CV: model vs. mean baseline."""
    feature_cols = [c for c in feat.columns if c not in ("date", TARGET)]
    X = feat[feature_cols].to_numpy()
    y = feat[TARGET].to_numpy()

    tscv = TimeSeriesSplit(n_splits=5)
    model_mae, model_rmse, base_mae, base_rmse = [], [], [], []

    for train_idx, test_idx in tscv.split(X):
        model = make_model()
        model.fit(X[train_idx], y[train_idx])
        pred = model.predict(X[test_idx])

        # Baseline: always predict the training-set mean resting HR
        base_pred = np.full(len(test_idx), y[train_idx].mean())
        actual = y[test_idx]

        model_mae.append(mean_absolute_error(actual, pred))
        model_rmse.append(np.sqrt(mean_squared_error(actual, pred)))
        base_mae.append(mean_absolute_error(actual, base_pred))
        base_rmse.append(np.sqrt(mean_squared_error(actual, base_pred)))

    return {
        "feature_cols": feature_cols,
        "model_mae": np.mean(model_mae), "model_rmse": np.mean(model_rmse),
        "base_mae": np.mean(base_mae), "base_rmse": np.mean(base_rmse),
    }


def main():
    df = pd.read_csv(CSV, parse_dates=["date"])
    # Train only on valid days; low-wear days already have resting HR blanked,
    # and excluded days are dropped, so the model never learns from bad data.
    if "valid_day" in df.columns:
        df = df[df["valid_day"]].reset_index(drop=True)
    feat = build_features(df)

    # Need enough labeled days for 5-fold time-series CV to be meaningful.
    if len(feat) < 60:
        print(f"Skipping model: only {len(feat)} day(s) with resting-HR data "
              f"(need ~60+). The watch records resting HR, so more watch wear "
              f"over time will enable this.")
        return

    results = evaluate(feat)

    # Fit a final model on all rows for feature importances + saved predictions
    feature_cols = results["feature_cols"]
    X, y = feat[feature_cols].to_numpy(), feat[TARGET].to_numpy()
    final = make_model().fit(X, y)

    importance = (pd.DataFrame({"feature": feature_cols,
                                "importance": final.named_steps["rf"].feature_importances_})
                  .sort_values("importance", ascending=False)
                  .reset_index(drop=True))
    importance.to_csv("data/processed/feature_importance.csv", index=False)

    out = feat[["date", TARGET]].copy()
    out["predicted"] = final.predict(X).round(1)
    out = out.rename(columns={TARGET: "actual"})
    out.to_csv("data/processed/predictions.csv", index=False)

    # Save CV metrics so the dashboard can display them
    import json
    with open("data/processed/model_metrics.json", "w") as f:
        json.dump({
            "model_mae": round(results["model_mae"], 2),
            "model_rmse": round(results["model_rmse"], 2),
            "base_mae": round(results["base_mae"], 2),
            "mae_improvement_pct": round(
                100 * (results["base_mae"] - results["model_mae"]) / results["base_mae"], 0),
        }, f, indent=2)

    mae, rmse = results["model_mae"], results["model_rmse"]
    bmae, brmse = results["base_mae"], results["base_rmse"]
    improve = 100 * (bmae - mae) / bmae if bmae else 0.0

    print("Estimating resting heart rate from recent behavior (TimeSeriesSplit, 5 folds)")
    print(f"  Model     MAE {mae:5.2f} bpm   RMSE {rmse:5.2f} bpm")
    print(f"  Baseline  MAE {bmae:5.2f} bpm   RMSE {brmse:5.2f} bpm   (always predicts the mean)")
    print(f"  Model MAE is {abs(improve):.0f}% {'lower' if improve >= 0 else 'higher'} than the baseline")
    print("\n  Top features:")
    for _, r in importance.head(4).iterrows():
        print(f"    {r['feature']:<12} {r['importance']:.3f}")
    print("\n  Wrote predictions.csv, feature_importance.csv and model_metrics.json")


if __name__ == "__main__":
    main()
