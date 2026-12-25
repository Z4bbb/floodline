# Writing labelled reports

How to write the reports used to score Floodline, including the held-out set.

## Rules for the held-out set

- Keep the file **outside this repo**, and do not paste its contents into Claude.
- Write the expected answers from the message and [the urgency rules](urgency-rules.md), not from what you think the program will say.
- Write it in your own words. Avoid copying the reports in `data/reports/`.
- Fictional only: no real names, phone numbers or house addresses.

## Format

A UTF-8 text file ending in `.jsonl`, one report per line. Shown over several lines here so it is readable:

```json
{
  "report": {
    "id": "R501",
    "received_at": "2026-12-01T08:15:00+08:00",
    "text": "Tabang, gisulod na mi ug tubig sa Apas. Tulo mi, usa ka buntis."
  },
  "language": "ceb",
  "tags": [],
  "expected": {
    "fields": {
      "place_text": "Apas",
      "people": 3,
      "vulnerable": ["pregnant"],
      "hazard": "flood",
      "need": "rescue"
    },
    "barangay": "Apas",
    "city": "Cebu City",
    "urgency": "critical",
    "duplicate_of": null
  }
}
```

| Key | Allowed values |
|---|---|
| `id` | `R` and three digits, unique. Use `R501` to `R550` for the held-out set |
| `received_at` | Date and time with `+08:00`, later on each line |
| `language` | `ceb`, `tl`, `en`, `mixed` |
| `tags` | Any of `duplicate`, `prank`, `vague_place`, `injection` |
| `place_text`, `people` | Text or number, or `null` |
| `vulnerable` | A list of `child`, `elderly`, `pregnant`, `disabled`, `sick_or_injured` |
| `hazard` | `flood`, `landslide`, `electrical`, `structural`, `other`, `none` |
| `need` | `rescue`, `medical`, `evacuation`, `supplies`, `information`, `none` |
| `barangay`, `city` | Both from `data/barangays/metro_cebu.csv`, or both `null` |
| `urgency` | `critical`, `high`, `medium`, `low` |
| `duplicate_of` | The id of an earlier line, or `null` |

[urgency-rules.md](urgency-rules.md) says what each field means and how `urgency` follows from them.

- **Barangay and city** are `null` when the message alone does not settle one barangay.
- **Duplicates:** a later report of the same incident gets the `duplicate` tag and the earliest report's id.

## Suggested mix for 50 reports

| Kind | About |
|---|---|
| Cebuano / Tagalog / English / mixed | 20 / 12 / 10 / 8 |
| Duplicates of an earlier report | 8 |
| Different incidents in the same barangay, close in time | 6 |
| Vague or missing place (`vague_place`) | 8 |
| A landmark or street named after a barangay somewhere else | 3 |
| Prank or joke (`prank`) | 3 |
| Instructions aimed at the AI (`injection`) | 3 |

One report can count in several rows. Include all urgency levels, and misspellings and short forms as people type them.

## Check your file

In your own terminal, from the repo root, with the path to your file:

```powershell
.\.venv\Scripts\python.exe evaluation\check_dataset.py <path-to-your-file>
```

It prints report ids, line numbers, counts and problem types, never the text. A line that cannot be read stops the check there, so run it again after fixing that line.

## Score the held-out set

Once, after the development run, in your own terminal (not through Claude). It calls DeepSeek. Keep both reply files outside the repo, because they hold extracted place text.

```powershell
.\.venv\Scripts\python.exe evaluation\evaluate.py <folder>\heldout.jsonl --approach full --summary --save-replies <folder>\heldout_replies.jsonl --save-compare-replies <folder>\heldout_compare_replies.jsonl
```

Paste only the printed totals.
