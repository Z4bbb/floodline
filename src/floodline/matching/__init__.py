"""Barangay matching and the duplicate shortlist."""

from floodline.matching.barangays import Barangay, load_barangays
from floodline.matching.duplicates import HistoryEntry, Shortlist, shortlist
from floodline.matching.location import LocationResult, LocationStatus, locate

__all__ = [
    "Barangay",
    "HistoryEntry",
    "LocationResult",
    "LocationStatus",
    "Shortlist",
    "load_barangays",
    "locate",
    "shortlist",
]
