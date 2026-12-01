import sqlite3

from edition.annotations import collect_annotations
from edition.snapshots import EditionSnapshot, save_snapshot
from issue.slips import IssuedPair
from reading.assignment import Attribution
from reading.receipts import ReadingReceipt
from scripts.proof import get_proof


class EditionNotReady(ValueError):
    pass


def freeze_edition(db: sqlite3.Connection, pair: IssuedPair, receipts: tuple[ReadingReceipt, ...],
                   attributions: tuple[Attribution, ...]) -> EditionSnapshot:
    proof = get_proof(db, pair.revision)
    if proof is None:
        raise EditionNotReady('定稿所用的原修订不可查。')
    try:
        annotations = collect_annotations(db, proof, pair, receipts, attributions)
    except ValueError as error:
        raise EditionNotReady(str(error)) from error
    return save_snapshot(db, pair.number, proof, annotations)
