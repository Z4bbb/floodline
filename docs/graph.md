# Triage graph

The workflow in `src/floodline/graph/`, as built in M4.

```mermaid
graph TD;
    start([start]) --> intake
    intake -. extracted .-> priority
    intake -. manual review .-> manual_review
    priority --> finish([end])
    manual_review --> finish
```

| Node | What it does | Decided by |
|---|---|---|
| `intake` | Extracts the report fields, with one retry for an invalid reply | Model, checked by code |
| `priority` | Sets the urgency level and reasons | Code rules |
| `manual_review` | Keeps the report and the failure reason, with no priority | Code |

A report in manual review is not dropped. The queue and approval step that will show it to a coordinator come in M6 and M7.

## State

| Key | Contents |
|---|---|
| `report` | The incoming message |
| `intake_result` | Status, extracted fields or failure reason, and attempts |
| `priority_result` | Level and reasons, empty for manual review |
| `raw_replies` | The model's reply strings, for comparing runs |

The model is passed in when the graph is built, so it is never part of the state.

## Tracing

LangSmith tracing variables in the shell or `.env` would upload the state, including report text. Keep them unset. Tracing must be disabled in code before any non-fictional text enters the graph (M9 form, M11 SMS).
