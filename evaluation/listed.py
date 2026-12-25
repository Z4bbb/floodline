"""Look up an expected barangay and city in the barangay list."""

import csv

from floodline.matching import load_barangays
from floodline.matching.barangays import DATA_DIR, normalize


def listed_code(barangay: str, city: str) -> str | None:
    """The code of the one barangay listed under this name and city, else None.

    The name may be as written in metro_cebu.csv, without its parenthetical, or
    an alias. The city must be as listed. Nothing is searched for inside either.
    """
    name, city = normalize(barangay), normalize(city)
    codes = {
        entry.code
        for pattern, entry in load_barangays()
        if normalize(entry.city) == city and pattern.fullmatch(name)
    }
    # load_barangays leaves out parentheticals such as "(Pob.)"
    with open(DATA_DIR / "metro_cebu.csv", encoding="utf-8-sig", newline="") as file:
        codes.update(
            row["code"].strip()
            for row in csv.DictReader(file)
            if normalize(row["barangay"]) == name and normalize(row["city"]) == city
        )
    return codes.pop() if len(codes) == 1 else None
