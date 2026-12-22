"""
TransformerGuard: failure-risk ranking and maintenance planning for distribution transformers.
Odisha Energy Innovation Hackathon 2027, Problem 4.

Run:  streamlit run app/app.py
The challenge data stays on this computer; set its folder in the sidebar.
"""
import json
import os
import sys

import numpy as np
import pandas as pd
import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import pipeline as P  # noqa: E402

OUT = os.path.join(ROOT, "outputs")
DECISIONS = os.path.join(OUT, "plan_decisions.csv")

st.set_page_config(page_title="TransformerGuard", layout="wide")


# ---------------------------------------------------------------------------
# Sidebar: data folder, training, privacy
# ---------------------------------------------------------------------------
st.sidebar.title("TransformerGuard")
st.sidebar.caption("Distribution transformer failure-risk ranking")
data_dir = st.sidebar.text_input(
    "Data folder (statement_4)",
    value=os.environ.get("DT_DATA_DIR", r"E:\transformers\Datasets\statement_4"),
)
demo_mode = st.sidebar.toggle(
    "Demo mode (hide IDs and locations)", value=True,
    help="Keep this ON when recording the demo video, so no record-level details are shown.",
)
train_clicked = st.sidebar.button("Train model and rank transformers", type="primary")

if train_clicked:
    if not os.path.isdir(data_dir):
        st.sidebar.error("Folder not found. Check the path.")
    else:
        with st.spinner("Training, validating and ranking..."):
            P.run(data_dir, OUT, verbose=False)
        st.cache_data.clear()
        st.sidebar.success("Done. Model trained and candidates ranked.")


@st.cache_data
def load_results():
    m = os.path.join(OUT, "metrics.json")
    r = os.path.join(OUT, "ranked_candidates.csv")
    if not (os.path.exists(m) and os.path.exists(r)):
        return None, None
    with open(m) as fh:
        report = json.load(fh)
    return report, pd.read_csv(r)


@st.cache_data
def load_notifs(path):
    return P.load_notifications(path)


@st.cache_data
def load_loading(path):
    p = os.path.join(path, "reference", "dt_peak_loading_2026_05.parquet")
    return pd.read_parquet(p) if os.path.exists(p) else None


report, ranked = load_results()
if report is None:
    st.title("TransformerGuard")
    st.info("Set the data folder in the sidebar, then click **Train model and rank transformers**.")
    st.stop()


def mask_id(s):
    return "DT-" + s.astype(str).str[-4:].str.upper() if demo_mode else s


ranked = ranked.copy()
ranked["Transformer"] = mask_id(ranked["dt_maint_id"])
ranked["location"] = ranked["location"].fillna("Unknown")

tabs = st.tabs(["Overview", "Risk ranking", "Maintenance plan", "Model validation",
                "Fleet loading (May 2026)", "Business case", "About & responsible AI"])

# ---------------------------------------------------------------------------
# Overview
# ---------------------------------------------------------------------------
with tabs[0]:
    st.header("Fleet risk overview: June to September 2026")
    s = report["data_summary"]
    c = st.columns(4)
    c[0].metric("Transformers ranked", s["candidates"])
    c[1].metric("High-risk (top 10%)", int((ranked["risk_band"] == "High").sum()))
    c[2].metric("Maintenance notifications used", s["notifications"])
    c[3].metric("Past breakdown/corrective jobs", s["failure_type"])

    left, right = st.columns(2)
    with left:
        st.subheader("Transformers by risk band")
        bands_df = ranked["risk_band"].value_counts().reindex(["High", "Medium", "Low"]).fillna(0).reset_index()
        bands_df.columns = ["band", "transformers"]
        bands_df["band"] = pd.Categorical(bands_df["band"], ["High", "Medium", "Low"], ordered=True)
        st.bar_chart(bands_df, x="band", y="transformers", sort=False)
    with right:
        st.subheader("What past failure notes mention")
        kw = pd.Series(s["keyword_hits_in_failure_notes"])
        kw.index = [P.REASON_TEXT.get(k, k) for k in kw.index]
        st.bar_chart(kw.sort_values(ascending=False))

    if os.path.isdir(data_dir):
        n = load_notifs(data_dir)
        st.subheader("Notifications per month (all transformers)")
        monthly = (n.assign(month=n["malfunct_start"].dt.to_period("M").dt.to_timestamp(),
                            kind=np.where(n["is_fail"], "Breakdown / corrective", "Preventive"))
                     .groupby(["month", "kind"]).size().unstack(fill_value=0))
        st.bar_chart(monthly)

