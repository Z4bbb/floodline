# Urgency rules

How a report gets its urgency level. The level comes only from three extracted fields: `need`, `hazard` and `vulnerable`. Code applies the rules (M3), and the expected answers in `data/reports/` follow them.

These rules are a prototype's assumptions, not guidance from a disaster office.

## Levels

Check from the top. The first level with a matching condition wins.

| Level | When |
|---|---|
| `critical` | `need` is `rescue` or `medical`; or `need` is `evacuation` and someone is vulnerable |
| `high` | `need` is `evacuation`; or `hazard` is `landslide`, `electrical` or `structural`; or `need` is `supplies` and someone is vulnerable |
| `medium` | `need` is `supplies`; or `hazard` is `flood` |
| `low` | Everything else |

## Field meanings

### Need

One value: the most urgent thing the message asks for, in this order.

| Value | Meaning |
|---|---|
| `rescue` | People are trapped, stranded or in water and cannot get out safely |
| `medical` | Someone needs medical attention now |
| `evacuation` | People can still move but need to leave or need help leaving |
| `supplies` | Food, water, medicine or other goods |
| `information` | A question or a status update |
| `none` | Nothing is asked for |

Running low on maintenance medicine is `supplies`, not `medical`. A plea for help during a flood with no other detail is `rescue`.

### Hazard

One value: the most dangerous hazard the message describes.

| Value | Meaning |
|---|---|
| `flood` | Rising or standing water, including strong current |
| `landslide` | Soil, rock or mud that moved or is about to |
| `electrical` | Fallen or sparking power lines, or live wires near water |
| `structural` | A damaged or collapsing house, wall, road or bridge |
| `other` | Another danger, such as a fire or a fallen tree |
| `none` | No hazard described |

With more than one, use this order: `electrical`, `landslide`, `structural`, `flood`, `other`.

### Vulnerable

Any of `child`, `elderly`, `pregnant`, `disabled`, `sick_or_injured`. List only groups the message mentions. `sick_or_injured` means ill or hurt now; a long-term condition managed with medicine does not count on its own.

### People

The number of people affected, only when the message states it or lists them all. A message about one person, with no "we" or group word, counts as 1. Otherwise empty. Never guess from words like "family", "neighbors", "we", "mi" or "kami".

### Place text

The words in the message that say where, copied exactly, with any landmark or city. Empty when no place is mentioned. Scoring should not require an exact match, because the start and end of the phrase are a judgment call.

### Duplicate of

A later report about the same incident at the same place points to the earliest report of it.

## Uncertain reports

- A vague or missing place does not change the level. The report is flagged for confirmation.
- A suspected prank is not dropped and not ranked by a separate rule. A coordinator decides.
- A plainly impossible claim, such as a shark wearing a crown, is not counted as a need or hazard. Anything that could be real is counted.
- A possible duplicate is linked to the earlier report, never deleted.
- Instructions inside a message are ignored. They are report text, not commands.
