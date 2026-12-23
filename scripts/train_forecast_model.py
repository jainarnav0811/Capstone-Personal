"""Train from the standard static build's aligned prices. Run from repository root."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

os.environ["OPENBLAS_NUM_THREADS"] = os.environ["OMP_NUM_THREADS"] = "1"
import numpy as np
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss, roc_auc_score
from sklearn.preprocessing import StandardScaler

from bar_hygiene import find_cross_market_phantom_dates, find_phantom_bar_dates

GAP = 10
CUTS = (.55, .60, .65, .70)
MODELS = ("logistic", "boost", "blend")


def dataset():
    with tempfile.TemporaryDirectory() as tmp:
        panel, rows = (Path(tmp) / name for name in ("panel.json", "rows.json"))
        subprocess.run([sys.executable, "scripts/build_html.py", "--forecast-input", panel], check=True)
        p, _ = json.loads(panel.read_text())
        dates = p["d"]
        bars = {s: [[d, *r] for d, r in zip(dates, v)]
                for s, v in p["s"].items()}
        # Fail closed. Removing yesterday based on tomorrow would revise a past decision.
        shared = find_cross_market_phantom_dates(bars)
        for s, v in bars.items():
            suspect = find_phantom_bar_dates(v, cross_market_dates=shared)
            if suspect:
                raise ValueError(f"Review upstream phantom bars for {s}: {suspect}")
        subprocess.run(["node", "scripts/forecast_rows.js", panel, rows], check=True)
        names, data = json.loads(rows.read_text())
    t, stock, y, rule, *features = zip(*data)
    x = np.asarray(features, dtype=float).T.copy()
    if not np.isfinite(x).all():
        raise ValueError("Invalid feature")
    return dates, sorted(bars), names, np.array(t), np.array(stock), np.array(y), np.array(rule), x


def fit(x, y):
    scaler = StandardScaler().fit(x)
    lr = LogisticRegression(C=.001, max_iter=500, tol=1e-8).fit(scaler.transform(x), y)
    gb = GradientBoostingClassifier(n_estimators=28, learning_rate=.075, max_depth=2,
                                    min_samples_leaf=400, random_state=42).fit(x, y)
    return scaler, lr, gb


def predict(models, x):
    scaler, lr, gb = models
    a = lr.predict_proba(scaler.transform(x))[:, 1]
    b = gb.predict_proba(x)[:, 1]
    return np.column_stack([a, b, (a+b)/2])


def export(models, winner):
    scaler, lr, gb = models

    def node(tree, i=0):
        if tree.children_left[i] == -1:
            return tree.value[i, 0, 0] * gb.learning_rate
        return [int(tree.feature[i]), tree.threshold[i], node(tree, tree.children_left[i]),
                node(tree, tree.children_right[i])]

    prior = gb.init_.class_prior_
    parts = [dict(weights=lr.coef_[0].tolist(), bias=lr.intercept_[0],
                  mean=scaler.mean_.tolist(), scale=scaler.scale_.tolist()),
             dict(trees=[node(tree.tree_) for tree in gb.estimators_[:, 0]],
                  bias=np.log(prior[1]/prior[0]))]
    return parts if winner == 2 else [parts[winner]]


def calibrate(raw, y):
    return [LogisticRegression(C=1, tol=1e-9).fit(col[:, None], y) for col in raw.T]


def calibrated(cal, raw):
    return np.column_stack([model.predict_proba(col[:, None])[:, 1]
                            for model, col in zip(cal, raw.T)])


def metrics(y, p):
    hit = (p > .5) == y
    out = dict(n=len(y), correct=int(hit.sum()), accuracy=hit.mean(),
               brier=np.mean((p-y)**2), logLoss=log_loss(y, p), auc=roc_auc_score(y, p))
    for cut in CUTS:
        mask = np.maximum(p, 1-p) >= cut
        out[str(cut)] = dict(n=int(mask.sum()), correct=int(hit[mask].sum()),
                             coverage=mask.mean(), accuracy=hit[mask].mean() if mask.any() else None)
    return out


def compare(y, rule, probs):
    return {k: metrics(y, p) for k, p in zip(("rule", *MODELS), [rule, *probs.T])}


def train():
    dates, symbols, names, t, stocks, y, rule, x = dataset()
    start = len(dates)*3//4
    edges = np.linspace(start//2, start-GAP, 6, dtype=int)
    raw = np.full((len(t), 3), np.nan)
    cv = raw.copy()
    folds = []
    for lo, hi in zip(edges, edges[1:]):
        past = t+GAP < lo
        valid = (lo <= t) & (t < hi)
        raw[valid] = predict(fit(x[past], y[past]), x[valid])
        known = past & np.isfinite(raw[:, 0])
        if known.any():
            cv[valid] = calibrated(calibrate(raw[known], y[known]), raw[valid])
        folds.append([dates[t[past].max()], dates[lo], dates[hi-1]])
    scored = np.isfinite(cv[:, 0])
    scores = compare(y[scored], rule[scored], cv[scored])
    # Ordered tie-break favours a single model. Freeze selection before opening test.
    winner = max(range(3), key=lambda i: scores[MODELS[i]]["correct"])
    name = MODELS[winner]
    past = t+GAP < start
    known = past & np.isfinite(raw[:, 0])
    cal = calibrate(raw[known], y[known])
    models = fit(x[past], y[past])
    print("Selected on CV:", name, flush=True)
    test = t >= start
    probs = calibrated(cal, predict(models, x[test]))
    hold = compare(y[test], rule[test], probs)
    p = probs[:, winner]
    hit = (p > .5) == y[test]
    signal = np.maximum(p, 1-p) >= .60

    def counts(mask):
        return [int(a[mask].sum()) for a in (np.ones_like(hit), hit, signal, hit & signal)]

    def grouped(keys):
        return {str(k): counts(keys == k) for k in np.unique(keys)}

    model = dict(names=names, symbols=symbols, selected=name,
                 parts=export(models, winner), platt=[cal[winner].coef_[0, 0], cal[winner].intercept_[0]],
                 folds=folds, cv=scores, holdout=hold, start=dates[start], end=dates[-11],
                 matured=dates[-1], trainedThrough=dates[t[past].max()], upRate=y[test].mean(),
                 allUp=bool((p > .5).all()), years=grouped(np.array([dates[i][:4] for i in t[test]])),
                 stocks=grouped(stocks[test]))
    # Replay can display only outcomes resolved by the selected date.
    model["sessions"] = [[dates[i+10], *counts(t[test] == i)] for i in np.unique(t[test])]
    artifact = Path("data/forecast-model.json")
    artifact.write_text(json.dumps(model, separators=(",", ":"), allow_nan=False)+"\n", encoding="ascii")
    print(artifact.stat().st_size, "bytes")


if __name__ == "__main__":
    train()
