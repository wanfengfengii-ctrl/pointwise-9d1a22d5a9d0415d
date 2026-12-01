from dataclasses import asdict, dataclass
import json
import sqlite3

from issue.options import ReadingOption
from scripts.marks import CheckKind
from scripts.revisions import valid_number


@dataclass(frozen=True)
class Slip:
    number: int
    pair_number: int
    revision: int
    position: int
    options: tuple[ReadingOption, ...]

    @property
    def participant(self) -> str:
        return ('甲', '乙')[self.position - 1]

    def option(self, option_id: str) -> ReadingOption | None:
        return next((item for item in self.options if item.option_id == option_id), None)


@dataclass(frozen=True)
class IssuedPair:
    number: int
    revision: int
    slips: tuple[Slip, Slip]


_SLIP_SELECT = '''
    SELECT s.id, s.pair_id, p.revision_id, s.position, s.options
    FROM slips AS s JOIN slip_pairs AS p ON p.id = s.pair_id
'''


def ensure_slip_schema(db: sqlite3.Connection) -> None:
    db.execute('''
        CREATE TABLE IF NOT EXISTS slip_pairs (
            id INTEGER PRIMARY KEY,
            revision_id INTEGER NOT NULL REFERENCES proof_revisions(id)
        )
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS slips (
            id INTEGER PRIMARY KEY,
            pair_id INTEGER NOT NULL REFERENCES slip_pairs(id),
            position INTEGER NOT NULL CHECK (position IN (1, 2)),
            options TEXT NOT NULL,
            UNIQUE (pair_id, position)
        )
    ''')


def save_pair(db: sqlite3.Connection, revision: int, first: tuple[ReadingOption, ...],
              second: tuple[ReadingOption, ...]) -> IssuedPair:
    if not db.in_transaction:
        raise RuntimeError('纸单必须在签出事务中保存。')
    pair_number = db.execute('INSERT INTO slip_pairs(revision_id) VALUES (?)', (revision,)).lastrowid
    slips = []
    for position, options in enumerate((first, second), start=1):
        payload = json.dumps([asdict(option) for option in options], ensure_ascii=False)
        cursor = db.execute('INSERT INTO slips(pair_id, position, options) VALUES (?, ?, ?)',
                            (pair_number, position, payload))
        slips.append(Slip(cursor.lastrowid, pair_number, revision, position, options))
    return IssuedPair(pair_number, revision, (slips[0], slips[1]))


def _load_slip(row) -> Slip:
    number, pair_number, revision, position, payload = row
    options = tuple(
        ReadingOption(item['option_id'], item['label'], item['text'], tuple(map(CheckKind, item['checks'])))
        for item in json.loads(payload)
    )
    return Slip(number, pair_number, revision, position, options)


def get_slip(db: sqlite3.Connection, number: int) -> Slip | None:
    if not valid_number(number):
        return None
    row = db.execute(_SLIP_SELECT + 'WHERE s.id = ?', (number,)).fetchone()
    return _load_slip(row) if row is not None else None


def get_pair(db: sqlite3.Connection, number: int) -> IssuedPair | None:
    if not valid_number(number):
        return None
    rows = db.execute(_SLIP_SELECT + 'WHERE s.pair_id = ? ORDER BY s.position', (number,)).fetchall()
    if len(rows) != 2:
        return None
    first, second = map(_load_slip, rows)
    return IssuedPair(number, first.revision, (first, second))
