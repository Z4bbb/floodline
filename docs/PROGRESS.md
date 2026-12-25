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
