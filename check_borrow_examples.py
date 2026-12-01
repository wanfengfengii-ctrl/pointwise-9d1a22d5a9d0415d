"""核对借看样例在普通签出、回件和定稿上的对照结果。"""
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from edition.lookup import read_edition
from edition.snapshots import ensure_edition_schema
from issue.pair import issue_pair
from issue.slips import ensure_slip_schema
from reading.intake import return_reading
from reading.receipts import ensure_receipt_schema
from scripts.revisions import ensure_revision_schema
from scripts.sample import ensure_sample_schema, initialize_sample


def main():
    data_path = Path(__file__).resolve().parent / "data" / "borrow.json"
    cases = json.loads(data_path.read_text(encoding="utf-8"))
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("PRAGMA foreign_keys = ON")
        with db:
            ensure_revision_schema(db)
            ensure_slip_schema(db)
            ensure_receipt_schema(db)
            ensure_edition_schema(db)
            ensure_sample_schema(db)
        revision = initialize_sample(db)
        prefix = f"R{revision}:"
        for case in cases:
            first = [prefix + name for name in case["first"]]
            second = [prefix + name for name in case["second"]]
            pair = issue_pair(db, revision, first, second)
            a, b = pair.slips
            waiting = return_reading(db, a.number, revision, first[0], case["first_notes"]["pause"])
            choice = prefix + case["second_choice"]
            done = return_reading(db, b.number, revision, choice, case["second_note"])
            if waiting.state != "waiting" or done.state != "closed" or done.edition_number is None:
                raise AssertionError((case["name"], waiting, done))
            snapshot = read_edition(db, done.edition_number)
            observed = [(row.slip_number, row.mark.kind.value, row.option_id, row.note)
                        for row in snapshot.annotations]
            expected = [(a.number, "pause", first[0], case["first_notes"]["pause"]),
                        (b.number, "words", choice, case["second_note"])]
            if observed != expected:
                raise AssertionError((case["name"], observed, expected))
            print(json.dumps({"场景": case["name"], "普通定稿": snapshot.number, "实读出处": observed},
                             ensure_ascii=False))


if __name__ == "__main__":
    main()
