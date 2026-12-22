"""
Distribution transformer failure-risk ranking (Odisha Energy Innovation Hackathon 2027, Problem 4).

Reproduces every number in the technical note:
  1. Builds history features for each transformer (dt_maint_id) at a series of cut-off dates.
  2. Validates on the Apr-May 2026 window (models trained only on windows ending before 1 Apr 2026),
     against a simple baseline.
  3. Retrains on all windows ending by 31 May 2026 and ranks the 329 candidates for Jun-Sep 2026.

Usage:
  python src/pipeline.py --data "E:/transformers/Datasets/statement_4"

The challenge data is read from the --data folder (outside this repository) and is never copied into it.
Outputs go to ./outputs/ , which is git-ignored because it is derived from the challenge data.
"""
import argparse
import json
import os
import re

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

SEED = 42

# ---------------------------------------------------------------------------
# Keyword groups mined from work notes and parts serviced (proxy for oil /
# insulation condition, since no oil or temperature readings are provided)
# ---------------------------------------------------------------------------
KEYWORDS = {
    "kw_oil": r"\boil|leak|topping|top up|top-up|seepage",
    "kw_breather": r"breather|silica|gel",
    "kw_bushing": r"bushing|bush\b",
    "kw_fuse": r"fuse|\bdo\b|d\.o|\bhg\b|lt\s*kiosk|mccb|\bacb\b",
    "kw_cable": r"cable|jumper|lug|connector|termination",
    "kw_earthing": r"earth",
    "kw_overload": r"over\s*load|overload|load\s*increase|augment",
    "kw_heat": r"heat|hot|burn|burnt|fire|smoke|spark",
    "kw_winding": r"winding|insulation|\bir\b|megger|tan\s*delta",
    "kw_tap": r"tap|ntc|oltc",
    "kw_lightning": r"lightning|\bla\b|arrester|surge",
    "kw_failed": r"fail|damage|faulty|defect|replace|repla",
}

REASON_TEXT = {
    "n_fail_all": "many past breakdown/corrective jobs",
    "n_fail_180": "breakdown/corrective jobs in the last 6 months",
    "n_fail_90": "breakdown/corrective jobs in the last 3 months",
    "n_prev_all": "frequent preventive maintenance",
    "n_prev_180": "preventive maintenance in the last 6 months",
    "n_any_all": "many maintenance notifications overall",
    "days_since_fail": "time since last breakdown/corrective job",
    "days_since_prev": "time since last preventive maintenance",
    "days_since_any": "time since last notification",
    "never_failed": "no breakdown/corrective history",
    "mean_repair_days": "long repair durations in the past",
    "rating_kva": "transformer rating (kVA)",
    "loc_fail_180": "many failures at the same substation/office recently",
    "loc_dt_count": "busy substation/office (many transformers)",
    "kw_oil": "past oil leak / low oil / topping notes",
    "kw_breather": "breather / silica gel issues noted",
    "kw_bushing": "bushing problems noted",
    "kw_fuse": "repeated fuse / LT kiosk problems",
    "kw_cable": "cable / jumper / connector problems",
    "kw_earthing": "earthing problems noted",
    "kw_overload": "overload noted in work notes",
    "kw_heat": "heating / burning noted",
    "kw_winding": "winding / insulation issues noted",
    "kw_tap": "tap changer issues noted",
    "kw_lightning": "lightning / surge damage noted",
    "kw_failed": "parts reported failed or replaced",
}

