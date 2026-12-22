"""Forward evaluation and optional, reproducible API model build."""
import argparse
import joblib
import json
from pathlib import Path
import pandas as pd
from sklearn.ensemble import RandomForestRegressor, ExtraTreesRegressor
from sklearn.tree import DecisionTreeRegressor
from sklearn.metrics import mean_absolute_error, root_mean_squared_error, r2_score
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.pipeline import Pipeline
from train import DATA, OUT, YIELD_CAT, YIELD_NUM, SEED

TARGET = "hg/ha_yield"
FEATURES = YIELD_CAT + YIELD_NUM


def models():
    return {
        "Decision Tree": DecisionTreeRegressor(random_state=SEED),
        "Random Forest": RandomForestRegressor(n_estimators=32, random_state=SEED, n_jobs=2),
        "Extra Trees": ExtraTreesRegressor(n_estimators=32, random_state=SEED, n_jobs=2),
    }


def fit(name, frame):
    pre = ColumnTransformer([
        ("cat", OneHotEncoder(handle_unknown="ignore"), YIELD_CAT),
        ("num", StandardScaler(), YIELD_NUM),
    ])
    pipe = Pipeline([("pre", pre), ("model", models()[name])])
    pipe.fit(frame[FEATURES], frame[TARGET])
    if hasattr(pipe[-1], "n_jobs"):
        pipe[-1].n_jobs = 1
    return pipe


def evaluate(train, test, names):
    assert train.Year.max() < test.Year.min()
    scores = []
    for name in names:
        pred = fit(name, train).predict(test[FEATURES])
        actual = test[TARGET]
        scores.append(dict(model=name, r2=round(r2_score(actual, pred), 5),
                           mae=round(mean_absolute_error(actual, pred), 2),
                           rmse=round(root_mean_squared_error(actual, pred), 2)))
        print(scores[-1], flush=True)
    return scores


def run():
    data = pd.read_csv(DATA / "yield_df.csv")
    dev = data[data.Year <= 2010]
    validation = evaluate(dev[dev.Year <= 2007], dev[dev.Year >= 2008], models())
    winner = min(validation, key=lambda row: row["mae"])["model"]
    test = data[data.Year >= 2011]
    final = evaluate(dev, test, dict.fromkeys(["Decision Tree", winner]))
    return dict(chosen=winner, validation=validation, results=final,
                train_size=len(dev), test_size=len(test), test_years=[2011, 2013],
                selection="Lowest 2008-2010 MAE after training through 2007",
                units="hg/ha")


def build(scores):
    """Bundle the selected pipeline and its metadata. Leave legacy demo intact."""
    data = pd.read_csv(DATA / "yield_df.csv")
    train = data[data.Year < scores["test_years"][0]]
    test = data[data.Year >= scores["test_years"][0]]
    model = fit(scores["chosen"], train)
    prediction = model.predict(test[FEATURES])
    actual = mean_absolute_error(test[TARGET], prediction)
    if abs(actual - scores["results"][-1]["mae"]) > 0.01:
        raise ValueError("Yield metrics changed. Rerun validation with this sklearn version.")
    path = OUT / "temporal_yield.joblib"
    tmp = path.with_suffix(".tmp")
    joblib.dump({"model": model, "scores": scores}, tmp, compress=3)
    restored = joblib.load(tmp)
    if not (prediction == restored["model"].predict(test[FEATURES])).all():
        raise ValueError("Prediction parity failed")
    tmp.replace(path)
    print("Verified", len(test), "predictions after serialization")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--build", action="store_true", help="Also save the validated API model")
    mode.add_argument("--restore", action="store_true", help="Rebuild only the selected model from recorded metrics")
    args = parser.parse_args()
    report = Path(__file__).with_name("yield_evaluation.json")
    scores = json.loads(report.read_text(encoding="utf-8")) if args.restore else run()
    if args.build or args.restore:
        build(scores)
    if not args.restore:
        report.write_text(json.dumps(scores, indent=2) + "\n", encoding="utf-8")