# ---------------------------------------------------------------------------
# Risk ranking
# ---------------------------------------------------------------------------
with tabs[1]:
    st.header("Ranked transformers")
    f1, f2, f3 = st.columns([1, 1, 2])
    bands = f1.multiselect("Risk band", ["High", "Medium", "Low"], default=["High", "Medium"])
    top_n = f2.number_input("Show top N", 5, len(ranked), min(50, len(ranked)))
    loc_q = "" if demo_mode else f3.text_input("Filter by substation / office")
    view = ranked[ranked["risk_band"].isin(bands)]
    if loc_q:
        view = view[view["location"].str.contains(loc_q, case=False, na=False)]
    view = view.head(int(top_n))
    cols = ["rank", "Transformer", "risk_band", "risk_score", "reason_1", "reason_2",
            "reason_3", "suggested_action", "past_failures", "days_since_last_failure"]
    if not demo_mode:
        cols.insert(2, "location")
    st.dataframe(view[cols], hide_index=True, width="stretch",
                 column_config={"risk_score": st.column_config.ProgressColumn(
                     "Risk score", min_value=0.0, max_value=float(ranked["risk_score"].max()))})

    st.subheader("Why is this transformer flagged?")
    pick = st.selectbox("Transformer", view["Transformer"].tolist())
    if pick:
        row = view[view["Transformer"] == pick].iloc[0]
        a, b = st.columns([1, 2])
        a.metric("Rank", f"{row['rank']} of {len(ranked)}")
        a.metric("Risk band", row["risk_band"])
        a.metric("Past breakdown/corrective jobs", int(row["past_failures"]))
        b.markdown("**Main reasons**")
        for r in [row["reason_1"], row["reason_2"], row["reason_3"]]:
            if isinstance(r, str) and r:
                b.markdown(f"- {r}")
        b.markdown(f"**Suggested check:** {row['suggested_action']}")
        b.caption("The model only advises. A maintenance engineer decides what is done.")

# ---------------------------------------------------------------------------
# Maintenance plan (human in charge)
# ---------------------------------------------------------------------------
with tabs[2]:
    st.header("Maintenance plan: engineer review")
    st.write("Tick the transformers to inspect, adjust the action or date, and add a note. "
             "Overrides are saved, so planners stay in charge of every decision.")
    k = st.slider("Inspection capacity (transformers this cycle)", 5, len(ranked),
                  min(30, len(ranked)))
    plan = ranked.head(k)[["rank", "dt_maint_id", "Transformer", "risk_band",
                           "reason_1", "suggested_action"]].copy()
    plan["approve"] = True
    plan["planned_date"] = pd.Timestamp("2026-06-01").date()
    plan["engineer_note"] = ""
    if os.path.exists(DECISIONS):
        saved = pd.read_csv(DECISIONS)
        saved["planned_date"] = pd.to_datetime(saved["planned_date"]).dt.date
        plan = plan.drop(columns=["approve", "planned_date", "engineer_note", "suggested_action"]).merge(
            saved[["dt_maint_id", "approve", "planned_date", "engineer_note", "suggested_action"]],
            on="dt_maint_id", how="left")
        plan["approve"] = plan["approve"].fillna(True).astype(bool)
        plan["planned_date"] = plan["planned_date"].fillna(pd.Timestamp("2026-06-01").date())
        plan["engineer_note"] = plan["engineer_note"].fillna("")
        plan["suggested_action"] = plan["suggested_action"].fillna(P.DEFAULT_ACTION)
    edited = st.data_editor(
        plan.drop(columns=["dt_maint_id"]), hide_index=True, width="stretch",
        disabled=["rank", "Transformer", "risk_band", "reason_1"],
        column_config={"approve": st.column_config.CheckboxColumn("Approve"),
                       "planned_date": st.column_config.DateColumn("Planned date"),
                       "suggested_action": st.column_config.TextColumn("Action", width="large")},
    )
    c1, c2 = st.columns(2)
    if c1.button("Save decisions"):
        out = edited.copy()
        out["dt_maint_id"] = plan["dt_maint_id"].values
        out.to_csv(DECISIONS, index=False)
        st.success(f"Saved. {int(out['approve'].sum())} transformers approved for inspection.")
    c2.download_button("Download work plan (CSV)",
                       edited[edited["approve"]].to_csv(index=False).encode(),
                       "maintenance_plan.csv", "text/csv")