ACTIONS = {
    "kw_oil": "Check oil level and leaks; test oil (BDV) if possible",
    "kw_breather": "Replace silica gel; check breather",
    "kw_bushing": "Inspect and clean bushings",
    "kw_fuse": "Check LT/HT fuses, DO set and LT kiosk",
    "kw_cable": "Tighten/replace jumpers, lugs and cable terminations",
    "kw_earthing": "Measure earth resistance; repair earthing",
    "kw_overload": "Check load balance; plan load shifting or augmentation",
    "kw_heat": "Thermal (IR) scan of terminals and tank",
    "kw_winding": "IR / megger test of windings",
    "kw_tap": "Inspect tap changer",
    "kw_lightning": "Check lightning arresters",
}
DEFAULT_ACTION = "General inspection: oil level, breather, bushings, fuses, earthing"


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------
def load_notifications(data_dir):
    parts = []
    for split in ["train", "val"]:
        p = os.path.join(data_dir, split, "maintenance_notifications.parquet")
        if not os.path.exists(p):
            p = os.path.join(data_dir, split, "maintenance_notifications")
        df = pd.read_parquet(p)
        df["split"] = split
        parts.append(df)
    n = pd.concat(parts, ignore_index=True)
    n["malfunct_start"] = pd.to_datetime(n["malfunct_start"])
    n["malfunct_end"] = pd.to_datetime(n["malfunct_end"])
    t = n["notification_type"].astype(str).str.lower()
    n["is_fail"] = t.str.contains("break") | t.str.contains("correct")
    n["is_prev"] = t.str.contains("prevent")
    n["text"] = (
        n["notification_text"].fillna("") + " | " + n["parts_serviced"].fillna("")
    ).str.lower()
    n["repair_days"] = (n["malfunct_end"] - n["malfunct_start"]).dt.days
    rating = n["equipment_text"].fillna("").str.extract(r"(\d{2,4})\s*k\.?v\.?a", flags=re.I)[0]
    n["rating_kva"] = pd.to_numeric(rating, errors="coerce")
    for k, pat in KEYWORDS.items():
        n[k] = n["text"].str.contains(pat, regex=True)
    return n


# ---------------------------------------------------------------------------
# Features at a cut-off date (only information known before the cut-off)
# ---------------------------------------------------------------------------
def features_at(n, cutoff, ids):
    cutoff = pd.Timestamp(cutoff)
    h = n[n["malfunct_start"] < cutoff]
    hid = h[h["dt_maint_id"].notna()]
    start = n["malfunct_start"].min()
    max_gap = (cutoff - start).days + 30

    f = pd.DataFrame(index=pd.Index(ids, name="dt_maint_id"))
    g = hid.groupby("dt_maint_id")

    def days_back(d):
        return cutoff - pd.Timedelta(days=d)

    f["n_any_all"] = g.size()
    f["n_fail_all"] = g["is_fail"].sum()
    f["n_prev_all"] = g["is_prev"].sum()
    recent180 = hid[hid["malfunct_start"] >= days_back(180)].groupby("dt_maint_id")
    recent90 = hid[hid["malfunct_start"] >= days_back(90)].groupby("dt_maint_id")
    f["n_fail_180"] = recent180["is_fail"].sum()
    f["n_prev_180"] = recent180["is_prev"].sum()
    f["n_fail_90"] = recent90["is_fail"].sum()

    last_any = g["malfunct_start"].max()
    last_fail = hid[hid["is_fail"]].groupby("dt_maint_id")["malfunct_start"].max()
    last_prev = hid[hid["is_prev"]].groupby("dt_maint_id")["malfunct_start"].max()
    f["days_since_any"] = (cutoff - last_any).dt.days
    f["days_since_fail"] = (cutoff - last_fail).dt.days
    f["days_since_prev"] = (cutoff - last_prev).dt.days
    f["mean_repair_days"] = hid[hid["is_fail"]].groupby("dt_maint_id")["repair_days"].mean()
    f["rating_kva"] = g["rating_kva"].median()

    for k in KEYWORDS:
        f[k] = g[k].sum()

    # Location (substation / office) context, including rows with no transformer id
    loc_of_id = hid.groupby("dt_maint_id")["functional_location_text"].agg(
        lambda s: s.mode().iat[0] if len(s.mode()) else None
    )
    loc_fail = (
        h[(h["is_fail"]) & (h["malfunct_start"] >= days_back(180))]
        .groupby("functional_location_text").size()
    )
    loc_dts = hid.groupby("functional_location_text")["dt_maint_id"].nunique()
    f["loc_fail_180"] = loc_of_id.reindex(f.index).map(loc_fail)
    f["loc_dt_count"] = loc_of_id.reindex(f.index).map(loc_dts)

    count_cols = ["n_any_all", "n_fail_all", "n_prev_all", "n_fail_180", "n_prev_180",
                  "n_fail_90", "loc_fail_180", "loc_dt_count"] + list(KEYWORDS)
    f[count_cols] = f[count_cols].fillna(0)
    f["never_failed"] = f["days_since_fail"].isna().astype(int)
    for c in ["days_since_any", "days_since_fail", "days_since_prev"]:
        f[c] = f[c].fillna(max_gap)
    f["mean_repair_days"] = f["mean_repair_days"].fillna(0)
    f["rating_kva"] = f["rating_kva"].fillna(n["rating_kva"].median())
    f["loc_of_id"] = loc_of_id.reindex(f.index)
    return f


