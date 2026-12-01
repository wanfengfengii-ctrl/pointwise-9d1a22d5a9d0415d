"""对照普通签单与借看轮的办理结果。

普通部分沿用 data/borrow.json 的两组输入走原签单、回件和定稿；
借看部分按 BORROW.md 的办理示例走留存、开放、409、重开与定稿出处。
"""
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from borrow.services import borrow_view, open_hint, retain_note
from edition.lookup import read_edition
from edition.snapshots import ensure_edition_schema
from issue.pair import issue_pair
from issue.slips import ensure_slip_schema
from reading.intake import ReadingRejected, return_reading
from reading.receipts import ensure_receipt_schema
from scripts.revisions import ensure_revision_schema
from scripts.sample import ensure_sample_schema, initialize_sample


def _schemas(db):
    with db:
        ensure_revision_schema(db)
        ensure_slip_schema(db)
        ensure_receipt_schema(db)
        ensure_edition_schema(db)
        ensure_sample_schema(db)
        from borrow.records import ensure_borrow_schema
        ensure_borrow_schema(db)


def _note_a(case):
    return case['first_notes']['words'], case['first_notes']['pause']


def run_normal(db, revision, case, prefix):
    first = [prefix + name for name in case['first']]
    second = [prefix + name for name in case['second']]
    pair = issue_pair(db, revision, first, second)
    a, b = pair.slips
    waiting = return_reading(db, a.number, revision, first[0], case['first_notes']['pause'])
    choice = prefix + case['second_choice']
    done = return_reading(db, b.number, revision, choice, case['second_note'])
    if waiting.state != 'waiting' or done.state != 'closed' or done.edition_number is None:
        raise AssertionError((case['name'], waiting, done))
    snapshot = read_edition(db, done.edition_number)
    observed = [(row.slip_number, row.mark.kind.value, row.option_id, row.note, row.source)
                for row in snapshot.annotations]
    expected = [(a.number, 'pause', first[0], case['first_notes']['pause'], 'return'),
                (b.number, 'words', choice, case['second_note'], 'return')]
    if observed != expected:
        raise AssertionError((case['name'], observed, expected))
    print(json.dumps({'场景': case['name'], '普通定稿': snapshot.number, '实读出处': observed},
                     ensure_ascii=False))


def _a_files(db, revision, a, prefix, case):
    words_note, pause_note = _note_a(case)
    return_reading(db, a.number, revision, prefix + case['first'][0], '甲整句',
                   words_note=words_note, pause_note=pause_note)


def run_unretained(db, revision, case, prefix):
    pair = issue_pair(db, revision, [prefix + n for n in case['first']],
                      [prefix + n for n in case['second']], borrow_enabled=True)
    a, b = pair.slips
    _a_files(db, revision, a, prefix, case)
    words = prefix + 'words'
    pause = prefix + 'pause'
    # 未留存即开字词提示
    opened, hint = open_hint(db, b.number, 'words')
    if hint != case['first_notes']['words']:
        raise AssertionError(('提示正文', hint))
    view = borrow_view(db, b.number)
    if set(view['eligible']) != {pause} or words not in view['blocked']:
        raise AssertionError(('开放后可办项', view))
    # 开提示前的旧表单只交字词 -> 409，无定稿
    try:
        return_reading(db, b.number, revision, words, '', words_note=case['second_note'])
    except ReadingRejected as error:
        if error.status != 409:
            raise AssertionError(('应 409', error)) from error
    else:
        raise AssertionError('未留存承担已开字词项应被拒绝。')
    # 改交仅断句：甲核字词、乙核断句
    done = return_reading(db, b.number, revision, pause, '', pause_note='乙断句意见')
    snapshot = read_edition(db, done.edition_number)
    observed = [(row.slip_number, row.mark.kind.value, row.option_id, row.source)
                for row in snapshot.annotations]
    if observed != [(a.number, 'words', prefix + case['first'][0], 'return'),
                    (b.number, 'pause', pause, 'return')]:
        raise AssertionError(('未留存组定稿', observed))
    print(json.dumps({'场景': '未留存·借看轮', '定稿': snapshot.number,
                      '被拒动作': '仅字词 409', '实读出处': observed}, ensure_ascii=False))


def run_retained(db, revision, case, prefix):
    pair = issue_pair(db, revision, [prefix + n for n in case['first']],
                      [prefix + n for n in case['second']], borrow_enabled=True)
    a, b = pair.slips
    retained = case['retain']
    retain_note(db, b.number, retained['kind'], retained['note'])
    _a_files(db, revision, a, prefix, case)
    words = prefix + 'words'
    # 开放时确认乙承担字词（at_hint 锁定）
    opened, hint = open_hint(db, b.number, 'words', 'words')
    locked = borrow_view(db, b.number)
    if locked['policy'] != 'at_hint' or locked['locked_take'] != 'words':
        raise AssertionError(('分工规则', locked))
    if hint != case['first_notes']['words']:
        raise AssertionError(('提示正文', hint))
    # 交件另填 W1，定稿字词仍取 W0 且出处为 retained
    done = return_reading(db, b.number, revision, words, '',
                          words_note=case['second_note'], take='words')
    snapshot = read_edition(db, done.edition_number)
    b_row = next(row for row in snapshot.annotations if row.slip_number == b.number)
    if b_row.note != retained['note'] or b_row.source != 'retained':
        raise AssertionError(('留存采用', b_row))
    # 结册后同项重开复领原提示
    reopened, re_hint = open_hint(db, b.number, 'words')
    if (reopened.value, re_hint) != ('words', case['first_notes']['words']):
        raise AssertionError(('重开复领', reopened, re_hint))
    observed = [(row.slip_number, row.mark.kind.value, row.option_id, row.note, row.source)
                for row in snapshot.annotations]
    print(json.dumps({'场景': '已留存·借看轮', '定稿': snapshot.number,
                      '重开复领': re_hint, '实读出处': observed}, ensure_ascii=False))


def main():
    data_path = Path(__file__).resolve().parent / 'data' / 'borrow.json'
    cases = json.loads(data_path.read_text(encoding='utf-8'))
    with closing(sqlite3.connect(':memory:')) as db:
        db.execute('PRAGMA foreign_keys = ON')
        _schemas(db)
        revision = initialize_sample(db)
        prefix = f'R{revision}:'
        for case in cases:
            run_normal(db, revision, case, prefix)
        run_unretained(db, revision, cases[0], prefix)
        run_retained(db, revision, cases[1], prefix)
        print('普通纸单与旧定稿流程不变；借看轮的留存、409、重开与出处均按 BORROW.md 对照通过。')


if __name__ == '__main__':
    main()
