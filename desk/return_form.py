from html import escape
import sqlite3

from borrow.eligibility import BorrowRejected
from borrow.records import get_borrow_state
from borrow.services import borrow_view, open_hint, retain_note
from issue.slips import Slip, get_pair, get_slip
from reading.intake import ReadingRejected, return_reading
from reading.pending import ReturnProgress, get_progress
from reading.receipts import find_receipt
from scripts.marks import CheckKind

_KIND_LABEL = {CheckKind.WORDS: '字词', CheckKind.PAUSE: '断句'}


def render_return_status(progress: ReturnProgress) -> str:
    edition = ''
    if progress.edition_number is not None:
        number = progress.edition_number
        edition = f" · <a href='/editions/{number}' data-edition-number='{number}'>领取定稿 E{number}</a>"
    return f"<p class='status' data-state='{progress.state}'>{progress.label}{edition}</p>"


def _basic_form(slip: Slip, progress: ReturnProgress, *, selected: str = '',
                note: str = '', error: str = '') -> str:
    choices = []
    for option in slip.options:
        checked = ' checked' if option.option_id == selected else ''
        choices.append(f'''<label class='choice'><input type='radio' name='choice' required
 value='{escape(option.option_id)}'{checked}><span>{escape(option.label)} · {escape(option.option_id)}
 <small class='verbatim'>{escape(option.text)}</small></span></label>''')
    notice = f"<p class='notice' role='alert'>{escape(error)}</p>" if error else ''
    filed = '本单已收' if slip.number in progress.received else '本单尚未交回'
    return f'''<h1>回件 S{slip.number} · {slip.participant}</h1><p>校样 R{slip.revision} · {filed}</p>
{render_return_status(progress)}{notice}
<form action='/slips/{slip.number}/return' method='post'>
<input type='hidden' name='revision' value='{slip.revision}'>
<fieldset><legend>实际试读选项</legend>{''.join(choices)}</fieldset>
<label>核注 <textarea name='note' rows='4'>{escape(note)}</textarea></label>
<button type='submit'>交回实读</button></form>'''


def show_return_form(db: sqlite3.Connection, number: int) -> tuple[int, str]:
    slip = get_slip(db, number)
    pair = get_pair(db, slip.pair_number) if slip is not None else None
    if pair is None:
        return 404, '<h1>原单不可查</h1>'
    if pair.borrow_enabled and slip.position == 2:
        return 200, render_borrow_return(db, slip, pair)
    return 200, _basic_form(slip, get_progress(db, pair))


def submit_return_form(db: sqlite3.Connection, number: int, fields: dict[str, list[str]]) -> tuple[int, str]:
    slip = get_slip(db, number)
    pair = get_pair(db, slip.pair_number) if slip is not None else None
    if pair is None:
        return 404, '<h1>原单不可查</h1>'
    if not (pair.borrow_enabled and slip.position == 2):
        return _submit_basic(db, slip, pair, fields)
    return _submit_borrow(db, slip, pair, fields)


def _submit_basic(db, slip: Slip, pair, fields) -> tuple[int, str]:
    revision_text = fields.get('revision', [''])[0]
    selected = fields.get('choice', [''])[0]
    note = fields.get('note', [''])[0]
    try:
        revision = int(revision_text)
    except ValueError:
        return 422, _basic_form(slip, get_progress(db, pair), selected=selected,
                                note=note, error='回件须带原单上的修订号。')
    try:
        progress = return_reading(db, slip.number, revision, selected, note)
    except ReadingRejected as error:
        return error.status, _basic_form(slip, get_progress(db, pair), selected=selected,
                                         note=note, error=str(error))
    return 200, _basic_form(slip, progress, selected=selected, note=note)


def _submit_borrow(db, slip: Slip, pair, fields) -> tuple[int, str]:
    revision_text = fields.get('revision', [''])[0]
    selected = fields.get('choice', [''])[0]
    note = fields.get('note', [''])[0]
    words_note = fields.get('words_note', [''])[0]
    pause_note = fields.get('pause_note', [''])[0]
    take = fields.get('take', [''])[0] or None
    try:
        revision = int(revision_text)
    except ValueError:
        return 422, render_borrow_return(db, slip, pair, error='回件须带原单上的修订号。')
    try:
        return_reading(db, slip.number, revision, selected, note,
                       words_note=words_note, pause_note=pause_note, take=take)
    except ReadingRejected as error:
        return error.status, render_borrow_return(db, slip, pair, error=str(error))
    return 200, render_borrow_return(db, slip, pair)


