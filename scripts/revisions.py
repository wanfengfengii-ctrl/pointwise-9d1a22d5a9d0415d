import json
import sqlite3
from dataclasses import asdict, dataclass

from scripts.marks import CheckKind, CheckMark
from scripts.segments import Segment
from scripts.source import ScriptSource, decode_source, encode_source


@dataclass(frozen=True)
class ProofRevision:
    number: int
    source: ScriptSource
    segments: tuple[Segment, ...]
    marks: tuple[CheckMark, ...]


def valid_number(number: int) -> bool:
    return type(number) is int and 0 < number <= 2**63 - 1


def pack_proof(proof: ProofRevision) -> dict:
    return {
        'source': encode_source(proof.source),
        'segments': [asdict(segment) for segment in proof.segments],
        'marks': [asdict(mark) for mark in proof.marks],
    }


def unpack_proof(number: int, record: dict) -> ProofRevision:
    segments = tuple(Segment(row['name'], row['text']) for row in record['segments'])
    marks = tuple(
        CheckMark(CheckKind(row['kind']), row['segment'], row['start'], row['end'])
        for row in record['marks']
    )
    return ProofRevision(number, decode_source(record['source']), segments, marks)


def ensure_revision_schema(db: sqlite3.Connection) -> None:
    db.execute('''
        CREATE TABLE IF NOT EXISTS proof_revisions (
            id INTEGER PRIMARY KEY,
            payload TEXT NOT NULL
        )
    ''')


def insert_revision(db: sqlite3.Connection, source: ScriptSource,
                    segments: tuple[Segment, ...], marks: tuple[CheckMark, ...]) -> ProofRevision:
    payload = pack_proof(ProofRevision(0, source, segments, marks))
    cursor = db.execute('INSERT INTO proof_revisions(payload) VALUES (?)',
                        (json.dumps(payload, ensure_ascii=False),))
    return ProofRevision(cursor.lastrowid, source, segments, marks)


def load_revision(db: sqlite3.Connection, number: int) -> ProofRevision | None:
    if not valid_number(number):
        return None
    row = db.execute('SELECT payload FROM proof_revisions WHERE id = ?', (number,)).fetchone()
    if row is None:
        return None
    return unpack_proof(number, json.loads(row[0]))
