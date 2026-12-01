"""借看轮的留存、开放与复领服务。"""
import sqlite3

from borrow.eligibility import BorrowRejected, opening_feasible, parse_kind, slip_covers
from borrow.records import (
    BorrowState,
    RetainedNote,
    ensure_borrow_record,
    get_borrow_state,
    save_opening,
    save_retained,
)
from edition.snapshots import find_edition_number
from issue.slips import get_pair, get_slip
from reading.pending import get_progress
from reading.receipts import find_receipt
from scripts.marks import CheckKind


def _borrow_context(db: sqlite3.Connection, slip_number: int):
    slip = get_slip(db, slip_number)
    if slip is None:
        raise BorrowRejected('原单不可查。', status=404)
    pair = get_pair(db, slip.pair_number)
    if pair is None:
        raise BorrowRejected('该原单缺少正式签出对。', status=409)
    if not pair.borrow_enabled or slip.position != 2:
        raise BorrowRejected('只有借看轮的乙原单可以办理留存或开放。', status=422)
    state = get_borrow_state(db, pair.number)
    return pair, slip, state


def _hint_text(a_receipt, kind: CheckKind) -> str:
    return a_receipt.item_note(kind.value)


def retain_note(db: sqlite3.Connection, slip_number: int, kind_value, note: str) -> RetainedNote:
    kind = parse_kind(kind_value)
    if not isinstance(note, str):
        raise BorrowRejected('留存意见须为文字。', status=422)
    if db.in_transaction:
        raise RuntimeError('请用空闲连接调用留存入口。')
    with db:
        db.execute('BEGIN IMMEDIATE')
        pair, slip, state = _borrow_context(db, slip_number)
        if find_receipt(db, slip.number) is not None or find_edition_number(db, pair.number) is not None:
            raise BorrowRejected('乙已正式交件，借看轮不再接受留存。')
        if state is not None and state.opened_kind is not None:
            raise BorrowRejected('提示已开放，开放后补填或改写的文字不算开放前留存。')
        if not slip_covers(slip, kind):
            raise BorrowRejected(f'乙原单获准选项不能覆盖{kind.label}核对，无法留存。', status=422)
        state = ensure_borrow_record(db, pair.number)
        if state.retained is not None:
            if state.retained.kind == kind and state.retained.note == note:
                return state.retained
            raise BorrowRejected('每对原单只能留存一项开放前意见。')
        return save_retained(db, pair.number, kind, note)


def open_hint(db: sqlite3.Connection, slip_number: int, kind_value,
              take_value=None) -> tuple[CheckKind, str]:
    kind = parse_kind(kind_value)
    take = parse_kind(take_value) if take_value is not None else None
    if db.in_transaction:
        raise RuntimeError('请用空闲连接调用开放入口。')
    with db:
        db.execute('BEGIN IMMEDIATE')
        pair, slip, state = _borrow_context(db, slip_number)
        if state is not None and state.opened_kind is not None:
            if state.opened_kind != kind:
                raise BorrowRejected(
                    f'每对原单只开放一项，已开放{state.opened_kind.label}提示。'
                )
            a_receipt = find_receipt(db, pair.slips[0].number)
            if a_receipt is None:
                raise BorrowRejected('甲尚未交回实读，无借看依据。')
            # 同项重开（含结册后续办）只复领原提示，分工资格沿用首次开放。
            return kind, _hint_text(a_receipt, kind)
        if find_receipt(db, slip.number) is not None or find_edition_number(db, pair.number) is not None:
            raise BorrowRejected('乙已正式交件，首开提示须发生在正式交件之前。')
        a_receipt = find_receipt(db, pair.slips[0].number)
        if a_receipt is None:
            raise BorrowRejected('甲尚未交回分项实读意见，暂无可借看的提示。')
        opening_feasible(pair, a_receipt, kind, take, state)
        state = ensure_borrow_record(db, pair.number)
        policy = 'at_hint' if take is not None else 'at_return'
        save_opening(db, pair.number, kind, policy, take)
        persisted = get_borrow_state(db, pair.number)
        if persisted is None or persisted.opened_kind != kind:
            raise BorrowRejected('开放记录未能持久保存。', status=500)
        return kind, _hint_text(a_receipt, kind)


def borrow_view(db: sqlite3.Connection, slip_number: int) -> dict:
    """借看轮乙单查询：规则、留存、已开项、可办选项与现况。"""
    pair, slip, state = _borrow_context(db, slip_number)
    progress = get_progress(db, pair)
    a_receipt = find_receipt(db, pair.slips[0].number)
    b_receipt = find_receipt(db, slip.number)
    eligible, blocked = option_map_safe(pair, a_receipt, state, b_receipt)
    return {
        'state': progress.state,
        'edition_number': progress.edition_number,
        'policy': state.policy if state is not None else 'at_return',
        'retained': ({'kind': state.retained.kind.value, 'note': state.retained.note}
                     if state is not None and state.retained is not None else None),
        'opened_kind': state.opened_kind.value if state is not None and state.opened_kind is not None else None,
        'locked_take': state.locked_take.value if state is not None and state.locked_take is not None else None,
        'eligible': eligible,
        'blocked': blocked,
    }


def option_map_safe(pair, a_receipt, state: BorrowState | None, b_receipt):
    from borrow.eligibility import option_map
    if b_receipt is not None:
        return {}, {}
    return option_map(pair, a_receipt, state)
