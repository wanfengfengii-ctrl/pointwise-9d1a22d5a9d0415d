from dataclasses import dataclass

from borrow.eligibility import resolve_return
from borrow.records import get_borrow_state
from issue.coverage import eligible_assignments
from issue.slips import IssuedPair
from reading.receipts import ReadingReceipt
from scripts.marks import CheckKind


@dataclass(frozen=True)
class Attribution:
    slip_number: int
    kind: CheckKind


def assign_readings(pair: IssuedPair,
                    receipts: tuple[ReadingReceipt, ...]) -> tuple[Attribution, Attribution] | None:
    by_slip = {receipt.slip_number: receipt for receipt in receipts}
    if len(receipts) != 2 or len(by_slip) != 2:
        return None
    choices = []
    for slip in pair.slips:
        receipt = by_slip.get(slip.number)
        if receipt is None or receipt.pair_number != pair.number or receipt.revision != pair.revision:
            return None
        choice = slip.option(receipt.option_id)
        if choice is None:
            return None
        choices.append(choice)
    directions = eligible_assignments(choices[0], choices[1])
    if not directions:
        return None
    first, second = directions[0]
    return Attribution(pair.slips[0].number, first), Attribution(pair.slips[1].number, second)


def assign_pair(db, pair: IssuedPair,
                receipts: tuple[ReadingReceipt, ...]) -> tuple[Attribution, Attribution]:
    """普通对沿用原归责顺位；借看对按留存、锁定和交件分工裁决。"""
    if not pair.borrow_enabled:
        attributions = assign_readings(pair, receipts)
        if attributions is None:
            from borrow.eligibility import BorrowRejected
            raise BorrowRejected('两份实读无法分别承担两项核对。')
        return attributions
    a_receipt = next(item for item in receipts if item.slip_number == pair.slips[0].number)
    b_receipt = next(item for item in receipts if item.slip_number == pair.slips[1].number)
    b_option = pair.slips[1].option(b_receipt.option_id)
    if b_option is None:
        from borrow.eligibility import BorrowRejected
        raise BorrowRejected('乙的实际选项未获该原单授权。', status=422)
    state = get_borrow_state(db, pair.number)
    take = CheckKind(b_receipt.take_kind) if b_receipt.take_kind else None
    direction = resolve_return(pair, a_receipt, b_option, state, take)
    return (
        Attribution(pair.slips[0].number, direction.a_take),
        Attribution(pair.slips[1].number, direction.b_take),
    )
