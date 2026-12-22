# TransformerGuard: distribution transformer failure-risk ranking

Odisha Energy Innovation Hackathon 2027, Problem 4: Predictive Maintenance of Distribution Transformers.

TransformerGuard ranks distribution transformers by their risk of a breakdown or corrective job in the
coming months, explains each ranking in plain words, and turns it into a maintenance plan that engineers
approve or change. It runs on an ordinary laptop (CPU only, no GPU).

## What it does
1. **Learns from maintenance history.** For each transformer it builds features from its maintenance
   notifications: breakdown, corrective and preventive job counts (all time, last 6 and 3 months), time
   since the last job, repair durations, rating, recent failures at the same substation/office, and
   keywords in work notes and parts serviced (oil leaks/topping, breather/silica gel, bushings, heating,
   insulation, fuses, earthing, lightning and others) as a proxy for oil and insulation condition.
2. **Validates honestly.** Rolling back-test on four 2-month windows (Jan–Feb, Feb–Mar, Mar–Apr, Apr–May 2026), each scored by models trained only on earlier data,
   compared with a baseline (rank by number of breakdown/corrective jobs in
   the last 6 months) and with blends of the two. The scorer with the best average precision is used.
3. **Ranks the 329 candidates** for 1 Jun–30 Sep 2026 with a risk score, band (High/Medium/Low), top three
   reasons and a suggested check.
4. **Planner dashboard** (Streamlit): ranking, reasons, maintenance plan with approve/override, validation
   results, fleet loading view (May 2026), and a business-case calculator (cash flow, ROI, IRR, payback).

## Requirements
- Python 3.11 or later (tested on 3.13), Windows, macOS or Linux; about 1 GB RAM; no GPU.
- Packages with minimum versions in `requirements.txt` (pandas, pyarrow, numpy, scikit-learn, streamlit, joblib).

## Install
```
git clone <this repository>
cd dt-risk
python -m pip install -r requirements.txt
```
(On Windows, `py` can be used in place of `python`.)

## Data
The challenge data is **not** in this repository and must never be added to it. Put the organisers'
`statement_4` folder anywhere outside the repository, for example `E:\data\statement_4`, with this layout:
```
statement_4/
  reference/dt_master.parquet
  reference/dt_peak_loading_2026_05.parquet
  train/maintenance_notifications.parquet
  val/maintenance_notifications.parquet
  test/prediction_candidates.parquet
```

## Reproduce the results (technical note figures)
```
python src/pipeline.py --data <path to statement_4>
```
This prints the data summary, validation results against the baseline and the final model weights, and
writes to `outputs/` (git-ignored, because it is derived from the challenge data):
- `outputs/metrics.json`: every figure quoted in the technical note
- `outputs/ranked_candidates.csv`: the 329 candidates with rank, risk score, band, reasons and action
- `outputs/model.joblib`: the trained model

The run is deterministic (fixed random seed) and takes under a minute on a laptop.

### Running on the hidden test set
`src/pipeline.py` ranks whatever transformers are listed in `test/prediction_candidates.parquet`, using
only notifications dated before `window_start`. To score another set of candidates, replace that file and
run the same command; predictions are in `outputs/ranked_candidates.csv` (`dt_maint_id`, `risk_score`, `rank`).

## Run the dashboard
```
python -m streamlit run app/app.py
```
On Windows you can double-click `run_app.bat`. In the sidebar, set the data folder and click
**Train model and rank transformers**. Keep **Demo mode** on when recording or sharing the screen: it hides
transformer IDs and location names.

## Repository layout
```
src/pipeline.py   features, baseline, models, validation, ranking (reproduction script)
app/app.py        Streamlit planner dashboard
outputs/          generated files (git-ignored)
requirements.txt  packages and versions
LICENSE           licence
```

## Limitations
- Failures are rare: the README of the dataset notes only 21 breakdown/corrective jobs on 14 candidate
  transformers in the hidden window, so any score rests on few events.
- Maintenance IDs use a different code system from the DT master and loading table, so loading cannot be
  linked to individual transformers; it is shown at fleet level only.
- No oil, temperature or outage records exist; work-note keywords are a proxy and are reported as such.

## Responsible use
- Advisory only: every inspection is approved or changed by an engineer in the Maintenance plan tab.
- Plain-language reasons for every ranking, taken from the model's own weights.
- Masked data only; no attempt to re-identify transformers, consumers or locations.
- Data and outputs stay on the user's machine; nothing is sent to external services.

## Third-party components and licences
| Component | Use | Licence |
|---|---|---|
| pandas | data handling | BSD-3-Clause |
| NumPy | numerics | BSD-3-Clause |
| PyArrow | reading Parquet | Apache-2.0 |
| scikit-learn | models and metrics | BSD-3-Clause |
| Streamlit | dashboard | Apache-2.0 |
| joblib | saving the model | BSD-3-Clause |

No pre-trained models or outside datasets are used.

## AI tools declaration
Claude (Anthropic) was used to help write and test code and documentation. It was given only the dataset
column names and documentation, never the challenge data. The team reviewed, ran and is responsible for
all code and results.
