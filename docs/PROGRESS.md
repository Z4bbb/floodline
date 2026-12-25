# Progress log

One dated entry per finished milestone: what was done, what is next, any problems. Task checkboxes are in [ROADMAP.md](ROADMAP.md).

## 2026-12-25: M0 project setup

- **Done:** set up the public GitHub repo, Python project, README, roadmap and `CLAUDE.md`. A fresh clone installs and no secret is tracked.
- **Next:** M1 test data.
- **Problems:** one push was rejected because a pull request had been merged on GitHub; fixed with a rebase. Now working directly on `main`.

## 2026-12-25: M1 test data

- **Done:** report schema, urgency rules, 30 fictional reports with expected answers, and tests (218 passed). Tagged `m1-data`.
- **Next:** M2 intake with JSON checking.
- **Problems:** review found inconsistent labels and two schema gaps, fixed before committing. Barangay names still need checking against an official list in M5.

## 2026-12-25: M2 intake

- **Done:** DeepSeek client, field extraction as JSON, one retry, then manual review, and tests with fake replies (398 passed). Tagged `m2-intake`.
- **Next:** M3 priority rules and keyword baseline.
- **Problems:** testing and review found malformed server replies that could crash intake, repeated JSON keys that could lower urgency, and a prompt that borrowed from the test reports; all fixed before committing. One real call on report R001 matched all five expected fields; accuracy on the rest is not measured yet.

## 2026-12-25: M3 priority and baseline

- **Done:** priority rules with reasons, keyword baseline, evaluation script with saved replies, and tests (881 passed). On the 30 development reports, urgent reports ranked too low: baseline 5 of 22, model and rules 0 of 22. Exact urgency: 23/30 and 29/30. Replies are in `evaluation/results/m3_replies.jsonl`. Tagged `m3-priority`.
- **Next:** M4 graph orchestration.
- **Problems:** review found that urgent reports in manual review were hidden from the headline measure; fixed before the run. The scores are on development reports that were written alongside the rules and prompt, so they are probably optimistic.

## 2026-12-25: M4 orchestration

- **Done:** graph state, intake, priority and manual review nodes, routing, graph diagram and tests (933 passed). Replaying the saved M3 replies through the graph gives the same scores. Tagged `m4-graph`.
- **Next:** M5 barangay and duplicate matching.
- **Problems:** none blocking. LangSmith tracing would upload report text if its variables were set; it must be disabled in code before any real text enters the graph.

## 2026-12-25: M5 barangay and duplicate matching

- **Done:** Metro Cebu barangay list from OCHA/HDX, place matching with confirmation flags, duplicate shortlist and model comparison, and tests (1398 passed). On the 30 development reports: barangay correct 29/30, vague places flagged 5/5, duplicates found 4/4 with none wrongly linked. Tagged `m5-matching`.
- **Next:** M6 human approval.
- **Problems:** review found vague places that matched a barangay with no flag; fixed before the live run. The model was only given pairs that really were duplicates, so M8 needs non-duplicate pairs from the same barangay. A landmark named after a barangay can still match. The source file has no coordinates, which M7's map needs.

## 2026-12-25: M6 human approval

- **Done:** decision schema, SQLite storage, approval interrupt, resume on approve, edit or reject, and tests including a restart across two processes (1537 passed). Tagged `m6-approval`.
- **Next:** M7 dashboard and map.
- **Problems:** review found that a crash during processing could leave a report out of the queue, plus gaps in duplicate links and in saving decisions; fixed before committing. Two reports submitted at the same moment are not compared (fix before M9). The dashboard should show unprocessed reports prominently.

## 2026-12-25: M7 dashboard

- **Done:** barangay centres, Streamlit dashboard (ranked queue, approve, edit and reject, map, reasons and steps, paste box), demo data script and tracing off in the review service (1672 passed). Tagged `m7-dashboard`.
- **Next:** M8 evaluation and release.
- **Problems:** review found that the map's scripts could reach the app and that a repeated report text could be lost; fixed before committing. Still open: a failed model request goes to manual review and can't be retried; the demo script is not all-or-nothing; two reports submitted at the same moment are not compared (fix before M9).

## 2026-12-25: M8.5 operations console and release cleanup

- **Done:** web console (FastAPI and React) with real barangay shapes, review actions, live demo, hazard, facility and rainfall layers; Streamlit screen removed; approved reports stay on the map; README rewritten (2057 passed).
- **Next:** M8: score the held-out set, add a demo link, tag `v1.0`.
- **Problems:** review found that a stale browser tab could decide a report in the wrong database; fixed. Known limitations are listed in the README.
