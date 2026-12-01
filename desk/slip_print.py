from html import escape
import sqlite3

from desk.proof_page import render_mark
from issue.slips import Slip, get_slip
from scripts.proof import get_proof
from scripts.revisions import ProofRevision


def print_slip(db: sqlite3.Connection, number: int) -> tuple[int, str]:
    slip = get_slip(db, number)
    if slip is None:
        return 404, '<h1>原单不可查</h1><p>请核对正式原单号。</p>'
    proof = get_proof(db, slip.revision)
    if proof is None:
        return 404, '<h1>原单的校样不可查</h1>'
    return 200, render_slip(slip, proof)


def render_slip(slip: Slip, proof: ProofRevision) -> str:
    options = []
    checks = set()
    for option in slip.options:
        checks.update(option.checks)
        options.append(f'''<li data-paper-option='{escape(option.option_id)}'>
<h3>{escape(option.label)}</h3><p>选项 {escape(option.option_id)} · 可核{option.scope}</p>
<p class='verbatim'>{escape(option.text)}</p></li>''')
    marks = ''.join(render_mark(proof, mark) for mark in proof.marks if mark.kind in checks)
    return f'''<article data-slip-number='{slip.number}' data-revision='{slip.revision}'>
<h1>试读纸单 S{slip.number} · {slip.participant}</h1>
<p>校样 R{slip.revision} · {escape(proof.source.name)}</p>
<p>任选下列一项实读。交回时请带原单号、修订、实际选项 ID 和核注。</p>
<h2>获准选项</h2><ul>{''.join(options)}</ul><h2>核对位置</h2><ul>{marks}</ul>
<p>现场核注 ________________________________________</p>
<p class='no-print'><a href='/slips/{slip.number}/return'>办理回件</a></p></article>'''