def submit_retain_form(db: sqlite3.Connection, number: int, fields: dict[str, list[str]]) -> tuple[int, str]:
    slip = get_slip(db, number)
    pair = get_pair(db, slip.pair_number) if slip is not None else None
    if pair is None or not (pair.borrow_enabled and slip.position == 2):
        return 404, '<h1>原单不可查</h1>'
    kind = fields.get('kind', [''])[0]
    note = fields.get('note', [''])[0]
    try:
        retain_note(db, number, kind, note)
    except BorrowRejected as error:
        return error.status, render_borrow_return(db, slip, pair, error=str(error))
    return 200, render_borrow_return(db, slip, pair)


def submit_hint_form(db: sqlite3.Connection, number: int, fields: dict[str, list[str]]) -> tuple[int, str]:
    slip = get_slip(db, number)
    pair = get_pair(db, slip.pair_number) if slip is not None else None
    if pair is None or not (pair.borrow_enabled and slip.position == 2):
        return 404, '<h1>原单不可查</h1>'
    kind = fields.get('kind', [''])[0]
    take = fields.get('take', [''])[0] or None
    try:
        opened, hint = open_hint(db, number, kind, take)
    except BorrowRejected as error:
        return error.status, render_borrow_return(db, slip, pair, error=str(error))
    return 200, render_borrow_return(db, slip, pair, shown_hint=(opened.value, hint))


def _policy_text(view: dict) -> str:
    if view['policy'] == 'at_hint':
        locked = view['locked_take']
        detail = f"已锁定乙承担{_KIND_LABEL[CheckKind(locked)]}核对。" if locked else '开放时确认分工，未锁定时仍须在开放表单指明。'
        return f"<p class='status' data-policy='at_hint'>采用规则：开放提示时由乙确认并锁定分工。{escape(detail)}</p>"
    return ("<p class='status' data-policy='at_return'>采用规则：保留所有可行分工，到正式交件时再由乙确定；"
            "省略交件分工时沿用原归责顺位（优先乙核断句）。</p>")


def render_borrow_return(db: sqlite3.Connection, slip: Slip, pair, *, error: str = '',
                         shown_hint: tuple[str, str] | None = None) -> str:
    progress = get_progress(db, pair)
    view = borrow_view(db, slip.number)
    state = get_borrow_state(db, pair.number)
    a_receipt = find_receipt(db, pair.slips[0].number)
    b_receipt = find_receipt(db, slip.number)
    notice = f"<p class='notice' role='alert'>{escape(error)}</p>" if error else ''
    parts = [f"<h1>借看轮回件 S{slip.number} · 乙</h1>",
             f"<p>校样 R{slip.revision} · 原对 S{pair.slips[0].number}/S{slip.number}</p>",
             render_return_status(progress), _policy_text(view), notice]

    retained = view['retained']
    retained_html = (
        f"<p data-retained-kind='{retained['kind']}'>已留存开放前{_KIND_LABEL[CheckKind(retained['kind'])]}意见："
        f"<pre data-retained-note>{escape(retained['note'])}</pre></p>"
        if retained else "<p data-retained-kind=''>尚未留存开放前意见。</p>"
    )
    parts.append(f"<section class='script' data-retain-panel><h2>开放前留存（可选，每项仅一次）</h2>{retained_html}"
                 + _retain_form(slip, state, b_receipt) + '</section>')

    opened = view['opened_kind']
    if opened is None:
        parts.append(f"<section class='script' data-hint-panel><h2>借看甲的一项实读提示</h2>"
                     + _hint_prerequisites(a_receipt) + _hint_form(slip, view, state, b_receipt) + '</section>')
    else:
        items = [f"<h2>已开放提示项</h2><p data-opened-kind='{opened}'>"
                 f"已开项：{_KIND_LABEL[CheckKind(opened)]}（每对只开一项，同项重开复领原提示）。</p>"]
        if shown_hint is not None:
            kind, hint = shown_hint
            items.append(f"<article data-hint-body data-hint-kind='{escape(kind)}'>"
                         f"<h3>甲的{_KIND_LABEL[CheckKind(kind)]}实读意见</h3>"
                         f"<pre class='verbatim'>{escape(hint)}</pre></article>")
        items.append(_reopen_form(slip, opened, state))
        parts.append('<section class="script" data-hint-panel>' + ''.join(items) + '</section>')

    parts.append(_borrow_return_form(slip, view, state, a_receipt, b_receipt))
    return ''.join(parts)


def _hint_prerequisites(a_receipt) -> str:
    if a_receipt is None:
        return ("<p class='notice' data-borrow-waiting>甲尚未交回分项实读意见；"
                "提示须在甲实读覆盖的一项上开放，现暂无可借看内容。</p>")
    return ''


