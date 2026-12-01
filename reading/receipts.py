from dataclasses import dataclass
import sqlite3


@dataclass(frozen=True)
class ReadingReceipt:
    slip_number: int
    pair_number: int
    revision: int
    option_id: str
    note: str
    words_note: str | None = None
    pause_note: str | None = None
    take_kind: str | None = None

    def item_note(self, kind: str) -> str:
        """借看轮分项意见；未分项时回到整句核注。"""
        if kind == 'words':
            value = self.words_note
        elif kind == 'pause':
            value = self.pause_note
        else:
            value = None
        return self.note if value is None else value

    def identity(self) -> tuple:
        return (self.option_id, self.note, self.words_note or '',
                self.pause_note or '', self.take_kind or '')


_SELECT = '''
    SELECT slip_id, pair_id, revision_id, option_id, note, words_note, pause_note, take_kind
    FROM reading_receipts
'''


def ensure_receipt_schema(db: sqlite3.Connection) -> None:
    db.execute('''
        CREATE TABLE IF NOT EXISTS reading_receipts (
            slip_id INTEGER PRIMARY KEY REFERENCES slips(id),
            pair_id INTEGER NOT NULL REFERENCES slip_pairs(id),
            revision_id INTEGER NOT NULL REFERENCES proof_revisions(id),
            option_id TEXT NOT NULL,
            note TEXT NOT NULL
        )
    ''')
    columns = {row[1] for row in db.execute('PRAGMA table_info(reading_receipts)')}
    if 'words_note' not in columns:
        db.execute('ALTER TABLE reading_receipts ADD COLUMN words_note TEXT')
    if 'pause_note' not in columns:
        db.execute('ALTER TABLE reading_receipts ADD COLUMN pause_note TEXT')
    if 'take_kind' not in columns:
        db.execute('ALTER TABLE reading_receipts ADD COLUMN take_kind TEXT')
    db.execute('CREATE INDEX IF NOT EXISTS receipt_pair_idx ON reading_receipts(pair_id)')


def find_receipt(db: sqlite3.Connection, slip_number: int) -> ReadingReceipt | None:
    row = db.execute(_SELECT + ' WHERE slip_id = ?', (slip_number,)).fetchone()
    return ReadingReceipt(*row) if row is not None else None


def list_pair_receipts(db: sqlite3.Connection, pair_number: int) -> tuple[ReadingReceipt, ...]:
    rows = db.execute(_SELECT + ' WHERE pair_id = ? ORDER BY slip_id', (pair_number,))
    return tuple(ReadingReceipt(*row) for row in rows)


def save_receipt(db: sqlite3.Connection, receipt: ReadingReceipt) -> None:
    db.execute('''
        INSERT INTO reading_receipts(slip_id, pair_id, revision_id, option_id, note,
                                     words_note, pause_note, take_kind)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    ''', (receipt.slip_number, receipt.pair_number, receipt.revision, receipt.option_id,
          receipt.note, receipt.words_note, receipt.pause_note, receipt.take_kind))
