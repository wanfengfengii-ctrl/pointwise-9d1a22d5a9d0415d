from dataclasses import dataclass

from issue.options import ReadingOption
from scripts.marks import CheckKind


@dataclass(frozen=True)
class CoverageConflict:
    first: ReadingOption
    second: ReadingOption


def eligible_assignments(first: ReadingOption, second: ReadingOption) -> tuple[tuple[CheckKind, CheckKind], ...]:
    words, pause = CheckKind.WORDS, CheckKind.PAUSE
    directions = ((words, pause), (pause, words))
    return tuple((left, right) for left, right in directions
                 if left in first.checks and right in second.checks)


def find_conflict(first_options: tuple[ReadingOption, ...],
                  second_options: tuple[ReadingOption, ...]) -> CoverageConflict | None:
    for first in first_options:
        for second in second_options:
            if not eligible_assignments(first, second):
                return CoverageConflict(first, second)
    return None
