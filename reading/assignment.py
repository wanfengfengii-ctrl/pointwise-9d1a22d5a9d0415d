from dataclasses import dataclass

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
