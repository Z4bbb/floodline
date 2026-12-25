# Flood report triage: roadmap

A prototype that turns flood reports in Cebuano, Tagalog or English into a ranked queue for a human coordinator. Not an emergency service.

**How to work:** work directly on `main`, no branches or pull requests. Commit and push at each significant change (group tiny edits, but not a whole milestone). A milestone is finished when its "Done when" line is true, then tag. Names in brackets, like `m1-data`, are just milestone labels.

## Core (v1.0)

### M0: Project setup (`m0-setup`)
- [x] `chore: add gitignore and env example` (ignore `.env`, databases and uploads before anything else)
- [x] `chore: add Python project and dependencies`
- [x] `docs: add README with goal and limits`
- [x] `docs: add roadmap`

Done when a fresh clone installs and no secret is tracked.

### M1: Test data (`m1-data`)
- [x] `feat: define report schema`
- [x] `docs: write urgency rules`
- [x] `test: add first 10 fictional reports with answers`
- [x] `test: add 20 more, including duplicates, pranks and vague places`

Done when 30 reports load and match the schema.

### M2: Intake (`m2-intake`)
- [x] `feat: add DeepSeek client`
- [x] `feat: extract report fields as JSON`
- [x] `feat: validate output and retry once`
- [x] `feat: send failed reports to manual review`
- [x] `test: cover intake with fake model replies`

Done when a bad model reply goes to manual review.

### M3: Priority and baseline (`m3-priority`)
- [x] `feat: add priority rules with reasons`
- [x] `test: cover priority rules`
- [x] `feat: add keyword baseline`
- [x] `feat: add evaluation script`

Done when both approaches are scored on the 30 reports.

### M4: Orchestration (`m4-graph`)
- [x] `feat: define graph state`
- [x] `refactor: move intake and priority into graph nodes`
- [x] `feat: route invalid reports to manual review`
- [x] `docs: add graph diagram`

Done when results match M3 on the same inputs (use saved model replies).

### M5: Location and duplicates (`m5-matching`)
- [x] `feat: load barangay list with source and license`
- [x] `feat: match place names to barangays`
- [x] `feat: flag ambiguous places for confirmation`
- [x] `feat: shortlist possible duplicates`
- [x] `feat: compare shortlisted duplicates with the model`
- [x] `test: cover matching and duplicates`

Done when vague places are flagged and nothing is auto-deleted.

### M6: Human approval (`m6-approval`)
- [x] `feat: store reports and decisions in SQLite`
- [x] `feat: pause for approval with interrupt`
- [x] `feat: resume on approve, edit or reject`
- [x] `test: resume after restart`

Done when a pending report survives a restart.

### M7: Dashboard (`m7-dashboard`)
- [x] `feat: show ranked queue`
- [x] `feat: add approval controls`
- [x] `feat: add map of barangays`
- [x] `feat: show reasons and processing steps`

Done when a report can go from paste to map.

### M8: Evaluation and release (`m8-release`)
- [ ] `test: expand to 150 reports with a held-out set`
- [x] `feat: report missed urgent cases, field accuracy, matching, time and cost`
- [x] `docs: add results and failure analysis`
- [ ] `docs: add setup steps and demo link`

Done when results are in the README. Tag `v1.0`.

Still open: score the held-out set and add a demo link. The M7 Streamlit dashboard was replaced by the web console in M8.5.

## Before v1.0

### M8.5: Operations console (`m85-console`)
- [x] `feat: add API and web map with real barangay shapes`
- [x] `feat: review actions and live demo mode in the web app`
- [x] `feat: add flood hazard, facility and rainfall layers`
- [x] `refactor: remove the Streamlit screen`

Done when the demo can be presented from the web app. `v1.0` is tagged after this.

## Added features (after v1.0)

### M9: Mobile app (`m9-mobile`)
- [ ] `feat: add report API with validation and rate limit`
- [ ] `feat: add mobile report form`
- [ ] `feat: make the form installable`

Done when a report from a phone appears in the queue.

### M10: Photos (`m10-photos`)
- [ ] `feat: accept photo uploads with size and type checks`
- [ ] `feat: strip photo metadata`
- [ ] `feat: show photo to coordinator`
- [ ] `feat: read photo with image input`
- [ ] `test: score photo reading separately`

Done when photo accuracy is reported. Use pictures without faces or identifiable homes.

### M11: SMS (`m11-sms`)
- [ ] `feat: add SMS webhook with authentication`
- [ ] `feat: remove sender number before logging or model calls`
- [ ] `test: cover webhook and redaction`

Done when a text from your own number appears in the queue.

### M12: Social media intake (`m12-social`)
- [ ] `feat: add mock social feed`
- [ ] `feat: filter irrelevant posts`
- [ ] `test: score filtering`

Done when mock posts use the same pipeline. No scraping.

### M13: Simulated dispatch (`m13-dispatch`)
- [ ] `feat: add fictional response teams`
- [ ] `feat: propose and simulate dispatch`
- [ ] `feat: add off switch and action log`
- [ ] `test: count wrong and missed dispatches`

Done when the simulation cannot contact anyone real.

### M14: Wrap-up (`m14-final`)
- [ ] `test: rerun full evaluation`
- [ ] `docs: update README and demo`

Tag `v2.0`.
