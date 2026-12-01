import sqlite3

from edition.snapshots import EditionSnapshot, get_snapshot


class EditionUnavailable(LookupError):
    pass


def read_edition(db: sqlite3.Connection, number: int) -> EditionSnapshot:
    edition = get_snapshot(db, number)
    if edition is None:
        raise EditionUnavailable('定稿不可查。请核对定稿号及结册状态。')
    return edition
