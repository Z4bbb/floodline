# Triage graph

The workflow in `src/floodline/graph/`, in v1.0.

```mermaid
graph TD;
    start([start]) --> intake
    intake -. extracted .-> locate
    intake -. manual review .-> manual_review
    locate --> duplicates
    duplicates --> priority
    priority --> approval
    manual_review --> approval
    approval --> finish([end])
```

| Node | What it does | Decided by |
|---|---|---|
| `intake` | Extracts the report fields, with one retry for an invalid reply | Model, checked by code |
| `locate` | Matches the place text to a barangay, or flags it for confirmation | Code |
| `duplicates` | Compares earlier reports from the same barangay and links a possible duplicate | Code shortlists, model compares |
| `priority` | Sets the urgency level and reasons | Code rules |
| `manual_review` | Keeps the report and the failure reason, with no priority | Code |
| `approval` | Pauses until a coordinator approves, edits or rejects | Person |

A duplicate is only a link. Nothing is deleted, merged or re-ranked. A report in manual review is not dropped. The web console (`web/`, served by `src/floodline/api/`) shows both to a coordinator.

The `approval` node exists only when the graph has a checkpointer. Evaluation builds it without one, so its runs end after `priority` or `manual_review`.

## State

| Key | Contents |
|---|---|
| `report` | The incoming message |
| `intake_result` | Status, extracted fields or failure reason, and attempts |
| `location_result` | Match status and candidate barangays |
| `duplicate_result` | Linked report id, if any, and whether the check completed |
| `priority_result` | Level and reasons, empty for manual review |
| `raw_replies` | The model's intake reply strings, for comparing runs |
| `decision` | The coordinator's decision |

The models and the earlier reports are passed in when the graph is built, so they are never part of the state.

## Approval and storage

`graph/review.py` offers `submit`, `retry`, `pending` and `decide`. A report is stored before the model runs, so a failed or interrupted run still leaves it pending; `retry` runs it again. A paused report is checkpointed under its report id in the same SQLite file that stores reports and decisions, so it survives a restart. Only the project's own types can be loaded from a checkpoint.

A decision never overwrites the AI and rule results. Rejected reports are kept.

## Tracing

`ReviewService` turns LangSmith tracing off for every graph run, whatever the environment or `.env` says, so report text is not uploaded. Graphs built directly with `build_graph`, as `evaluation/evaluate.py` does, are not covered: run those only on fictional data, with the tracing variables unset. Any code that runs the graph on real text must go through `ReviewService`.