# ---------------------------------------------------------------------------
# Model validation
# ---------------------------------------------------------------------------
with tabs[3]:
    st.header("Validation on data the model never saw")
    v = report["validation"]
    st.write(v.get("method", ""))
    label = lambda idx: idx.map(lambda k: P.SCORERS.get(k, k))
    show = ["roc_auc", "avg_precision", "recall@top10%", "recall@top20%", "recall@top30%",
            "precision@top10%", "precision@top20%"]
    if "backtest_mean" in v:
        st.subheader("Average over all test windows")
        bm = pd.DataFrame(v["backtest_mean"]).T
        bm.index = label(bm.index)
        st.dataframe(bm[[c for c in show + ["positives_total"] if c in bm.columns]], width="stretch")
        rc = [c for c in bm.columns if c.startswith("recall@")]
        if rc:
            st.subheader("Share of actual failures caught in the top of the list (average)")
            st.bar_chart(bm[rc].T, stack=False)
    if v.get("results"):
        st.subheader("Latest window: April to May 2026")
        res = pd.DataFrame(v["results"]).T
        res.index = label(res.index)
        st.dataframe(res, width="stretch")
    st.caption(f"Scorer used for the final ranking: **{P.SCORERS.get(v['chosen_model'], v['chosen_model'])}** "
               "(highest average precision across windows). Failures are rare, so these figures rest "
               "on a small number of events.")
    with st.expander("What pushes risk up or down (logistic regression weights)"):
        w = pd.Series(report["final"]["logreg_feature_weights"])
        w.index = [P.REASON_TEXT.get(i, i) for i in w.index]
        st.bar_chart(w)

# ---------------------------------------------------------------------------
# Fleet loading
# ---------------------------------------------------------------------------
with tabs[4]:
    st.header("Fleet loading, May 2026")
    st.caption("The loading table uses a different ID system from the maintenance records, "
               "so it cannot be linked transformer by transformer. It is shown at fleet level only.")
    ld = load_loading(data_dir) if os.path.isdir(data_dir) else None
    if ld is None:
        st.info("Loading file not found in the data folder.")
    else:
        per_dt = ld.groupby("dt_loading_key").agg(
            peak=("loading_fraction", "max"),
            capacity=("dt_capacity_kva", "first"),
            band=("persistent_loading_band", lambda s: s.mode().iat[0]))
        c = st.columns(3)
        c[0].metric("Transformers with loading data", len(per_dt))
        c[1].metric("Peak above 80% of rating", int((per_dt["peak"] > 0.8).sum()))
        c[2].metric("Peak above 100% of rating", int((per_dt["peak"] > 1.0).sum()))
        a, b = st.columns(2)
        a.subheader("Loading band")
        a.bar_chart(per_dt["band"].value_counts())
        b.subheader("Peak loading distribution")
        bins = pd.cut(per_dt["peak"], [0, .2, .4, .6, .8, 1.0, 1.2, 10],
                      labels=["<20%", "20-40%", "40-60%", "60-80%", "80-100%", "100-120%", ">120%"])
        b.bar_chart(bins.value_counts().sort_index())
        st.subheader("Average peak loading by rating")
        st.bar_chart(per_dt.groupby("capacity")["peak"].mean())

# ---------------------------------------------------------------------------
# Business case
# ---------------------------------------------------------------------------
def irr(cfs, lo=-0.99, hi=10.0):
    def npv(r):
        return sum(cf / (1 + r) ** t for t, cf in enumerate(cfs))
    if npv(lo) * npv(hi) > 0:
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        if npv(lo) * npv(mid) <= 0:
            hi = mid
        else:
            lo = mid
    return mid


