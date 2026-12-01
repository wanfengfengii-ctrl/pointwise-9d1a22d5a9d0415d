from html import escape
import sqlite3

from scripts.marks import CheckKind, CheckMark
from scripts.proof import ProofInputError, get_proof, save_proof
from scripts.revisions import ProofRevision
from scripts.segments import get_segment


def render_proof_form(values: dict[str, str] | None = None, error: str = '') -> str:
    values = values or {}

    def field(name):
        return escape(values.get(name, ''))

    def segment_choices(name):
        selected = values.get(name, '1')
        return ''.join(
            f'<option value="{number}"{" selected" if selected == number else ""}>第{number}段</option>'
            for number in ('1', '2')
        )

    notice = f"<p class='notice' role='alert'>{escape(error)}</p>" if error else ''
    return f'''<h1>录入导览校样</h1>{notice}
<form action='/proof' method='post'>
<label>讲词来源 <input name='source' value='{field('source')}' required></label>
<label>出处 <input name='reference' value='{field('reference')}'></label>
<fieldset><legend>第一段</legend>
<label>段名 <input name='name1' value='{field('name1')}' required></label>
<label>原词 <textarea name='text1' rows='3' required>{field('text1')}</textarea></label></fieldset>
<fieldset><legend>第二段</legend>
<label>段名 <input name='name2' value='{field('name2')}' required></label>
<label>原词 <textarea name='text2' rows='3' required>{field('text2')}</textarea></label></fieldset>
<p>按零起始 Unicode 码点填写位置。字词右端不包含，停顿填写字符间隙。</p>
<fieldset><legend>字词核对</legend>
<label>所在段 <select name='word_segment'>{segment_choices('word_segment')}</select></label>
<label>左端 <input type='number' name='word_start' value='{field('word_start')}' required></label>
<label>右端 <input type='number' name='word_end' value='{field('word_end')}' required></label></fieldset>
<fieldset><legend>断句核对</legend>
<label>所在段 <select name='pause_segment'>{segment_choices('pause_segment')}</select></label>
<label>停顿 <input type='number' name='pause_at' value='{field('pause_at')}' required></label></fieldset>
<button type='submit'>保存为新校样</button></form>'''


def submit_proof_form(db: sqlite3.Connection, form: dict[str, list[str]]) -> tuple[int, str]:
    values = {key: items[0] for key, items in form.items()}
    names = {'1': values.get('name1', ''), '2': values.get('name2', '')}
    segments = [(names[str(index)], values.get(f'text{index}', '')) for index in (1, 2)]
    try:
        word = (names[values['word_segment']], int(values['word_start']), int(values['word_end']))
        pause = (names[values['pause_segment']], int(values['pause_at']))
    except (KeyError, ValueError):
        return 422, render_proof_form(values, '请提供字词和停顿所在段及整数位置。')
    try:
        proof = save_proof(db, values.get('source', ''), segments, word, pause,
                           reference=values.get('reference', ''))
    except ProofInputError as error:
        return 422, render_proof_form(values, str(error))
    return 201, render_proof(proof)


def view_proof(db: sqlite3.Connection, revision: int) -> tuple[int, str]:
    proof = get_proof(db, revision)
    if proof is None:
        return 404, '<h1>校样不可查</h1><p>请核对修订号。</p>'
    return 200, render_proof(proof)


def render_mark(proof: ProofRevision, mark: CheckMark) -> str:
    text = get_segment(proof.segments, mark.segment).text
    if mark.kind == CheckKind.WORDS:
        context = f'<q>{escape(text[mark.start:mark.end])}</q>'
    else:
        left = escape(text[mark.start - 1:mark.start]) if mark.start else '段首'
        right = escape(text[mark.start:mark.start + 1]) if mark.start < len(text) else '段尾'
        context = f'<q>{left}</q> ｜ <q>{right}</q>'
    return f'''<li data-check='{mark.kind}' data-segment='{escape(mark.segment)}'
 data-start='{mark.start}' data-end='{mark.end}'>
{mark.kind.label} · {escape(mark.segment)} {mark.location} · {context}</li>'''


def render_proof(proof: ProofRevision) -> str:
    sections = ''.join(
        f"<section class='script' data-segment='{escape(segment.name)}'>"
        f"<h2>{escape(segment.name)}</h2><p class='verbatim'>{escape(segment.text)}</p></section>"
        for segment in proof.segments
    )
    marks = ''.join(render_mark(proof, mark) for mark in proof.marks)
    return f'''<article data-revision='{proof.number}'>
<h1>导览校样 R{proof.number}</h1>
<p>{escape(proof.source.name)}</p><p class='verbatim'>{escape(proof.source.reference)}</p>
{sections}<h2>核对位置</h2><ul>{marks}</ul>
<p><a href='/proof/{proof.number}/issue'>编排双人试读</a></p></article>'''
