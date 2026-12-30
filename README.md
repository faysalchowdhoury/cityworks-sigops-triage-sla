# cityworks-sigops-triage-sla

Rule-first triage of public 311 traffic-signal and streetlight reports: deduplicate, force hazards to P1, log every decision, export a 5-day SigOps log.

**Author:** Faysal Chowdhoury, Ph.D., Civil & Smart Infrastructure Engineering

![Triage funnel and closure time by priority](assets/hero_triage_sla_funnel.png)

> Independent portfolio project built only on public open data. It contains **no private agency Cityworks dumps, no confidential contractor records and no PII**. It is not affiliated with or endorsed by Trimble Cityworks, GDOT, NYC DOT or the City of Chicago.

## 1. Operational value proposition

A signal shop's intake queue mixes repeat calls, hazards and routine work. On one quarter of NYC reports (1 Jul to 30 Sep 2026):

| Result | Value |
|---|---|
| Public reports | 25,238 |
| Tickets after deduplication | 21,265 (3,973 reports merged, 15.7%) |
| Tickets raised in priority by a later report | 216 |
| P1 Immediate / P2 Urgent / P3 Routine tickets | 7,989 / 3,887 / 9,389 |
| Median 311 closure time, P1 / P2 / P3 | 2.3 h / 16.8 h / 239.4 h |
| Mean 311 closure time, P1 / P2 / P3 | 68.7 h / 125.8 h / 488.4 h |
| Signal tickets in the 14–18 Sep log | 561 (283 are P1) |

Closure time is when the 311 record was closed. It is not a verified field repair, and no contractual SLA target is published in the data, so this project reports durations and **does not claim SLA compliance**. Means and medians cover closed records only (165 P1, 87 P2 and 1,511 P3 tickets were still open at download), so the P3 figures in particular are understated.

### Closure curves

![Share of tickets closed by age](assets/fig2_closure_curves.png)

P3 closures jump sharply near 240 hours (10 days), which is also where the P3 median sits. This looks like a scheduled or batch closure step, though the public data does not say. Read P3 durations as record-closing behaviour more than repair speed.

Exportable tables (CSV and LaTeX) are in [`results/tables/`](results/tables/).

## 2. Public data provenance and SHA-256 audit

