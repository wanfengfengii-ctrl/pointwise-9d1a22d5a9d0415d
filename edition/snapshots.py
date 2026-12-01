from dataclasses import asdict, dataclass
import json
import sqlite3

from edition.annotations import EditionAnnotation
from scripts.marks import CheckKind, CheckMark
from scripts.revisions import ProofRevision, pack_proof, unpack_proof, valid_number


@dataclass(frozen=True)
class EditionSnapshot:
    number: int
    pair_number: int
    proof: ProofRevision
    annotations: tuple[EditionAnnotation, ...]


def ensure_edition_schema(db: sqlite3.Connection) -> None:
    db.execute('''
        CREATE TABLE IF NOT EXISTS edition_snapshots (
            id INTEGER PRIMARY KEY,
            pair_id INTEGER NOT NULL UNIQUE REFERENCES slip_pairs(id),
            revision_id INTEGER NOT NULL REFERENCES proof_revisions(id),
            payload TEXT NOT NULL
        )
    ''')


def save_snapshot(db: sqlite3.Connection, pair_number: int, proof: ProofRevision,
                  annotations: tuple[EditionAnnotation, ...]) -> EditionSnapshot:
    if not db.in_transaction:
        raise RuntimeError('定稿必须在收件事务中保存。')
    payload = {'proof': pack_proof(proof), 'annotations': [asdict(item) for item in annotations]}
    cursor = db.execute('INSERT INTO edition_snapshots(pair_id, revision_id, payload) VALUES (?, ?, ?)',
                        (pair_number, proof.number, json.dumps(payload, ensure_ascii=False)))
    return EditionSnapshot(cursor.lastrowid, pair_number, proof, annotations)


def _decode_annotation(item: dict) -> EditionAnnotation:
    row = item['mark']
    mark = CheckMark(CheckKind(row['kind']), row['segment'], row['start'], row['end'])
    return EditionAnnotation(item['slip_number'], item['participant'], item['option_id'],
                             item['option_label'], item['note'], mark, item.get('source', 'return'))


def get_snapshot(db: sqlite3.Connection, number: int) -> EditionSnapshot | None:
    if not valid_number(number):
        return None
    row = db.execute('SELECT pair_id, revision_id, payload FROM edition_snapshots WHERE id = ?',
                     (number,)).fetchone()
    if row is None:
        return None
    pair_number, revision, encoded = row
    payload = json.loads(encoded)
    proof = unpack_proof(revision, payload['proof'])
    annotations = tuple(_decode_annotation(item) for item in payload['annotations'])
    return EditionSnapshot(number, pair_number, proof, annotations)


def find_edition_number(db: sqlite3.Connection, pair_number: int) -> int | None:
    row = db.execute('SELECT id FROM edition_snapshots WHERE pair_id = ?', (pair_number,)).fetchone()
    return row[0] if row is not None else None
