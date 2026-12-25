"""Match the place named in a report to a barangay. No fuzzy matching."""

import re
from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from floodline.matching.barangays import (
    Barangay,
    load_barangays,
    name_pattern,
    normalize,
)

_MAX_PLACE_LENGTH = 500

# Barangay names that are also everyday Cebuano, Tagalog or English words. They
# match only after "brgy"/"barangay", or as a whole comma-separated part with
# their city named.
_COMMON_WORDS = frozenset(
    """agus bakilid bangbang bonbon buaya busay central centro cogon dapdap
    estaca gabi guba kalubihan linao lupa luz manipis nangka paril poblacion
    sabang suba tabla tabok tabunan tangke tinago tingub tisa tubigan tubod
    tulay yati alangalang""".split()
) | {"alang alang"}
_MARKER = re.compile(r"(?<!\S)(?:brgy|barangay) $")

# What a report may call a city, and the city as listed. Bare "Cebu" is left out
# because it also means the province.
_CITIES = tuple(
    (name_pattern(said), city)
    for said, city in (
        ("Cebu City", "Cebu City"),
        ("Mandaue", "Mandaue City"),
        ("Talisay", "Talisay City"),
        ("Lapu-Lapu", "Lapu-Lapu City"),
        ("Liloan", "Liloan"),
        ("Consolacion", "Consolacion"),
        ("Cordova", "Cordova"),
        ("Minglanilla", "Minglanilla"),
        ("Compostela", "Compostela"),
    )
)

# Cebu towns that are not in the list. A report naming one needs confirmation.
_UNCOVERED = tuple(
    name_pattern(name)
    for name in """Alcoy Aloguinsan Argao Badian Balamban Barili Boljoon Carcar
    Daan-bantayan Dalaguete Dumanjug Ginatilan Madridejos Malabuyoc Moalboal
    Oslob Pinamungahan Pinamungajan Samboan Sibonga Tabogon Tabuelan""".split()
)
# These are also barangay, street, person or everyday words, so they count only
# as a whole comma-separated part or when followed by "City" or "Cebu".
_UNCOVERED_STRICT = (
    "alcantara",
    "alegria",
    "asturias",
    "bantayan",
    "bogo",
    "borbon",
    "carmen",
    "catmon",
    "danao",
    "medellin",
    "naga",
    "poro",
    "ronda",
    "san fernando",
    "san francisco",
    "san remigio",
    "santa fe",
    "santander",
    "sogod",
    "sta fe",
    "toledo",
    "tuburan",
    "tudela",
)


class LocationStatus(StrEnum):
    MATCHED = "matched"
    AMBIGUOUS = "ambiguous"
    UNKNOWN = "unknown"


class LocationResult(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    status: LocationStatus
    candidates: list[Barangay]

    @property
    def needs_confirmation(self) -> bool:
        return self.status != LocationStatus.MATCHED


def _mentions(text: str) -> list[tuple[int, str, list[Barangay]]]:
    """Return each name's start, wording and candidates, in text order.

    Where names overlap, the longest wins.
    """
    found: dict[tuple[int, int], dict[str, Barangay]] = {}
    for pattern, barangay in load_barangays():
        for match in pattern.finditer(text):
            found.setdefault(match.span(), {})[barangay.code] = barangay

    kept: list[tuple[int, int]] = []
    for start, end in sorted(found, key=lambda s: (s[0] - s[1], s[0])):
        if all(end <= other or start >= stop for other, stop in kept):
            kept.append((start, end))
    return [
        (start, text[start:end], list(found[start, end].values()))
        for start, end in sorted(kept)
    ]


def _names_uncovered_town(
    text: str,
    parts: set[str],
    cities: set[str],
    mentions: list[tuple[int, str, list[Barangay]]],
) -> bool:
    if any(pattern.search(text) for pattern in _UNCOVERED):
        return True
    for town in _UNCOVERED_STRICT:
        # "Bogo City" or "Bogo Cebu", but not "Bogo, Cebu City"
        qualified = rf"(?<!\S){town} (?:city|cebu(?! city))(?!\S)"
        if town not in parts and not re.search(qualified, text):
            continue
        # "Alegria, Cordova" is the covered barangay, not the town of Alegria
        if not any(
            word == town and any(b.city in cities for b in candidates)
            for _, word, candidates in mentions
        ):
            return True
    return False


def locate(place_text: str | None) -> LocationResult:
    """Find the barangay a report names.

    Anything unclear comes back as ambiguous or unknown, to be confirmed.
    """
    unknown = LocationResult(status=LocationStatus.UNKNOWN, candidates=[])
    if not isinstance(place_text, str) or len(place_text) > _MAX_PLACE_LENGTH:
        return unknown

    text = normalize(place_text)
    parts = {normalize(part) for part in place_text.split(",")}
    cities = {city for pattern, city in _CITIES if pattern.search(text)}
    mentions = _mentions(text)
    candidates: dict[str, Barangay] = {}
    conflict = False
    clear = False
    for start, word, mention in mentions:
        clear = clear or (
            word not in _COMMON_WORDS
            or _MARKER.search(text[:start]) is not None
            or (bool(cities) and word in parts)
        )
        if cities:
            in_city = [b for b in mention if b.city in cities]
            # A name found in none of the named cities keeps all its candidates
            conflict = conflict or not in_city
            mention = in_city or mention
        candidates.update((b.code, b) for b in mention)

    uncovered = _names_uncovered_town(text, parts, cities, mentions)
    if not candidates and not uncovered:
        return unknown
    status = (
        LocationStatus.MATCHED
        if len(candidates) == 1 and clear and not conflict and not uncovered
        else LocationStatus.AMBIGUOUS
    )
    return LocationResult(status=status, candidates=list(candidates.values()))
