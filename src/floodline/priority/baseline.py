"""Keyword baseline: a priority straight from the report text, without a model.

It is the comparison point for the model approach, so it stays simple: no
negation handling and no context. The lists come from general knowledge of
Cebuano, Tagalog and English and the definitions in docs/urgency-rules.md.
Do not tune them to the labelled reports.

As in the urgency rules, mentioning a vulnerable person raises an evacuation
report to critical and a supplies report to high.
"""

import re

from floodline.priority.rules import Priority
from floodline.schemas.report import Urgency

# Rescue or medical attention
CRITICAL_WORDS = (
    # English
    "rescue", "help", "sos", "trapped", "stranded", "drowning", "on the roof",
    "cannot get out", "can't get out", "injured", "bleeding", "unconscious",
    "not breathing", "heart attack", "ambulance", "in labor",
    # Tagalog
    "saklolo", "tulong", "tulungan", "sagipin", "naipit", "nalulunod",
    "nasa bubong", "hindi makalabas", "di makalabas", "sugatan", "nasugatan",
    "nagdurugo", "nahimatay", "hindi makahinga", "manganganak",
    # Cebuano
    "tabang", "tabangi", "luwas", "luwasa", "natanggong", "nalumos",
    "sa atop", "dili makagawas", "di makagawas", "samdan", "nasamdan",
    "nagdugo", "nakuyapan", "dili makaginhawa", "manganak",
)  # fmt: skip

EVACUATION_WORDS = (
    # English
    "evacuate", "evacuation", "evacuating",
    # Tagalog
    "lumikas", "ilikas", "paglikas", "makalikas",
    # Cebuano
    "bakwit", "mobakwit", "magbakwit", "ibakwit",
)  # fmt: skip

# Landslide, electrical or structural danger
DANGER_WORDS = (
    # English
    "landslide", "mudslide", "live wire", "live wires", "power line",
    "power lines", "sparking", "electrocuted", "collapse", "collapsed",
    "collapsing",
    # Tagalog
    "pagguho", "gumuho", "gumuguho", "kable ng kuryente", "linya ng kuryente",
    "nakuryente", "nagiba", "bumagsak",
    # Cebuano
    "dahili", "nagdahili", "kable sa kuryente", "linya sa kuryente", "nahugno",
    "natumpag", "naguba",
)  # fmt: skip

SUPPLIES_WORDS = (
    # English
    "food", "water", "medicine", "relief goods", "supplies", "blankets",
    # Tagalog
    "pagkain", "tubig", "gamot", "bigas", "ayuda",
    # Cebuano
    "pagkaon", "tambal", "bugas", "hinabang",
)  # fmt: skip

FLOOD_WORDS = (
    # English
    "flood", "floods", "flooded", "flooding",
    # Tagalog
    "baha", "binaha", "bumabaha",
    # Cebuano
    "nagbaha", "gibaha", "lunop",
)  # fmt: skip

# Child, elderly, pregnant, disabled, sick or injured
VULNERABLE_WORDS = (
    # English
    "child", "children", "kid", "kids", "baby", "infant", "elderly", "senior",
    "old man", "old woman", "pregnant", "disabled", "pwd", "wheelchair",
    "bedridden", "paralyzed", "sick", "ill", "fever", "injured",
    # Tagalog
    "bata", "batang", "sanggol", "matanda", "matandang", "matatanda", "lolo",
    "lola", "buntis", "may kapansanan", "lumpo", "may sakit", "lagnat",
    "nilalagnat", "sugatan", "nasugatan",
    # Cebuano
    "puya", "masuso", "tigulang", "mabdos", "piang", "nagsakit", "hilanat",
    "gihilantan", "samdan", "nasamdan",
)  # fmt: skip


def _patterns(keywords: tuple[str, ...]) -> list[tuple[str, re.Pattern[str]]]:
    """Pair each keyword with a case-insensitive whole-word pattern."""
    patterns = []
    for keyword in keywords:
        words = r"\s+".join(re.escape(word) for word in keyword.split())
        pattern = re.compile(rf"(?<!\w){words}(?!\w)", re.IGNORECASE)
        patterns.append((keyword, pattern))
    return patterns


_CRITICAL = _patterns(CRITICAL_WORDS)
_EVACUATION = _patterns(EVACUATION_WORDS)
_DANGER = _patterns(DANGER_WORDS)
_SUPPLIES = _patterns(SUPPLIES_WORDS)
_FLOOD = _patterns(FLOOD_WORDS)
_VULNERABLE = _patterns(VULNERABLE_WORDS)


def _found(text: str, patterns: list[tuple[str, re.Pattern[str]]]) -> list[str]:
    return [keyword for keyword, pattern in patterns if pattern.search(text)]


def baseline_priority(text: str) -> Priority:
    """Return the highest level the keywords in the text call for, or low.

    The reasons name the listed keywords that matched at that level.
    """
    text = text.replace("\u2019", "'")  # phones often type a curly apostrophe
    evacuation = _found(text, _EVACUATION)
    supplies = _found(text, _SUPPLIES)
    vulnerable = _found(text, _VULNERABLE)

    critical = _found(text, _CRITICAL)
    if evacuation and vulnerable:
        critical += evacuation + vulnerable
    high = evacuation + _found(text, _DANGER)
    if supplies and vulnerable:
        high += supplies + vulnerable
    medium = supplies + _found(text, _FLOOD)

    for level, keywords in (
        (Urgency.CRITICAL, critical),
        (Urgency.HIGH, high),
        (Urgency.MEDIUM, medium),
    ):
        if keywords:
            # A word can be in two lists, so drop repeats and keep the order
            unique = dict.fromkeys(keywords)
            return Priority(level, [f'matched keyword "{word}"' for word in unique])
    return Priority(Urgency.LOW, ["no keyword matched"])