def _kind_options(slip: Slip) -> str:
    return ''.join(
        f"<label class='choice'><input type='radio' name='kind' required value='{kind.value}'>"
        f"<span>{kind.label}核对</span></label>"
        for kind in (CheckKind.WORDS, CheckKind.PAUSE)
        if any(kind in option.checks for option in slip.options)
    )


def _take_options(slip: Slip) -> str:
    return ''.join(
        f"<label class='choice'><input type='radio' name='take' value='{kind.value}'>"
        f"<span>乙承担{kind.label}核对</span></label>"
        for kind in (CheckKind.WORDS, CheckKind.PAUSE)
        if any(kind in option.checks for option in slip.options)
    )


def _retain_form(slip: Slip, state, b_receipt) -> str:
    if b_receipt is not None or (state is not None and state.opened_kind is not None):
        return ''
    return f'''<form action='/slips/{slip.number}/retain' method='post'>
<fieldset><legend>留存一项本单获准选项能覆盖的意见</legend>{_kind_options(slip)}
<label>留存核注 <textarea name='note' rows='3' required></textarea></label></fieldset>
<button type='submit'>先留存意见</button></form>'''


def _hint_form(slip: Slip, view: dict, state, b_receipt) -> str:
    if b_receipt is not None:
        return ''
    policy_note = ('<p>本对采用开放时确定分工：首开请同时选择乙承担的项，须为开放后可兑现的方向。</p>'
                   if view['policy'] == 'at_hint'
                   else '<p>本对采用交件时确定分工：可不在此选择承担项。</p>')
    return f'''<form action='/slips/{slip.number}/hint' method='post'>
<fieldset><legend>申请开放提示（每对仅一项）</legend>{_kind_options(slip)}{policy_note}
<fieldset data-take-choice><legend>开放时锁定分工（可选）</legend>{_take_options(slip)}</fieldset>
</fieldset><button type='submit'>打开提示</button>
<p>打开动作成功并持久保存后，本页才显示提示正文。</p></form>'''


def _reopen_form(slip: Slip, opened: str, state) -> str:
    take = ''
    if state is not None and state.locked_take is not None:
        take = f"<input type='hidden' name='take' value='{state.locked_take.value}'>"
    return f'''<form action='/slips/{slip.number}/hint' method='post'>
<input type='hidden' name='kind' value='{escape(opened)}'>{take}
<button type='submit' data-reopen-hint='{escape(opened)}'>复领原提示</button></form>'''


def _borrow_return_form(slip: Slip, view: dict, state, a_receipt, b_receipt) -> str:
    if b_receipt is not None:
        return f"<section class='script' data-return-panel><h2>正式交件</h2><p class='status'>本单已交回。</p></section>"
    choices = []
    for option in slip.options:
        option_id = option.option_id
        if option_id in view['eligible']:
            takes = '、'.join(_KIND_LABEL[CheckKind(item)] for item in view['eligible'][option_id])
            choices.append(f'''<label class='choice' data-eligible-option='{escape(option_id)}'>
<input type='radio' name='choice' required value='{escape(option_id)}'>
<span>{escape(option.label)} · {escape(option_id)}
<small>可办：乙核{escape(takes)}</small>
<small class='verbatim'>{escape(option.text)}</small></span></label>''')
        else:
            reason = view['blocked'].get(option_id, '当前借看现况下不可办。')
            choices.append(f'''<div class='notice' data-blocked-option='{escape(option_id)}'>
<p>{escape(option.label)} · {escape(option_id)}（不可办）</p>
<p data-blocked-reason='{escape(option_id)}'>{escape(reason)}</p></div>''')
    take_choice = ''
    if state is None or state.locked_take is None:
        take_choice = (f"<fieldset data-take-choice><legend>交件时确定乙承担的项（可选）</legend>"
                       f"{_take_options(slip)}</fieldset>")
    waiting = '' if a_receipt is not None else (
        "<p class='notice'>甲尚未交回；未开放借看时可直接按普通回件交实际选项。</p>")
    return f'''<section class='script' data-return-panel><h2>正式交件</h2>{waiting}
<form action='/slips/{slip.number}/return' method='post'>
<input type='hidden' name='revision' value='{slip.revision}'>
<fieldset><legend>当前可完成的选项及乙可承担的项</legend>{''.join(choices)}</fieldset>
{take_choice}
<fieldset><legend>分项实读意见（空串按空意见）</legend>
<label>字词意见 <textarea name='words_note' rows='3'></textarea></label>
<label>断句意见 <textarea name='pause_note' rows='3'></textarea></label></fieldset>
<label>整句核注（可选） <textarea name='note' rows='3'></textarea></label>
<button type='submit'>交回实读并结稿</button></form></section>'''