def labels_for(n, ids, start, end):
    w = n[(n["malfunct_start"] >= pd.Timestamp(start)) & (n["malfunct_start"] < pd.Timestamp(end)) & n["is_fail"]]
    hit = set(w["dt_maint_id"].dropna())
    return pd.Series([int(i in hit) for i in ids], index=pd.Index(ids, name="dt_maint_id"))


def seen_before(n, cutoff):
    return sorted(n.loc[(n["malfunct_start"] < pd.Timestamp(cutoff)) & n["dt_maint_id"].notna(), "dt_maint_id"].unique())


def build_examples(n, cutoffs, horizon_months):
    rows = []
    for c in cutoffs:
        c = pd.Timestamp(c)
        end = c + pd.DateOffset(months=horizon_months)
        ids = seen_before(n, c)
        if not ids:
            continue
        X = features_at(n, c, ids)
        X["y"] = labels_for(n, ids, c, end)
        X["cutoff"] = c
        rows.append(X)
    return pd.concat(rows)


FEATURES = [
    "n_any_all", "n_fail_all", "n_prev_all", "n_fail_180", "n_prev_180", "n_fail_90",
    "days_since_any", "days_since_fail", "days_since_prev", "never_failed",
    "mean_repair_days", "rating_kva", "loc_fail_180", "loc_dt_count",
] + list(KEYWORDS)


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------
def baseline_score(X):
    """Baseline: rank by number of breakdown/corrective jobs in the last 6 months,
    ties broken by recency of the last failure (more recent = higher)."""
    return X["n_fail_180"] * 1000 - X["days_since_fail"]


def make_logreg():
    return make_pipeline(
        StandardScaler(),
        # alpha = 1/C (scikit-learn >= 1.10 replaces C with alpha; same model)
        LogisticRegression(alpha=1 / 0.3, class_weight="balanced", max_iter=2000, random_state=SEED),
    )


def make_gbm():
    return HistGradientBoostingClassifier(
        max_depth=3, learning_rate=0.05, max_iter=150, min_samples_leaf=20,
        l2_regularization=1.0, class_weight="balanced", random_state=SEED,
    )


SMALL_FEATURES = ["n_fail_all", "n_fail_180", "n_fail_90", "n_any_all", "days_since_fail",
                  "days_since_any", "never_failed", "loc_fail_180", "kw_oil", "kw_heat", "kw_failed"]


def make_logreg_small():
    return make_pipeline(
        StandardScaler(),
        LogisticRegression(alpha=1 / 0.1, class_weight="balanced", max_iter=2000, random_state=SEED),
    )


def _pct(x):
    return pd.Series(np.asarray(x, dtype=float)).rank(pct=True).values


SCORERS = {
    "baseline": "Baseline: recent failure count",
    "logreg": "Logistic regression (all features)",
    "logreg_small": "Logistic regression (core features)",
    "gbm": "Gradient boosting",
    "blend_base_logreg": "Blend: baseline + logistic regression",
    "blend_base_gbm": "Blend: baseline + gradient boosting",
    "blend_all": "Blend: baseline + logistic + boosting",
}


def score_all(train_df, X):
    """Fit every model on train_df and return a dict of scores for X (higher = riskier)."""
    y = train_df["y"]
    lr = make_logreg().fit(train_df[FEATURES], y)
    lrs = make_logreg_small().fit(train_df[SMALL_FEATURES], y)
    gb = make_gbm().fit(train_df[FEATURES], y)
    s = {
        "baseline": baseline_score(X).values.astype(float),
        "logreg": lr.predict_proba(X[FEATURES])[:, 1],
        "logreg_small": lrs.predict_proba(X[SMALL_FEATURES])[:, 1],
        "gbm": gb.predict_proba(X[FEATURES])[:, 1],
    }
    s["blend_base_logreg"] = (_pct(s["baseline"]) + _pct(s["logreg"])) / 2
    s["blend_base_gbm"] = (_pct(s["baseline"]) + _pct(s["gbm"])) / 2
    s["blend_all"] = (_pct(s["baseline"]) + _pct(s["logreg"]) + _pct(s["gbm"])) / 3
    return s


