from contextlib import nullcontext
import sqlite3

from scripts.marks import validate_marks
from scripts.revisions import ProofRevision, insert_revision, load_revision
from scripts.segments import build_segments
from scripts.source import capture_source


class ProofInputError(ValueError):
    pass


def save_proof(db: sqlite3.Connection, source: str, segments, word_mark,
               pause_mark, reference: str = '') -> ProofRevision:
    try:
        captured = capture_source(source, reference)
        ordered_segments = build_segments(segments)
        marks = validate_marks(ordered_segments, word_mark, pause_mark)
    except ValueError as error:
        raise ProofInputError(str(error)) from error
    with (nullcontext() if db.in_transaction else db):
        return insert_revision(db, captured, ordered_segments, marks)


def get_proof(db: sqlite3.Connection, number: int) -> ProofRevision | None:
    return load_revision(db, number)
