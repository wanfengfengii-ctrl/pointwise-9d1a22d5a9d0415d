"""单项借看轮的持久化记录。"""
import sqlite3
from dataclasses import dataclass

from scripts.marks import CheckKind
from scripts.revisions import valid_number


@dataclass(frozen=True)
class RetainedNote:
    kind: CheckKind
    note: str


@dataclass(frozen=True)
class BorrowState:
    pair_number: int
    policy: str                      # at_hint 或 at_return
    retained: RetainedNote | None
    opened_kind: CheckKind | None
    locked_take: CheckKind | None


def ensure_borrow_schema(db: sqlite3.Connection) -> None:
    db.execute('''
        CREATE TABLE IF NOT EXISTS borrow_records (
            pair_id INTEGER PRIMARY KEY REFERENCES slip_pairs(id),
            policy TEXT NOT NULL DEFAULT 'at_return' CHECK (policy IN ('at_hint', 'at_return')),
            retain_kind TEXT,
            retain_note TEXT,
            opened_kind TEXT,
            locked_take TEXT
        )
    ''')


def get_borrow_state(db: sqlite3.Connection, pair_number: int) -> BorrowState | None:
    if not valid_number(pair_number):
        return None
    row = db.execute(
        'SELECT pair_id, policy, retain_kind, retain_note, opened_kind, locked_take '
        'FROM borrow_records WHERE pair_id = ?',
        (pair_number,),
    ).fetchone()
    if row is None:
        return None
    _, policy, retain_kind, retain_note, opened_kind, locked_take = row
    retained = RetainedNote(CheckKind(retain_kind), retain_note) if retain_kind is not None else None
    return BorrowState(
        pair_number,
        policy,
        retained,
        CheckKind(opened_kind) if opened_kind is not None else None,
        CheckKind(locked_take) if locked_take is not None else None,
    )


def ensure_borrow_record(db: sqlite3.Connection, pair_number: int) -> BorrowState:
    """借出轮的延迟建档；首份留存或首开提示时才生成。"""
    state = get_borrow_state(db, pair_number)
    if state is not None:
        return state
    db.execute('INSERT INTO borrow_records(pair_id, policy) VALUES (?, ?)',
               (pair_number, 'at_return'))
    return BorrowState(pair_number, 'at_return', None, None, None)


def save_retained(db: sqlite3.Connection, pair_number: int, kind: CheckKind, note: str) -> RetainedNote:
    db.execute('UPDATE borrow_records SET retain_kind = ?, retain_note = ? WHERE pair_id = ?',
               (kind.value, note, pair_number))
    return RetainedNote(kind, note)


def save_opening(db: sqlite3.Connection, pair_number: int, kind: CheckKind, policy: str,
                 locked_take: CheckKind | None) -> None:
    db.execute(
        'UPDATE borrow_records SET opened_kind = ?, policy = ?, locked_take = ? WHERE pair_id = ?',
        (kind.value, policy, locked_take.value if locked_take is not None else None, pair_number),
    )
