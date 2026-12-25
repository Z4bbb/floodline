# Triage graph

The workflow in `src/floodline/graph/`, as built up to M5.

```mermaid
graph TD;
    start([start]) --> intake
    intake -. extracted .-> locate
    intake -. manual review .-> manual_review
    locate --> duplicates
    duplicates --> priority
    priority --> finish([end])
    manual_review --> finish
```

| Node | What it does | Decided by |
|---|---|---|
| `intake` | Extracts the report fields, with one retry for an invalid reply | Model, checked by code |
| `locate` | Matches the place text to a barangay, or flags it for confirmation | Code |
| `duplicates` | Compares earlier reports from the same barangay and links a possible duplicate | Code shortlists, model compares |
| `priority` | Sets the urgency level and reasons | Code rules |
| `manual_review` | Keeps the report and the failure reason, with no priority | Code |

A duplicate is only a link. Nothing is deleted, merged or re-ranked. A report in manual review is not dropped. The queue and approval step that will show both to a coordinator come in M6 and M7.

## State

| Key | Contents |
|---|---|
| `report` | The incoming message |
| `intake_result` | Status, extracted fields or failure reason, and attempts |
| `location_result` | Match status and candidate barangays |
| `duplicate_result` | Linked report id, if any, and whether the check completed |
| `priority_result` | Level and reasons, empty for manual review |
| `raw_replies` | The model's intake reply strings, for comparing runs |

The models and the earlier reports are passed in when the graph is built, so they are never part of the state.

## Tracing

LangSmith tracing variables in the shell or `.env` would upload the state, including report text. Keep them unset. Tracing must be disabled in code before any non-fictional text enters the graph (M9 form, M11 SMS).
