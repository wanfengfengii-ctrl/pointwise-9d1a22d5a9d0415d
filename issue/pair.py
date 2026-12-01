import sqlite3
from collections.abc import Sequence

from issue.coverage import CoverageConflict, find_conflict
from issue.options import OptionSelectionError, list_options, resolve_selection
from issue.slips import IssuedPair, save_pair
from scripts.proof import get_proof


class IssueRejected(ValueError):
    def __init__(self, message: str, *, status: int = 422, conflict: CoverageConflict | None = None):
        super().__init__(message)
        self.status = status
        self.conflict = conflict


def issue_pair(db: sqlite3.Connection, revision: int, first_ids: Sequence[str],
               second_ids: Sequence[str], *, borrow_enabled: bool = False) -> IssuedPair:
    proof = get_proof(db, revision)
    if proof is None:
        raise IssueRejected('校样不可查。', status=404)
    options = list_options(proof)
    selections = []
    for participant, ids in (('甲', first_ids), ('乙', second_ids)):
        try:
            selections.append(resolve_selection(options, ids))
        except OptionSelectionError as error:
            raise IssueRejected(f'{participant}单：{error}') from error
    first, second = selections
    conflict = find_conflict(first, second)
    if conflict is not None:
        raise IssueRejected('这组选项无法由两份不同实读分别完成字词和断句。', conflict=conflict)
    if db.in_transaction:
        raise RuntimeError('请用空闲连接调用签出入口。')
    with db:
        db.execute('BEGIN IMMEDIATE')
        return save_pair(db, revision, first, second, borrow_enabled=borrow_enabled)
