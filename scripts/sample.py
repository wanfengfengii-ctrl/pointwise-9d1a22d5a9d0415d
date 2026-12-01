import json
from pathlib import Path
import sqlite3

from scripts.proof import save_proof


SAMPLE_KEY = 'bridge-route-initial'
SAMPLE_PATH = Path(__file__).resolve().parents[1] / 'data' / 'bridge.json'


def ensure_sample_schema(db: sqlite3.Connection) -> None:
    db.execute('''
        CREATE TABLE IF NOT EXISTS sample_registry (
            sample_key TEXT PRIMARY KEY,
            revision_id INTEGER NOT NULL REFERENCES proof_revisions(id)
        )
    ''')


def initialize_sample(db: sqlite3.Connection, path: Path = SAMPLE_PATH) -> int:
    with db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT revision_id FROM sample_registry WHERE sample_key = ?',
                         (SAMPLE_KEY,)).fetchone()
        if row is not None:
            return row[0]
        sample = json.loads(path.read_text(encoding='utf-8'))
        proof = save_proof(db, sample['source'], sample['segments'], sample['word_mark'],
                           sample['pause_mark'], reference=sample['reference'])
        db.execute('INSERT INTO sample_registry(sample_key, revision_id) VALUES (?, ?)',
                   (SAMPLE_KEY, proof.number))
        return proof.number
