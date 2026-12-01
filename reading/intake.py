import sqlite3

from borrow.eligibility import BorrowRejected
from borrow.records import get_borrow_state
from edition.finalize import EditionNotReady, freeze_edition
from issue.slips import get_pair, get_slip
from reading.assignment import assign_pair
from reading.pending import ReturnProgress, get_progress
from reading.receipts import ReadingReceipt, find_receipt, list_pair_receipts, save_receipt
from scripts.marks import CheckKind


class ReadingRejected(ValueError):
    def __init__(self, message: str, *, status: int = 422):
        super().__init__(message)
        self.status = status


def _as_optional_note(value) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ReadingRejected('分项核注须为文字。')
    return value


def return_reading(db: sqlite3.Connection, slip_number: int, revision: int,
                   choice: str, note: str = '', *, words_note: str | None = None,
                   pause_note: str | None = None, take: str | None = None) -> ReturnProgress:
    words_note = _as_optional_note(words_note)
    pause_note = _as_optional_note(pause_note)
    if take is not None and take not in (CheckKind.WORDS.value, CheckKind.PAUSE.value):
        raise ReadingRejected('take 只可为 words 或 pause。')
    if db.in_transaction:
        raise RuntimeError('请用空闲连接调用回件入口。')
    with db:
        db.execute('BEGIN IMMEDIATE')
        slip = get_slip(db, slip_number)
        if slip is None:
            raise ReadingRejected('原单不可查。', status=404)
        if type(revision) is not int or revision != slip.revision:
            raise ReadingRejected('回件修订与原单不符。')
        if slip.option(choice) is None:
            raise ReadingRejected('实际选项未获该原单授权。')
        if not isinstance(note, str):
            raise ReadingRejected('核注须为文字。')
        pair = get_pair(db, slip.pair_number)
        if pair is None:
            raise ReadingRejected('该原单缺少正式签出对。', status=409)

        take_kind = take if pair.borrow_enabled and slip.position == 2 else None
        claimed = ReadingReceipt(slip.number, pair.number, revision, choice, note,
                                 words_note, pause_note, take_kind)
        existing = find_receipt(db, slip.number)
        if existing is not None:
            if existing.identity() != claimed.identity():
                raise ReadingRejected('该原单已收实读，请按原选择及原核注重投。', status=409)
            return get_progress(db, pair)

        if pair.borrow_enabled and slip.position == 2:
            _check_borrow_return(db, pair, choice, take_kind)

        save_receipt(db, claimed)
        receipts = list_pair_receipts(db, pair.number)
        if len(receipts) == 2:
            try:
                attributions = assign_pair(db, pair, receipts)
            except BorrowRejected as error:
                raise ReadingRejected(str(error), status=error.status) from error
            try:
                freeze_edition(db, pair, receipts, attributions)
            except EditionNotReady as error:
                raise ReadingRejected(str(error), status=409) from error
        return get_progress(db, pair)


def _check_borrow_return(db, pair, choice: str, take_kind: str | None) -> None:
    """乙交件即按现况裁决；旧回件入口同样适用，失格动作不落存、不出定稿。"""
    state = get_borrow_state(db, pair.number)
    a_receipt = find_receipt(db, pair.slips[0].number)
    b_option = pair.slips[1].option(choice)
    if b_option is None:
        raise ReadingRejected('实际选项未获该原单授权。')
    if state is None or state.opened_kind is None:
        # 未开放即按未借看办理，实际回件照常。
        if take_kind is not None:
            raise ReadingRejected('提示尚未开放，无须确认借看分工。')
        return
    if a_receipt is None:
        raise ReadingRejected('甲尚未交回实读，借看轮无法按开放现况结稿。')
    from borrow.eligibility import resolve_return
    take = CheckKind(take_kind) if take_kind is not None else None
    try:
        resolve_return(pair, a_receipt, b_option, state, take)
    except BorrowRejected as error:
        raise ReadingRejected(str(error), status=error.status) from error