def rank_metrics(y, score):
    y = np.asarray(y)
    score = np.asarray(score, dtype=float)
    order = np.argsort(-score, kind="stable")
    out = {"n": int(len(y)), "positives": int(y.sum())}
    if y.sum() == 0 or y.sum() == len(y):
        return out
    out["roc_auc"] = round(float(roc_auc_score(y, score)), 3)
    out["avg_precision"] = round(float(average_precision_score(y, score)), 3)
    out["base_rate"] = round(float(y.mean()), 3)
    for frac in [0.1, 0.2, 0.3]:
        k = max(1, int(round(frac * len(y))))
        top = y[order[:k]]
        out[f"recall@top{int(frac*100)}%"] = round(float(top.sum() / y.sum()), 3)
        out[f"precision@top{int(frac*100)}%"] = round(float(top.mean()), 3)
    return out


def explain_logreg(model, X, top_n=3):
    scaler = model.named_steps["standardscaler"]
    lr = model.named_steps["logisticregression"]
    z = scaler.transform(X[FEATURES])
    contrib = z * lr.coef_[0]
    reasons, actions = [], []
    for row, zrow in zip(contrib, z):
        # Only cite features that are high for this transformer and push risk up,
        # so every reason is a plain, true statement ("bushing problems noted").
        idx = [i for i in np.argsort(-row) if row[i] > 0 and zrow[i] > 0][:top_n]
        r = []
        for i in idx:
            name = FEATURES[i]
            text = REASON_TEXT.get(name, name)
            if name.startswith("days_since"):
                text = "long " + text
            r.append(text)
        reasons.append(r + [""] * (top_n - len(r)))
        kw = [FEATURES[i] for i in idx if FEATURES[i] in ACTIONS]
        actions.append("; ".join(ACTIONS[k] for k in kw) if kw else DEFAULT_ACTION)
    return reasons, actions


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def run(data_dir, out_dir="outputs", verbose=True):
    """Train, validate and rank. Returns (report dict, ranked DataFrame)."""
    import joblib
    os.makedirs(out_dir, exist_ok=True)

    n = load_notifications(data_dir)
    cands = pd.read_parquet(os.path.join(data_dir, "test", "prediction_candidates.parquet"))
    win_start = pd.Timestamp(cands["window_start"].min())
    win_end = pd.Timestamp(cands["window_end"].max()) + pd.Timedelta(days=1)

    summary = {
        "notifications": int(len(n)),
        "with_dt_id": int(n["dt_maint_id"].notna().sum()),
        "failure_type": int(n["is_fail"].sum()),
        "preventive": int(n["is_prev"].sum()),
        "date_range": [str(n["malfunct_start"].min().date()), str(n["malfunct_start"].max().date())],
        "candidates": int(len(cands)),
        "keyword_hits_in_failure_notes": {
            k: int(n.loc[n["is_fail"], k].sum()) for k in KEYWORDS
        },
    }

    # ---------------- Validation: rolling back-test of every scorer ----------------
    # Each test window is 2 months. Models are trained only on windows that end on or before
    # the test cut-off, so nothing from the test window leaks into training.
    first = n["malfunct_start"].min().normalize() + pd.offsets.MonthBegin(1)
    test_cuts = [pd.Timestamp(d) for d in ["2026-01-01", "2026-02-01", "2026-03-01", "2026-04-01"]]
    per_window = {}
    for c in test_cuts:
        tr_cuts = pd.date_range(first + pd.DateOffset(months=1), c - pd.DateOffset(months=2), freq="MS")
        if len(tr_cuts) == 0:
            continue
        tr = build_examples(n, tr_cuts, 2)
        if tr["y"].sum() < 3:
            continue
        ids_c = seen_before(n, c)
        Xc = features_at(n, c, ids_c)
        yc = labels_for(n, ids_c, c, c + pd.DateOffset(months=2))
        if yc.sum() == 0:
            continue
        scores = score_all(tr, Xc)
        per_window[str(c.date())] = {k: rank_metrics(yc, v) for k, v in scores.items()}

    names = list(SCORERS)
    metric_keys = ["roc_auc", "avg_precision", "recall@top10%", "recall@top20%", "recall@top30%",
                   "precision@top10%", "precision@top20%"]
    backtest_mean = {}
    for k in names:
        row = {}
        for m in metric_keys:
            vals = [w[k][m] for w in per_window.values() if m in w[k]]
            if vals:
                row[m] = round(float(np.mean(vals)), 3)
        row["windows"] = len(per_window)
        row["positives_total"] = int(sum(w[k]["positives"] for w in per_window.values()))
        backtest_mean[k] = row

    # Choose by mean average precision across windows (ties: mean ROC-AUC)
    best = max(names, key=lambda k: (backtest_mean[k].get("avg_precision", -1),
                                      backtest_mean[k].get("roc_auc", -1)))
    apr = per_window.get("2026-04-01", {})
    validation = {
        "method": "Rolling back-test: 2-month test windows starting " +
                  ", ".join(per_window) + "; each trained only on earlier windows.",
        "validation_window": ["2026-04-01", "2026-05-31"],
        "results": apr,                 # the latest window (Apr-May 2026)
        "backtest_mean": backtest_mean,  # average over all windows
        "per_window": per_window,
        "chosen_model": best,
    }

    # ---------------- Final: retrain, rank the 329 candidates ----------------
    horizon = max(1, round((win_end - win_start).days / 30))
    last_label_end = win_start  # labels known up to 31 May 2026
    final_cuts = pd.date_range(first + pd.DateOffset(months=1),
                               last_label_end - pd.DateOffset(months=horizon), freq="MS")
    if len(final_cuts) == 0:
        final_cuts = pd.DatetimeIndex([first + pd.DateOffset(months=1)])
    trf = build_examples(n, final_cuts, horizon)
    ids_test = list(cands["dt_maint_id"])
    Xt = features_at(n, win_start, ids_test)

    logreg = make_logreg().fit(trf[FEATURES], trf["y"])
    score = score_all(trf, Xt)[best]
    if best == "baseline":
        score = _pct(score)  # show as a 0-1 score

    reasons, actions = explain_logreg(logreg, Xt)
    out = pd.DataFrame({
        "dt_maint_id": ids_test,
        "risk_score": np.round(score, 4),
    })
    out["rank"] = out["risk_score"].rank(ascending=False, method="first").astype(int)
    out["risk_band"] = pd.cut(out["rank"], [0, int(0.1 * len(out)), int(0.3 * len(out)), len(out) + 1],
                              labels=["High", "Medium", "Low"])
    out["reason_1"] = [r[0] for r in reasons]
    out["reason_2"] = [r[1] for r in reasons]
    out["reason_3"] = [r[2] for r in reasons]
    out["suggested_action"] = actions
    out["past_failures"] = Xt["n_fail_all"].values.astype(int)
    out["days_since_last_failure"] = np.where(Xt["never_failed"].values == 1, None,
                                              Xt["days_since_fail"].values)
    out["location"] = Xt["loc_of_id"].values
    out = out.sort_values("rank")
    out.to_csv(os.path.join(out_dir, "ranked_candidates.csv"), index=False)
    joblib.dump({"model": logreg, "features": FEATURES}, os.path.join(out_dir, "model.joblib"))

    # Plain-language feature weights (for the technical note)
    coefs = pd.Series(logreg.named_steps["logisticregression"].coef_[0], index=FEATURES)
    weights = coefs.sort_values(ascending=False).round(3).to_dict()

    report = {
        "data_summary": summary,
        "validation": validation,
        "final": {
            "horizon_months": horizon,
            "training_cutoffs": [str(c.date()) for c in final_cuts],
            "training_examples": int(len(trf)),
            "training_positives": int(trf["y"].sum()),
            "model_used": best,
            "logreg_feature_weights": weights,
        },
    }
    with open(os.path.join(out_dir, "metrics.json"), "w") as fh:
        json.dump(report, fh, indent=2, default=str)
    if verbose:
        print(json.dumps(report, indent=2, default=str))
        print(f"\nRanked list written to {os.path.join(out_dir, 'ranked_candidates.csv')}")
    return report, out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=os.environ.get("DT_DATA_DIR"), help="Path to statement_4 folder")
    ap.add_argument("--out", default="outputs")
    args = ap.parse_args()
    if not args.data:
        raise SystemExit("Give the data folder: --data <path to statement_4> (or set DT_DATA_DIR)")
    run(args.data, args.out)


if __name__ == "__main__":
    main()
