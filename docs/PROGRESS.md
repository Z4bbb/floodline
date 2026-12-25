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
