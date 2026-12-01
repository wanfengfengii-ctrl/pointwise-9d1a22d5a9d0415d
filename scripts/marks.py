from dataclasses import dataclass
from enum import StrEnum

from scripts.segments import Segment, get_segment


class CheckKind(StrEnum):
    WORDS = 'words'
    PAUSE = 'pause'

    @property
    def label(self) -> str:
        return _CHECK_LABELS[self]


_CHECK_LABELS = {CheckKind.WORDS: '字词', CheckKind.PAUSE: '断句'}


@dataclass(frozen=True)
class CheckMark:
    kind: CheckKind
    segment: str
    start: int
    end: int

    @property
    def location(self) -> str:
        if self.kind == CheckKind.WORDS:
            return f'[{self.start},{self.end})'
        return str(self.start)


def validate_marks(segments: tuple[Segment, ...], word_mark, pause_mark) -> tuple[CheckMark, CheckMark]:
    if not isinstance(word_mark, (tuple, list)) or len(word_mark) != 3:
        raise ValueError('请提供字词所在段及左右端点。')
    if not isinstance(pause_mark, (tuple, list)) or len(pause_mark) != 2:
        raise ValueError('请提供断句所在段及停顿位置。')
    word_name, start, end = word_mark
    pause_name, at = pause_mark
    word_segment = get_segment(segments, word_name)
    pause_segment = get_segment(segments, pause_name)
    if word_segment is None or pause_segment is None:
        raise ValueError('核对标记须引用本次录入的句段。')
    if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(word_segment.text):
        raise ValueError(f'{word_segment.name} 的字词区间无效。')
    if type(at) is not int or not 0 <= at <= len(pause_segment.text):
        raise ValueError(f'{pause_segment.name} 的停顿位置越界。')
    return (
        CheckMark(CheckKind.WORDS, word_segment.name, start, end),
        CheckMark(CheckKind.PAUSE, pause_segment.name, at, at),
    )


def get_check_mark(marks: tuple[CheckMark, ...], kind: CheckKind) -> CheckMark:
    for mark in marks:
        if mark.kind == kind:
            return mark
    raise ValueError(f'校样缺少{kind.label}标记。')
