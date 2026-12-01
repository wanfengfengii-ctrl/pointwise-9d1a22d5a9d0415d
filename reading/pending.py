from contextlib import nullcontext
from dataclasses import dataclass
import sqlite3

from edition.snapshots import find_edition_number
from issue.slips import IssuedPair
from reading.receipts import list_pair_receipts


@dataclass(frozen=True)
class ReturnProgress:
    pair_number: int
    state: str
    received: tuple[int, ...]
    edition_number: int | None

    @property
    def label(self) -> str:
        return _PROGRESS_LABELS[self.state]


_PROGRESS_LABELS = {'unreturned': '未交', 'waiting': '待齐', 'closed': '已结册'}


def get_progress(db: sqlite3.Connection, pair: IssuedPair) -> ReturnProgress:
    with (nullcontext() if db.in_transaction else db):
        if not db.in_transaction:
            db.execute('BEGIN')
        filed = {receipt.slip_number for receipt in list_pair_receipts(db, pair.number)}
        received = tuple(slip.number for slip in pair.slips if slip.number in filed)
        edition_number = find_edition_number(db, pair.number)
    if edition_number is not None:
        state = 'closed'
    elif received:
        state = 'waiting'
    else:
        state = 'unreturned'
    return ReturnProgress(pair.number, state, received, edition_number)
