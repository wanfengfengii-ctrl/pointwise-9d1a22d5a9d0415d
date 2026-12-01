import sqlite3

from edition.finalize import EditionNotReady, freeze_edition
from issue.slips import get_pair, get_slip
from reading.assignment import assign_readings
from reading.pending import ReturnProgress, get_progress
from reading.receipts import ReadingReceipt, find_receipt, list_pair_receipts, save_receipt


class ReadingRejected(ValueError):
    def __init__(self, message: str, *, status: int = 422):
        super().__init__(message)
        self.status = status


def return_reading(db: sqlite3.Connection, slip_number: int, revision: int,
                   choice: str, note: str = '') -> ReturnProgress:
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

        claimed = ReadingReceipt(slip.number, pair.number, revision, choice, note)
        existing = find_receipt(db, slip.number)
        if existing is not None:
            if existing != claimed:
                raise ReadingRejected('该原单已收实读，请按原选择及原核注重投。', status=409)
            return get_progress(db, pair)

        save_receipt(db, claimed)
        receipts = list_pair_receipts(db, pair.number)
        if len(receipts) == 2:
            attributions = assign_readings(pair, receipts)
            if attributions is None:
                raise ReadingRejected('两份实读无法分别承担两项核对。', status=409)
            try:
                freeze_edition(db, pair, receipts, attributions)
            except EditionNotReady as error:
                raise ReadingRejected(str(error), status=409) from error
        return get_progress(db, pair)
