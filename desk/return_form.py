from html import escape
import sqlite3

from issue.slips import Slip, get_pair, get_slip
from reading.intake import ReadingRejected, return_reading
from reading.pending import ReturnProgress, get_progress


def render_return_status(progress: ReturnProgress) -> str:
    edition = ''
    if progress.edition_number is not None:
        number = progress.edition_number
        edition = f" · <a href='/editions/{number}' data-edition-number='{number}'>领取定稿 E{number}</a>"
    return f"<p class='status' data-state='{progress.state}'>{progress.label}{edition}</p>"


def _render_form(slip: Slip, progress: ReturnProgress, *, selected: str = '',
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
    return 200, _render_form(slip, get_progress(db, pair))


def submit_return_form(db: sqlite3.Connection, number: int, fields: dict[str, list[str]]) -> tuple[int, str]:
    slip = get_slip(db, number)
    pair = get_pair(db, slip.pair_number) if slip is not None else None
    if pair is None:
        return 404, '<h1>原单不可查</h1>'
    revision_text = fields.get('revision', [''])[0]
    selected = fields.get('choice', [''])[0]
    note = fields.get('note', [''])[0]
    try:
        revision = int(revision_text)
    except ValueError:
        return 422, _render_form(slip, get_progress(db, pair), selected=selected,
                                 note=note, error='回件须带原单上的修订号。')
    try:
        progress = return_reading(db, number, revision, selected, note)
    except ReadingRejected as error:
        return error.status, _render_form(slip, get_progress(db, pair), selected=selected,
                                          note=note, error=str(error))
    return 200, _render_form(slip, progress, selected=selected, note=note)