with tabs[5]:
    st.header("Business case (rough figures: edit the assumptions)")
    st.caption("Every figure below comes from the assumptions on the left. Change them to match "
               "utility data; state them in the deck and technical note.")
    a, b = st.columns([1, 2])
    with a:
        fleet = st.number_input("Transformers covered (one division)", 100, 100000, 1151)
        fail_rate = st.number_input("Failures per 100 transformers per year", 0.5, 50.0, 12.0)
        prevent = st.slider("Share of failures avoided by acting on the top of the list", 0.0, 1.0, 0.25)
        emerg = st.number_input("Emergency repair / replacement cost per failure (Rs)", 0, 2000000, 60000, 5000)
        planned = st.number_input("Planned intervention cost per avoided failure (Rs)", 0, 1000000, 15000, 1000)
        hours = st.number_input("Outage hours per failure", 0.0, 200.0, 12.0)
        kw_load = st.number_input("Average load per transformer (kW)", 0.0, 500.0, 40.0)
        tariff = st.number_input("Revenue lost per kWh not supplied (Rs)", 0.0, 20.0, 6.0)
        inspect = st.number_input("Extra inspections per year", 0, 100000, 300)
        insp_cost = st.number_input("Cost per inspection (Rs)", 0, 100000, 1500)
        mvp = st.number_input("MVP build cost, year 0 (Rs)", 0, 50000000, 600000, 50000)
        run_cost = st.number_input("Running cost per year: hosting, support (Rs)", 0, 50000000, 250000, 10000)
        fee = st.number_input("Licence fee per transformer per year (Rs), paid by DISCOM", 0, 10000, 600)
    failures = fleet * fail_rate / 100
    avoided = failures * prevent
    repair_saving = avoided * (emerg - planned)
    energy_saving = avoided * hours * kw_load * tariff
    utility_benefit = repair_saving + energy_saving
    utility_cost = inspect * insp_cost + fleet * fee
    years = [0, 1, 2, 3]
    util_cf = [0] + [utility_benefit - utility_cost] * 3
    vendor_cf = [-mvp] + [fleet * fee - run_cost] * 3
    with b:
        st.subheader("For the DISCOM (who pays)")
        c = st.columns(3)
        c[0].metric("Failures avoided / year", f"{avoided:.0f}")
        c[1].metric("Savings / year", f"Rs {utility_benefit/1e5:.1f} lakh")
        c[2].metric("Cost / year", f"Rs {utility_cost/1e5:.1f} lakh")
        st.write(f"Net benefit per year: **Rs {(utility_benefit-utility_cost)/1e5:.1f} lakh**; "
                 f"return on spend: **{(utility_benefit/utility_cost - 1)*100:.0f}%**" if utility_cost else "")
        st.subheader("For the solution provider (MVP and first three years)")
        df = pd.DataFrame({"Year": years, "Cash flow (Rs lakh)": [round(x / 1e5, 2) for x in vendor_cf]})
        df["Cumulative (Rs lakh)"] = df["Cash flow (Rs lakh)"].cumsum()
        st.dataframe(df, hide_index=True, width="stretch")
        total_in = sum(vendor_cf[1:])
        roi = (total_in - mvp) / mvp * 100 if mvp else float("nan")
        r = irr(vendor_cf)
        cum = np.cumsum(vendor_cf)
        payback = None
        for t in range(1, 4):
            if cum[t] >= 0:
                payback = t - 1 + (-cum[t - 1]) / vendor_cf[t]
                break
        c = st.columns(3)
        c[0].metric("3-year ROI", f"{roi:.0f}%")
        c[1].metric("IRR", f"{r*100:.0f}%" if r is not None else "n/a")
        c[2].metric("Payback", f"{payback:.1f} years" if payback is not None else "> 3 years")
        st.bar_chart(df.set_index("Year")[["Cash flow (Rs lakh)", "Cumulative (Rs lakh)"]])
        st.caption("MVP scope: this ranking model, the planner dashboard and CSV export to the "
                   "maintenance notification system; about 8 weeks with 2 engineers (rough).")

# ---------------------------------------------------------------------------
# About
# ---------------------------------------------------------------------------
with tabs[6]:
    st.header("How it works and responsible use")
    st.markdown("""
**Method.** For every transformer seen in the maintenance records, TransformerGuard builds features
from its history up to a cut-off date: counts of breakdown, corrective and preventive jobs (all time,
last 6 months, last 3 months), time since the last job, past repair durations, rating, recent failures
at the same substation or office, and keywords in the work notes and parts serviced (oil leaks and
topping, breather and silica gel, bushings, heating, insulation, fuses, earthing and others). The
keywords are a proxy for oil and insulation condition, because no oil or temperature readings exist.

A regularised logistic regression is trained on rolling monthly cut-offs and checked on a later
window it never saw, against a simple baseline (recent failure count). The final model ranks the
candidates for June to September 2026.

**Responsible AI.**
- Advisory only: engineers approve, change or reject every inspection in the Maintenance plan tab.
- Every ranking comes with plain-language reasons from the model's own weights.
- Masked data only; no attempt to re-identify transformers or locations; Demo mode hides IDs.
- Data and outputs stay on the utility's machine; nothing is sent to outside services.

**Limitations.** Failures are rare (few events in the test window), the maintenance IDs do not link
to the master or loading tables, and loading exists for May 2026 only.
""")