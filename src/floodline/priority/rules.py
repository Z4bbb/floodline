"""Priority rules: the urgency level of a report, with the reasons for it.

This is the table in "Levels" in docs/urgency-rules.md. Keep the two in step.
Reasons are built only from field values, never from report text.
"""

from dataclasses import dataclass

from floodline.schemas.report import ExtractedFields, Hazard, Need, Urgency


@dataclass(frozen=True)
class Priority:
    """An urgency level and why the report got it."""

    level: Urgency
    reasons: list[str]


def prioritize(fields: ExtractedFields) -> Priority:
    """Return the first level with a matching condition, checking from the top.

    The reasons name every condition that matched at that level.
    """
    need = fields.need
    hazard = fields.hazard
    vulnerable = bool(fields.vulnerable)
    groups = ", ".join(sorted(group.value for group in fields.vulnerable))
    with_vulnerable = f"need is {need.value} and someone is vulnerable ({groups})"

    levels = (
        (
            Urgency.CRITICAL,
            (
                (need in (Need.RESCUE, Need.MEDICAL), f"need is {need.value}"),
                (need == Need.EVACUATION and vulnerable, with_vulnerable),
            ),
        ),
        (
            Urgency.HIGH,
            (
                (need == Need.EVACUATION, f"need is {need.value}"),
                (
                    hazard in (Hazard.LANDSLIDE, Hazard.ELECTRICAL, Hazard.STRUCTURAL),
                    f"hazard is {hazard.value}",
                ),
                (need == Need.SUPPLIES and vulnerable, with_vulnerable),
            ),
        ),
        (
            Urgency.MEDIUM,
            (
                (need == Need.SUPPLIES, f"need is {need.value}"),
                (hazard == Hazard.FLOOD, f"hazard is {hazard.value}"),
            ),
        ),
    )
    for level, conditions in levels:
        reasons = [reason for matched, reason in conditions if matched]
        if reasons:
            return Priority(level, reasons)
    return Priority(Urgency.LOW, ["no critical, high or medium condition matched"])
