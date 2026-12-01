from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class Segment:
    name: str
    text: str


def build_segments(rows: Sequence[tuple[str, str]]) -> tuple[Segment, ...]:
    if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)) or not rows:
        raise ValueError('请录入讲词句段。')
    segments = []
    names = set()
    for row in rows:
        if not isinstance(row, (tuple, list)) or len(row) != 2:
            raise ValueError('每段须提供段名和原词。')
        name, text = row
        if not isinstance(name, str) or not name.strip():
            raise ValueError('每段须有具名的段名。')
        if name in names:
            raise ValueError(f'段名重复：{name}。')
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f'{name} 的讲词不能为空。')
        segments.append(Segment(name, text))
        names.add(name)
    return tuple(segments)


def get_segment(segments: tuple[Segment, ...], name: str) -> Segment | None:
    return next((segment for segment in segments if segment.name == name), None)
