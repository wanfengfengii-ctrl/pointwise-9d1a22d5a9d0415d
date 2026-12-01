from collections.abc import Sequence
from dataclasses import dataclass

from scripts.marks import CheckKind, get_check_mark
from scripts.revisions import ProofRevision
from scripts.segments import get_segment


@dataclass(frozen=True)
class ReadingOption:
    option_id: str
    label: str
    text: str
    checks: tuple[CheckKind, ...]

    @property
    def scope(self) -> str:
        return '或'.join(check.label for check in self.checks)


class OptionSelectionError(ValueError):
    pass


def list_options(proof: ProofRevision) -> tuple[ReadingOption, ...]:
    words, pause = CheckKind.WORDS, CheckKind.PAUSE
    word_mark = get_check_mark(proof.marks, words)
    pause_mark = get_check_mark(proof.marks, pause)
    word_text = get_segment(proof.segments, word_mark.segment).text
    pause_text = get_segment(proof.segments, pause_mark.segment).text
    marked_segments = {word_mark.segment, pause_mark.segment}
    full_text = '\n'.join(segment.text for segment in proof.segments if segment.name in marked_segments)
    prefix = f'R{proof.number}:'
    return (
        ReadingOption(prefix + 'full', '整句试读', full_text, (words, pause)),
        ReadingOption(prefix + 'words', '仅核字词', word_text, (words,)),
        ReadingOption(prefix + 'pause', '仅核断句', pause_text, (pause,)),
    )


def resolve_selection(options: tuple[ReadingOption, ...], option_ids: Sequence[str]) -> tuple[ReadingOption, ...]:
    if not option_ids or isinstance(option_ids, (str, bytes)):
        raise OptionSelectionError('请至少勾选一项。')
    available = {option.option_id: option for option in options}
    selected = {}
    for option_id in option_ids:
        if not isinstance(option_id, str) or option_id not in available:
            raise OptionSelectionError(f'选项「{option_id}」不属于本修订。')
        selected[option_id] = available[option_id]
    return tuple(selected.values())
