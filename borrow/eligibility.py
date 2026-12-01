"""借看轮的可办分工与开放、交件裁决。"""
from dataclasses import dataclass

from issue.options import ReadingOption
from issue.slips import IssuedPair, Slip
from reading.receipts import ReadingReceipt
from scripts.marks import CheckKind

from borrow.records import BorrowState

# 与原归责顺位一致：优先乙承担断句，其次乙承担字词。
_DIRECTION_ORDER = (
    (CheckKind.WORDS, CheckKind.PAUSE),
    (CheckKind.PAUSE, CheckKind.WORDS),
)


class BorrowRejected(ValueError):
    def __init__(self, message: str, *, status: int = 409):
        super().__init__(message)
        self.status = status


def parse_kind(value) -> CheckKind:
    try:
        return CheckKind(value)
    except (ValueError, TypeError) as error:
        raise BorrowRejected('核对项只可为 words（字词）或 pause（断句）。', status=422) from error


def slip_covers(slip: Slip, kind: CheckKind) -> bool:
    return any(kind in option.checks for option in slip.options)


@dataclass(frozen=True)
class Direction:
    a_take: CheckKind
    b_take: CheckKind


def _base_directions(a_option: ReadingOption, b_option: ReadingOption) -> tuple[Direction, ...]:
    return tuple(Direction(a_take, b_take) for a_take, b_take in _DIRECTION_ORDER
                 if a_take in a_option.checks and b_take in b_option.checks)


def _borrow_blocks(direction: Direction, state: BorrowState) -> str | None:
    """返回禁止该分工的原因；无禁止时为 None。"""
    if state.opened_kind is None:
        return None
    if state.locked_take is not None and direction.b_take != state.locked_take:
        return f'分工已在开放提示时锁定为乙核{state.locked_take.label}。'
    if direction.b_take == state.opened_kind:
        retained = state.retained
        if retained is None or retained.kind != state.opened_kind:
            return f'乙承担{state.opened_kind.label}须使用开放前留存的{state.opened_kind.label}意见，现无此项留存。'
    return None


def directions_for_option(a_option: ReadingOption, b_option: ReadingOption,
                          state: BorrowState | None) -> tuple[Direction, ...]:
    directions = _base_directions(a_option, b_option)
    if state is None or state.opened_kind is None:
        return directions
    return tuple(direction for direction in directions if _borrow_blocks(direction, state) is None)


def block_reason(a_option: ReadingOption, b_option: ReadingOption, state: BorrowState | None) -> str | None:
    base = _base_directions(a_option, b_option)
    if not base:
        return '该选项与甲的实读选项无法分别覆盖字词和断句。'
    if state is None or state.opened_kind is None:
        return None
    reasons = [_borrow_blocks(direction, state) for direction in base]
    if all(reasons):
        return reasons[0]
    return None


def option_map(pair: IssuedPair, a_receipt: ReadingReceipt | None,
               state: BorrowState | None) -> tuple[dict[str, list[str]], dict[str, str]]:
    """甲已交后乙单各选项的可办项及不可办原因。"""
    eligible: dict[str, list[str]] = {}
    blocked: dict[str, str] = {}
    if a_receipt is None:
        return eligible, blocked
    a_option = pair.slips[0].option(a_receipt.option_id)
    if a_option is None:
        return eligible, blocked
    for b_option in pair.slips[1].options:
        directions = directions_for_option(a_option, b_option, state)
        if directions:
            eligible[b_option.option_id] = [direction.b_take.value for direction in directions]
        else:
            reason = block_reason(a_option, b_option, state)
            if reason is not None:
                blocked[b_option.option_id] = reason
    return eligible, blocked


def opening_feasible(pair: IssuedPair, a_receipt: ReadingReceipt, kind: CheckKind,
                     take: CheckKind | None, state: BorrowState | None) -> dict[str, list[str]]:
    """模拟开放后的可办分工；无可办方向时抛 409。"""
    a_option = pair.slips[0].option(a_receipt.option_id)
    if a_option is None or kind not in a_option.checks:
        raise BorrowRejected(f'甲的实读未覆盖{kind.label}核对，无借看依据。')
    opened = BorrowState(pair.number, 'at_hint' if take is not None else 'at_return',
                         state.retained if state is not None else None, kind, take)
    eligible, _ = option_map(pair, a_receipt, opened)
    if not eligible:
        raise BorrowRejected('开放后没有可结稿的分工，本次借看不能开放。')
    if take is not None and not any(take.value in items for items in eligible.values()):
        raise BorrowRejected(f'乙拟承担的{take.label}核对在开放后无法兑现。')
    if take == kind and (opened.retained is None or opened.retained.kind != kind):
        raise BorrowRejected(f'乙承担开放的{kind.label}项，须先留存同项开放前意见。')
    return eligible


def resolve_return(pair: IssuedPair, a_receipt: ReadingReceipt, b_option: ReadingOption,
                   state: BorrowState | None, take: CheckKind | None) -> Direction:
    a_option = pair.slips[0].option(a_receipt.option_id)
    if a_option is None:
        raise BorrowRejected('甲的实读选项已失资格。')
    directions = directions_for_option(a_option, b_option, state)
    if not directions:
        reason = block_reason(a_option, b_option, state) or '该选项在当前借看现况下无法结稿。'
        raise BorrowRejected(reason)
    if take is not None:
        chosen = next((direction for direction in directions if direction.b_take == take), None)
        if chosen is None:
            raise BorrowRejected(f'乙拟承担的{take.label}核对不是该选项下的可办分工。')
        return chosen
    if state is not None and state.locked_take is not None:
        chosen = next((direction for direction in directions
                       if direction.b_take == state.locked_take), None)
        if chosen is None:
            raise BorrowRejected('开放时锁定的分工已无法由该选项兑现。')
        return chosen
    return directions[0]
