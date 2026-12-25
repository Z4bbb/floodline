"""Shared fixtures. All report content here is fictional."""

import json

import pytest


def _item(report_id="R001", *, duplicate_of=None, text="Flood at Sample Street."):
    return {
        "report": {
            "id": report_id,
            "received_at": "2026-01-01T08:00:00+08:00",
            "text": text,
        },
        "language": "en",
        "tags": ["duplicate"] if duplicate_of else [],
        "expected": {
            "fields": {
                "place_text": "Sample Street",
                "people": 2,
                "vulnerable": ["child"],
                "hazard": "flood",
                "need": "rescue",
            },
            "barangay": "Sample Barangay",
            "city": "Sample City",
            "urgency": "critical",
            "duplicate_of": duplicate_of,
        },
    }


@pytest.fixture
def make_item():
    """Build a fresh valid labeled report as a plain dict."""
    return _item


@pytest.fixture
def write_jsonl(tmp_path):
    """Write dicts, strings or raw bytes as lines of a file in a temp folder."""

    def write(name, *lines):
        encoded = []
        for line in lines:
            if isinstance(line, dict):
                line = json.dumps(line)
            if isinstance(line, str):
                line = line.encode("utf-8")
            encoded.append(line + b"\n")
        path = tmp_path / name
        path.write_bytes(b"".join(encoded))
        return path

    return write
