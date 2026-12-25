"""Fill an empty database with the fictional reports for a demo of the dashboard.

    python evaluation/seed_demo.py [DATASET ...] [--db PATH]

Each report is submitted through ReviewService in the order received, with the
saved model replies replayed. No model is called and no API key or .env is needed.
The datasets default to the two development files.

A database that already has reports is refused and left as it is. The whole run is
first tried on a temporary database, so replies that no longer match stop it before
anything is written.

Report text is never printed.
"""

import argparse
import sqlite3
import sys
import tempfile
from collections.abc import Sequence
from os import PathLike
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Running this file as a script puts only its own folder on the path
if not __package__:
    sys.path.insert(0, str(ROOT))

from evaluation.evaluate import (  # noqa: E402
    ReplayCompare,
    ReplayError,
    ReplayModel,
    run_replay,
)
from floodline.graph.review import DEFAULT_DB_PATH, ReviewService  # noqa: E402
from floodline.schemas.report import LabeledReport, load_labeled_reports  # noqa: E402
from floodline.storage import Record, Store  # noqa: E402

DATASETS = (
    ROOT / "data" / "reports" / "dev_01.jsonl",
    ROOT / "data" / "reports" / "dev_02.jsonl",
)
REPLIES = ROOT / "evaluation" / "results" / "m3_replies.jsonl"
COMPARE_REPLIES = ROOT / "evaluation" / "results" / "m5_duplicate_replies.jsonl"


class DatabaseNotEmptyError(RuntimeError):
    """The database already has reports."""


def _submit_all(
    reports: Sequence[LabeledReport], db_path: str | PathLike[str]
) -> list[Record]:
    """Submit each report with its saved replies.

    Raises ReplayError if any call differs from the saved run, or if a saved call
    was not made.
    """
    compare = ReplayCompare(str(COMPARE_REPLIES))

    def submit(item: LabeledReport, model: ReplayModel) -> Record:
        report_id = item.report.id
        with ReviewService(db_path, model, compare.model_for(report_id)) as service:
            record = service.submit(item.report)
        compare.check_used(report_id)
        return record

    return run_replay(reports, str(REPLIES), submit)


def seed_demo(
    db_path: str | PathLike[str] = DEFAULT_DB_PATH,
    datasets: Sequence[str | PathLike[str]] = DATASETS,
) -> list[Record]:
    """Fill an empty database and return the stored records in submission order.

    Raises DatabaseNotEmptyError, or ReplayError if the saved replies do not
    reproduce the run. The database is not written to in either case.
    """
    if Path(db_path).exists() and Store(db_path).records():
        raise DatabaseNotEmptyError(
            f"{db_path} already has reports, so nothing was changed. "
            "Use an empty database or give another one with --db."
        )
    reports = sorted(
        load_labeled_reports(*datasets),
        key=lambda item: (item.report.received_at, item.report.id),
    )
    with tempfile.TemporaryDirectory() as folder:
        _submit_all(reports, Path(folder) / "trial.db")
    return _submit_all(reports, db_path)


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Fill an empty database with the fictional reports."
    )
    parser.add_argument(
        "datasets", nargs="*", default=DATASETS, help="labelled JSON Lines files"
    )
    parser.add_argument(
        "--db", default=DEFAULT_DB_PATH, metavar="PATH", help="default: %(default)s"
    )
    args = parser.parse_args(argv)
    try:
        records = seed_demo(args.db, args.datasets)
    except (
        DatabaseNotEmptyError,
        ReplayError,
        OSError,
        ValueError,
        sqlite3.Error,
    ) as error:
        sys.exit(f"error: {error}")

    links = [
        f"{record.report.id} -> {record.duplicate_result.duplicate_of}"
        for record in records
        if record.duplicate_result and record.duplicate_result.duplicate_of
    ]
    manual = [record.report.id for record in records if record.priority is None]
    print(f"added {len(records)} reports to {args.db}")
    print(f"possible duplicates: {', '.join(links) or 'none'}")
    print(f"manual review: {', '.join(manual) or 'none'}")


if __name__ == "__main__":
    main()
