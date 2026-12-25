# Floodline

A prototype that turns messy flood reports in Cebuano, Tagalog or English into a ranked queue that a human coordinator reviews.

> **Not an emergency service.** Floodline does not send help or contact responders. In an emergency in the Philippines, call 911 or your local disaster office.
>
> ## Demo
>
https://github.com/user-attachments/assets/1e5c06e4-438d-44a6-a4e5-832fbf035b3c

## The problem

During a flood, pleas for help arrive as free-form messages, and someone has to read each one to find out who needs what and where. Floodline extracts those details, ranks the reports, flags possible duplicates and shows them on a map of Metro Cebu. A person makes every decision.

## How it works

Message → AI extraction → validation → barangay match → duplicate check → priority rules → coordinator decision → queue and map

| Step | Done by | What happens |
|---|---|---|
| Extraction | AI (`deepseek-flash`) | Reads place, number of people, vulnerable groups, hazard and need |
| Validation | Code | Checks the reply. An invalid one is retried once, then goes to manual review |
| Barangay match | Code | Matches the place against a barangay list. Anything unclear is flagged, not guessed |
| Duplicate check | Code shortlists, AI compares | Flags a possible duplicate. Nothing is merged or deleted |
| Priority | Fixed code rules | `critical`, `high`, `medium` or `low`, with reasons. See [urgency rules](docs/urgency-rules.md) |
| Decision | Person | Approves, edits or rejects. The original results are kept |

The AI only reads messages and compares them. It does not set the priority. A priority is a suggestion for sorting, not a confirmed emergency. See the [workflow graph](docs/graph.md).

## The console

- Ranked queue with search and filters, and the reasons and processing steps for each report
- Map with barangay shapes. Rejected reports are left off
- Current rainfall, and optional layers for modelled flood hazard, hospitals, schools and barangay or town halls
- A live demo that replays 30 fictional reports from saved model replies, in a separate database, with no API key

## Setup

Requires Python 3.12 or newer and Node 20.19+ or 22.12+. In Windows PowerShell:

```powershell
git clone https://github.com/Z4bbb/floodline.git
cd floodline
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
cd web
npm ci
npm run build
cd ..
```

## Run

```powershell
# Optional: fill an empty database with 30 fictional reports. No API key needed
.\.venv\Scripts\python.exe evaluation\seed_demo.py

.\.venv\Scripts\python.exe -m floodline.api
```

Open <http://127.0.0.1:8000>. **Start live demo** needs no key either. The map and rainfall need internet access.

To submit or retry your own reports, copy `.env.example` to `.env` and add your DeepSeek API key. Never commit that file. The text of those reports is sent to DeepSeek, so use made-up details only.

Reports are stored in `floodline.db` in the repo root. The console uses the file named by `FLOODLINE_DB` instead if that is set; give the seed script the same file with `--db`.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest
```

The tests use fake models and need no API key.

## Evaluation

On 100 fictional development reports (2026-12-25, `deepseek-flash`, one run):

| Measure | Keyword baseline | Model and rules |
|---|---|---|
| Urgent reports ranked too low | 28 of 71 | 1 of 71 |
| Exact urgency | 63/100 | 96/100 |

Model and rules also got the barangay right in 91/100 and found 10 of 11 duplicates with none wrongly linked, at under US$0.02 per 100 reports.

**These are not independent results.** The reports were written by the same AI assistant that helped build the project, are short and clean, and the first 30 were used while building. A held-out set written by the owner is kept outside the repo and **has not been scored**. They say little about performance on real messages. See [results and failure analysis](docs/results.md).

Reproduce from the saved model replies, without an API key:

```powershell
.\.venv\Scripts\python.exe evaluation\evaluate.py data\reports\dev_01.jsonl data\reports\dev_02.jsonl data\reports\dev_03.jsonl --approach full --replay evaluation\results\m8_dev_replies.jsonl --replay-compare evaluation\results\m8_dev_compare_replies.jsonl
```

## Known limitations

**Judgement**

- A news story, old memory or sympathy post can be ranked as if it were a current report. In an informal check of 12 invented posts, a news item about people on rooftops came out `critical`.
- A flood with a child or elderly person but no stated request is only `medium`.
- Water depth and number of people do not affect the priority.
- The urgency rules are this project's assumptions, not guidance from a disaster office.
- Sitios and landmarks usually cannot be placed.

**Workflow**

- A decision cannot be changed, and there is no "being handled" or "resolved" status.
- A report keeps no source or contact, so there is no way to follow up.
- A report whose model call fails goes to manual review and cannot be retried.
- At most 999 reports per database.
- Reports are processed one at a time, so a slow model call also delays decisions.

**Access and privacy**

- Runs on one computer, with no login. It is designed for a desktop screen, not a phone.
- Phone numbers and names are **not** removed before storage or model calls. Use fictional data only.
- Real use would need a partner such as a local disaster office, a privacy review and independent testing.

## Built with

Python, LangGraph, Pydantic, SQLite, FastAPI, React, TypeScript, Tailwind and MapLibre.

## Data credits

- Barangay boundaries: OCHA Philippines, PSA and NAMRIA, CC BY 3.0 IGO. [Details](data/barangays/SOURCE.md)
- Flood hazard: Project NOAH, ODbL. Places: © OpenStreetMap contributors, ODbL. [Details](data/layers/SOURCE.md)
- Basemap: OpenFreeMap, © OpenMapTiles, © OpenStreetMap contributors
- Rainfall: Open-Meteo.com, CC BY 4.0, free for non-commercial use

[Roadmap](docs/ROADMAP.md) · [Progress log](docs/PROGRESS.md)
