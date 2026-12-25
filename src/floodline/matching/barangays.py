"""Load the barangay list, its alternative spellings and the barangay centres."""

import csv
import re
import unicodedata
from collections.abc import Mapping
from functools import lru_cache
from os import PathLike
from pathlib import Path
from types import MappingProxyType

from pydantic import BaseModel, ConfigDict

DATA_DIR = Path(__file__).resolve().parents[3] / "data" / "barangays"

# Parentheticals that describe a barangay and are not another name for it
_NOT_NAMES = {"pob.", "ciudad"}
_PARENTHETICAL = re.compile(r"\s*\(([^()]*)\)\s*$")
_POB = re.compile(r"\s+Pob\.$")


class Barangay(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    code: str
    name: str
    city: str


def normalize(text: str) -> str:
    """Lowercase, drop accents and turn punctuation into single spaces."""
    decomposed = unicodedata.normalize("NFKD", text)
    plain = "".join(c for c in decomposed if not unicodedata.combining(c))
    plain = re.sub(r"['’`]", "", plain.casefold())
    return " ".join(re.sub(r"[\W_]+", " ", plain).split())


def name_pattern(name: str) -> re.Pattern[str]:
    """Match a whole name in normalized text.

    A hyphen in the name is optional: "Pakna-an" also matches "paknaan".
    """
    words = (
        " ?".join(re.escape(normalize(part)) for part in word.split("-"))
        for word in name.split()
    )
    return re.compile(rf"(?<!\S){' '.join(words)}(?!\S)")


def _names(listed: str) -> tuple[str, list[str]]:
    """Return the display name and every name a listed entry goes by."""
    found = _PARENTHETICAL.search(listed)
    plain = _PARENTHETICAL.sub("", listed)
    display = _POB.sub("", plain)
    names = [plain, display]
    if found and found[1].casefold() not in _NOT_NAMES:
        names.append(found[1])
    return display, names


def _rows(path: Path, columns: tuple[str, ...]) -> list[dict[str, str]]:
    with open(path, encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    for number, row in enumerate(rows, start=2):
        if not all((row.get(column) or "").strip() for column in columns):
            raise ValueError(f"{path.name}, line {number}: missing value")
    return rows


@lru_cache
def load_centres(
    data_dir: str | PathLike[str] = DATA_DIR,
) -> Mapping[str, tuple[float, float]]:
    """Return a read-only map from barangay code to (latitude, longitude).

    A centre is the centroid of the barangay's area, not an exact position.
    """
    centres: dict[str, tuple[float, float]] = {}
    path = Path(data_dir) / "centres.csv"
    for row in _rows(path, ("code", "latitude", "longitude")):
        code = row["code"].strip()
        latitude, longitude = float(row["latitude"]), float(row["longitude"])
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            raise ValueError(f"centres.csv: coordinates out of range for {code}")
        if code in centres:
            raise ValueError(f"centres.csv: repeated barangay code {code}")
        centres[code] = (latitude, longitude)
    # The result is cached and shared, so callers must not be able to change it
    return MappingProxyType(centres)


@lru_cache
def load_barangays(
    data_dir: str | PathLike[str] = DATA_DIR,
) -> tuple[tuple[re.Pattern[str], Barangay], ...]:
    """Return one (pattern, barangay) pair for each name of each barangay."""
    by_code: dict[str, Barangay] = {}
    names: list[tuple[str, str]] = []
    for row in _rows(Path(data_dir) / "metro_cebu.csv", ("code", "barangay", "city")):
        display, own_names = _names(row["barangay"].strip())
        code = row["code"].strip()
        by_code[code] = Barangay(code=code, name=display, city=row["city"].strip())
        names.extend((code, name) for name in own_names)

    for row in _rows(Path(data_dir) / "aliases.csv", ("code", "alias")):
        code = row["code"].strip()
        if code not in by_code:
            raise ValueError(f"aliases.csv: unknown barangay code {code}")
        names.append((code, row["alias"].strip()))

    return tuple(
        (name_pattern(name), by_code[code]) for code, name in dict.fromkeys(names)
    )
