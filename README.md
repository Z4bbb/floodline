# Floodline

A prototype that turns messy flood reports in Cebuano, Tagalog or English into a ranked queue that a human coordinator approves.

> **Not for live emergencies.** Floodline is a learning project, not an emergency service. If you are in danger, contact your local emergency services.

## Goal

During floods, people ask for help in free-form messages that are hard to sort quickly. Floodline aims to extract the key details, find the barangay, flag possible duplicates and suggest a priority with reasons. A person makes the final decision.

## Planned flow

Message → intake → validate → locate → duplicate check → priority rules → coordinator approval → queue and map

AI reads the message and helps with ambiguous places and duplicates. Code handles validation and priority rules. A person approves, edits or rejects each report.

## Limits

- Fictional data only: no real names, phone numbers or addresses.
- Report text is treated as data, never as instructions to the AI.
- Nothing is dropped without a person being able to review it.
- Floodline does not contact responders. Any automatic dispatch will be a simulation with fictional teams.
- Real use would need a partner, such as a local disaster office, and a privacy review.

## Status

The triage workflow and a local dashboard are built. See the [roadmap](docs/ROADMAP.md).

## Setup

Requires Python 3.12 or newer. In Windows PowerShell:

```powershell
git clone https://github.com/Z4bbb/floodline.git
cd floodline
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
Copy-Item .env.example .env
```

Then add your DeepSeek API key to `.env`. Never commit that file.

## Run the dashboard

From the repo root, in PowerShell:

```powershell
# Optional: fill an empty database with 30 fictional reports, without calling DeepSeek
.\.venv\Scripts\python.exe evaluation\seed_demo.py

.\.venv\Scripts\python.exe -m streamlit run src\floodline\ui\app.py
```

The dashboard listens on `localhost` only and has no login. Submitting or retrying a report calls DeepSeek. The map needs internet access.