| Snapshot | Source | Rows | Use |
|---|---|---|---|
| `data/raw/nyc_311_signal_streetlight.csv` | [NYC 311, erm2-nwe9](https://data.cityofnewyork.us/d/erm2-nwe9) | 25,238 | Triage, figure, export |
| `data/raw/chicago_311_signal_streetlight.csv` | [Chicago 311, v6vf-nfxy](https://data.cityofchicago.org/d/v6vf-nfxy) | 19,481 | Deduplication check |

[`data/MANIFEST.json`](data/MANIFEST.json) records each exact query URL, download time, column list, row count and SHA-256. The evaluation and figure scripts refuse to run if a file no longer matches.

The committed CSVs are the frozen snapshot. The portals revise records, so `--force` may produce different rows and hashes, and every number here would then need to be regenerated.

**PII:** the query requests only listed columns. Requester fields, house-number addresses and free-text notes are never downloaded. Location is limited to intersection names and coordinates.

## 3. Deduplication and safety-override logic

**Deduplication** ([`src/dedup.py`](src/dedup.py)). A report joins a ticket if it is the same asset family, within 30 m of the ticket's first report (or the same named intersection when coordinates are missing), within 72 h of that report, and the ticket was not already closed. A ticket takes the highest priority of any member, so merging never lowers a hazard.

**Check against real labels.** Chicago publishes its own `duplicate` flag. On September 2026 reports the same algorithm reaches precision 0.72, recall 0.73 and F1 0.73, and 87% of correct hits name the same parent. So about one merge in four is not a duplicate by Chicago's definition: review merged tickets before cancelling a dispatch. The 30 m / 72 h default was set in advance. A 336 h window scores higher on July–August (F1 0.71 against 0.65) but not on September (0.72 against 0.73). The full sweep is in [`results/dedup_validation.json`](results/dedup_validation.json). NYC has no such flag, so accuracy on NYC is **not measured**.

![Precision and recall across deduplication settings](assets/fig3_dedup_sweep.png)

**P1 overrides** ([`src/rules.py`](src/rules.py)), applied before and independently of any model:

| Rule | Triggers on | NYC reports |
|---|---|---|
| `CONTROLLER_FLASH_STUCK_POSSIBLE` | Controller or conflict monitor, sequence fault, vehicle signal operating improperly | 6,777 |
| `DARK_SIGNAL` | All out | 1,809 |
| `STRUCTURE_DOWN_OR_HANGING` | Down, hanging, leaning, knocked down, lamppost missing | 1,187 |
| `ELECTRICAL_EXPOSURE` | Exposed wire, base door or cover | 382 |
| `RIGHT_OF_WAY_INDICATION` | Vehicle signal head turned or missing | 261 |
| `POSSIBLE_SIGNAL_INDICATION` | "Traffic Signal Light" filed under street lights | 183 |
| `FLASHING`, `TEXT_*` | Flashing hazard descriptor; hazard words in an API `description` | 0 in this snapshot |

![Reports by triage rule](assets/fig4_rule_counts.png)

The first rule is the large one. The public fields do not say whether a controller fault is flash, stuck recall or a minor timing complaint, so all are P1. This inflates the P1 queue on purpose. An agency with richer intake codes should narrow it.

**What "zero missed P1" means.** All 10,599 rule-matched reports sit in P1 tickets. That is a software invariant, tested in CI. It is **not** a measured field false-negative rate, because no public ground truth for hazard severity exists.

**Optional ML baselines** ([`src/ml_baseline.py`](src/ml_baseline.py), trained July–August, scored September):

| Question | Result |
|---|---|
| Order P2/P3 by risk of slower-than-median closure | ROC AUC 0.92, against 0.87 for "P2 before P3" alone |
| Same, inside P3 only | ROC AUC 0.64 |
| Let a model without descriptor fields decide P1 | Misses 355 of 2,802 rule-P1 reports (recall 0.87) |

The model adds little inside the routine class and must never own the P1 decision. It predicts closure speed, which reflects agency practice, not how urgent a defect is.

## 4. Quickstart (Python 3.12 and FastAPI)

```bash
git clone https://github.com/faysalchowdhoury/cityworks-sigops-triage-sla
cd cityworks-sigops-triage-sla
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python scripts/fetch_public_311.py     # verify SHA-256 (--force to re-download)
pytest -q
python scripts/validate_dedup.py       # Chicago duplicate-flag check
python scripts/evaluate.py             # metrics, audit log, 5-day export
python scripts/generate_hero_figure.py
python scripts/generate_figures_tables.py   # figures 2-4 and tables
uvicorn src.api:app                    # docs at http://127.0.0.1:8000/docs
```

```bash
curl -X POST http://127.0.0.1:8000/tickets -H "Content-Type: application/json" -d '{
  "unique_key": "demo-1", "created_date": "2026-09-14T08:00:00",
  "complaint_type": "Traffic Signal Condition",
  "descriptor": "Controller", "descriptor_2": "Allout"}'
curl http://127.0.0.1:8000/audit
curl http://127.0.0.1:8000/audit/verify
```

(`demo-1` is a hand-typed request example, not part of any dataset or result.)

**Audit log.** Each entry stores the inputs, rule, priorities and the previous entry's SHA-256. Edits, reordering and interior deletions break the chain. It is *tamper-evident, not immutable*: whoever can write the file can rebuild it, and cutting off the newest entries is only visible if the head hash was saved elsewhere (`results/metrics.json` does this for the batch run). Production use needs write-once storage.

The API is a demonstration: no authentication, one process, and open ticket clusters are not restored after a restart.

## 5. 5-day GDOT-style log export schema

`python -m src.export_gdot_log --start 2026-09-14` writes CSV and JSON to [`results/`](results/). This is an **unofficial template**, not a GDOT or Cityworks specification.

| Column | Meaning |
|---|---|
| `ticket_id` | First report's 311 key |
| `report_date`, `reported_at` | Intake date and time (local) |
| `asset_family`, `location`, `borough` | Asset and intersection (blank if not published) |
| `priority`, `rule_id` | Triage result and the rule behind it |
| `descriptor`, `descriptor_2` | First report's 311 codes |
| `linked_reports` | Reports merged into the ticket |
| `closeout_at`, `closure_hours`, `status` | From the first report's 311 record |
| `local_adjustment_action`, `adjusted_by`, `adjustment_timestamp`, `field_notes` | **Blank by design.** Public data has no field-adjustment record; a technician fills these in |

## 6. Failure modes and reviewer audit notes

- **Ambiguous codes and text.** A hazard filed as "Street Light Out" or a single lamp "Out" stays below P1. Keyword rules miss paraphrases ("signal is dead") and ignore negation ("not flashing" still routes P1). False negatives of this kind are unmeasured.
- **Geocoding drift.** Reports at large intersections or mid-block can exceed 30 m and stay separate; neighbouring poles can merge. About 6% of NYC rows lack coordinates and fall back to intersection names, or are not deduplicated.
- **Over-merging.** One ticket can hide two different defects at one corner. All report ids stay in the audit log.
- **Reporting lag.** `created_date` is when someone reported, not when the equipment failed. Unreported outages are invisible.
- **Closure semantics.** A closed record can mean fixed, referred, duplicate or not found. NYC's public resolution text does not say which.
- **One quarter, one city.** July to September only. Storm season, winter and other agencies' codes are untested.
- **Not for live dispatch** without agency rule review, field validation, authentication and durable storage.

## 7. License

[MIT](LICENSE) for the code. The records under `data/raw/` remain subject to their portals' terms of use.
