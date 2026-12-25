# Results

Run on 2026-12-25 with `deepseek-flash`, temperature 0, one live run. All reports are fictional.

## How much to trust these numbers

- **The development reports are not an independent test.** Claude, which also helped write the rules, the prompt and the code, wrote all 100. The first 30 were used while building.
- **The other 70 were written after the code was built.** No prompt, rule or matching code changed after they were run, so they are reported on their own below.
- **The held-out set is not scored yet.** It is 50 reports written by the project owner and kept outside this repo.
- Label mistakes in the 70 new reports were corrected before any model saw them: `people` in 6, urgency fields or wording in 5 (four of them found in review), one place phrase and one tag.

## Summary

| Measure | All 100 dev | 70 new dev | 50 held out |
|---|---|---|---|
| Urgent reports ranked too low, keyword baseline | 28 of 71 | 23 of 49 | pending |
| Urgent reports ranked too low, model and rules | **1 of 71** | **1 of 49** | pending |
| Exact urgency, keyword baseline | 63/100 | 40/70 | pending |
| Exact urgency, model and rules | 96/100 | 67/70 | pending |
| Barangay correct | 91/100 | 62/70 | pending |
| Vague places flagged | 16/16 | 11/11 | pending |
| Duplicates found | 10/11 | 6/7 | pending |
| Wrongly linked as duplicates | 0 | 0 | pending |
| Sent to manual review | 0 | 0 | pending |

Urgent means `critical` or `high`.

## Extracted fields

| Field | All 100 dev | 70 new dev |
|---|---|---|
| `people` | 95/100 | 66/70 |
| `vulnerable` | 95/100 | 67/70 |
| `hazard` | 98/100 | 69/70 |
| `need` | 85/100 | 58/70 |
| `place_text`, one contains the other | 97/100 | 69/70 |
| `place_text`, exact | 56/100 | 36/70 |

## By language (all 100)

| Language | Exact urgency | Urgent ranked too low |
|---|---|---|
| Cebuano | 36/39 | 1 of 32 |
| Tagalog | 22/23 | 0 of 17 |
| English | 29/29 | 0 of 17 |
| Mixed | 9/9 | 0 of 5 |

The mixed group is too small to mean much.

## Time and cost

| Measure | Value |
|---|---|
| Model calls | 116 (100 intake, 16 duplicate comparisons) |
| Model time per report | 0.65 s |
| Tokens | 76,054 input (53,248 from cache), 3,941 output |
| Cost for 100 reports | US$0.006 off-peak, US$0.012 peak |

Prices are DeepSeek's on 2026-12-25 per million tokens, off-peak: input US$0.15, cached input US$0.003, output US$0.60; peak is double. Retries made inside the API client are not counted. The time and cost come from one run on one computer and connection.

## Failure analysis

### Urgent report ranked too low (R080)

The message asks for food and mentions a `masuso`, a breastfeeding infant. The model did not list a child, so the report was ranked `medium` instead of `high`. This is the most serious kind of error: one missed word lowered the level. A coordinator still sees the full text.

### Ranked too high (R024, R055, R091)

- R024: a remark about heavy rain was read as a flood.
- R055: a report of a fire with no firefighters was read as needing rescue.
- R091: a three-day fever with no medicine was read as `medical` instead of `supplies`.

### Barangay names that are also ordinary words (9 flagged)

No report was placed in the wrong barangay. All 9 barangay errors were reports sent for confirmation although the message does settle the place:

- Names such as Tisa, Busay, Tingub, Tinago and Yati are also common words, so the matcher asks for confirmation unless the message says "barangay" or gives the name on its own beside its city.
- Messages naming two places, such as a street called Mabolo in Tisa, are not resolved.
- "Quiot" is not listed as a short form of "Quiot Pardo".

This is cautious, but it costs a coordinator time, and it affects duplicates.

### Missed duplicate (R079)

R078 and R079 report the same emergency in Tingub. Both places were flagged, so they were never compared. In all, 25 of 100 reports were not checked for duplicates because their place was unconfirmed. Comparing again after a coordinator confirms the barangay would help.

### Field errors that did not change urgency

- **`need`:** most errors are `none` where the label says `information`, for hazard reports that ask for nothing. Neither value affects urgency, and the two are hard to tell apart.
- **`vulnerable`:** "cannot walk" or "bedridden" was often read as elderly without adding `disabled`.
- **`people`:** a few single-person or joke messages got a count where none was expected, or the reverse, and one group was counted as 7 instead of 6.

## Spot check of other kinds of posts

On 2026-12-25, 12 invented social-style posts were run through the model, location matching and rules, once each. A news item about people trapped on rooftops was ranked `critical`; an old memory of a flood, a sympathy post and a complaint about drainage were ranked `medium`. The development set does not cover such posts, and this check is not part of the figures above.

## Limits

- Only 16 comparisons ran: 10 true duplicates and 6 different incidents. Zero wrong links on 6 cases is weak evidence.
- Reports are short and clean compared with real messages during a flood.
- One model, one run. Results can change when the provider updates the model.
- A failed model request sends a report to manual review, and it cannot be retried.
- Two reports submitted at the same moment are not compared with each other.
- The urgency rules are this project's assumptions, not guidance from a disaster office.

## Reproduce without an API key

```powershell
.\.venv\Scripts\python.exe evaluation\evaluate.py data\reports\dev_01.jsonl data\reports\dev_02.jsonl data\reports\dev_03.jsonl --approach full --replay evaluation\results\m8_dev_replies.jsonl --replay-compare evaluation\results\m8_dev_compare_replies.jsonl
```

Time and cost in a replay are those recorded in the live run.
