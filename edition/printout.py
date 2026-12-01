from html import escape
import sqlite3

from edition.lookup import EditionUnavailable, read_edition
from edition.snapshots import EditionSnapshot


def print_edition(db: sqlite3.Connection, number: int, *, printing: bool = True) -> tuple[int, str]:
    try:
        edition = read_edition(db, number)
    except EditionUnavailable as error:
        return 404, f'<h1>定稿不可查</h1><p>{escape(str(error))}</p>'
    return 200, render_edition(edition, printing=printing)


def render_edition(edition: EditionSnapshot, *, printing: bool = False) -> str:
    proof = edition.proof
    sections = []
    for segment in proof.segments:
        sections.append(f'''<section class='script' data-segment='{escape(segment.name)}'>
<h2>{escape(segment.name)}</h2><p class='verbatim'>{escape(segment.text)}</p></section>''')
    notes = []
    for item in edition.annotations:
        mark = item.mark
        source_label = '开放前留存' if item.source == 'retained' else '实际回件'
        notes.append(f'''<li data-attribution='{mark.kind}' data-slip='{item.slip_number}'
 data-choice='{escape(item.option_id)}' data-segment='{escape(mark.segment)}'
 data-start='{mark.start}' data-end='{mark.end}' data-source='{escape(item.source)}'>
<p>{item.participant} · 原单 S{item.slip_number} · {escape(item.option_label)}
（{escape(item.option_id)}）</p>
<p>承担{mark.kind.label}核对 · {escape(mark.segment)} {mark.location}</p>
<p class='note-source'>意见出处：{source_label}（{escape(item.source)}）</p>
<pre data-note-for='{item.slip_number}'>{escape(item.note)}</pre></li>''')
    print_link = '' if printing else (
        f"<p class='no-print'><a href='/editions/{edition.number}/print'>打开打印件</a></p>"
    )
    return f'''<article data-edition-number='{edition.number}' data-revision='{proof.number}'>
<h1>导览定稿 E{edition.number}</h1>
<p>校样 R{proof.number} · {escape(proof.source.name)}</p>
<p class='verbatim'>{escape(proof.source.reference)}</p>{print_link}
{''.join(sections)}<h2>实读出处与核注</h2><ol>{''.join(notes)}</ol></article>'''
