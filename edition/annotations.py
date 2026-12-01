from dataclasses import dataclass

from borrow.records import BorrowState, get_borrow_state
from issue.slips import IssuedPair
from reading.assignment import Attribution
from reading.receipts import ReadingReceipt
from scripts.marks import CheckKind, CheckMark, get_check_mark
from scripts.revisions import ProofRevision


@dataclass(frozen=True)
class EditionAnnotation:
    slip_number: int
    participant: str
    option_id: str
    option_label: str
    note: str
    mark: CheckMark
    source: str = 'return'


def collect_annotations(db, proof: ProofRevision, pair: IssuedPair,
                        receipts: tuple[ReadingReceipt, ...],
                        attributions: tuple[Attribution, ...]) -> tuple[EditionAnnotation, ...]:
    if proof.number != pair.revision or len(receipts) != 2 or len(attributions) != 2:
        raise ValueError('定稿缺少同一修订的两份实读及归责。')
    by_slip = {receipt.slip_number: receipt for receipt in receipts}
    by_assignment = {entry.slip_number: entry.kind for entry in attributions}
    if set(by_assignment.values()) != {CheckKind.WORDS, CheckKind.PAUSE}:
        raise ValueError('两项核对须分别归给不同原单。')
    state = get_borrow_state(db, pair.number) if pair.borrow_enabled else None
    annotations = []
    for slip in pair.slips:
        receipt = by_slip.get(slip.number)
        kind = by_assignment.get(slip.number)
        if receipt is None or kind is None or receipt.pair_number != pair.number or receipt.revision != proof.number:
            raise ValueError('定稿证据与所引用的原单不符。')
        option = slip.option(receipt.option_id)
        if option is None or kind not in option.checks:
            raise ValueError('定稿归责超出实读获准范围。')
        note, source = _note_for(receipt, kind, slip.position, state)
        mark = get_check_mark(proof.marks, kind)
        annotations.append(EditionAnnotation(slip.number, slip.participant, option.option_id,
                                             option.label, note, mark, source))
    return tuple(annotations)


def _note_for(receipt: ReadingReceipt, kind: CheckKind, position: int,
              state: BorrowState | None) -> tuple[str, str]:
    """借看轮乙承担已开项时取开放前留存；其余一律取实际回件。"""
    if position == 2 and state is not None and state.opened_kind == kind and state.retained is not None \
            and state.retained.kind == kind:
        return state.retained.note, 'retained'
    return receipt.item_note(kind.value), 'return'
