from html import escape
import sqlite3

from issue.options import ReadingOption, list_options
from issue.pair import IssueRejected, issue_pair
from issue.slips import IssuedPair
from scripts.proof import get_proof
from scripts.revisions import ProofRevision


def _selection_fields(side: str, participant: str, options: tuple[ReadingOption, ...],
                      submitted: list[str]) -> str:
    available = {option.option_id: option for option in options}
    ordered_ids = dict.fromkeys([*submitted, *available])
    items = []
    unknown = []
    for option_id in ordered_ids:
        if option_id not in available:
            unknown.append(f"<li data-invalid-option='{escape(option_id)}'>{escape(option_id)}</li>")
            continue
        option = available[option_id]
        checked = ' checked' if option_id in submitted else ''
        items.append(f'''<label class='choice'><input type='checkbox' name='{side}'
 value='{escape(option.option_id)}'{checked}>
<span>{escape(option.label)} · 可核{option.scope}
<small class='verbatim'>{escape(option.text)}</small></span></label>''')
    if unknown:
        items.append(f"<p>本次提交的不可用选项</p><ul>{''.join(unknown)}</ul>")
    return f"<fieldset><legend>{participant}单</legend>{''.join(items)}</fieldset>"


def _render_form(proof: ProofRevision, first: list[str], second: list[str], borrow: bool,
                 notice: str = '') -> str:
    options = list_options(proof)
    left = _selection_fields('first', '甲', options, first)
    right = _selection_fields('second', '乙', options, second)
    checked = ' checked' if borrow else ''
    return f'''<h1>校样 R{proof.number} · 双人试读领单</h1>
<p>每人可以执行本单上的任一获准选项。领单后可分别离线试读。</p>{notice}
<form action='/proof/{proof.number}/issue' method='post'>
<div class='pair'>{left}{right}</div>
<fieldset data-borrow-setting><legend>单项借看轮（可选）</legend>
<label class='choice'><input type='checkbox' name='borrow' value='1'{checked}>
<span>启用借看轮：甲交分项实读意见后，乙可借看其中一项，并按 BORROW 约定留存与分工。
<small>不勾选时签出普通纸单，流程与原来一致。</small></span></label></fieldset>
<button type='submit'>签出两张原单</button></form>'''


def show_issue_form(db: sqlite3.Connection, revision: int) -> tuple[int, str]:
    proof = get_proof(db, revision)
    if proof is None:
        return 404, '<h1>校样不可查</h1>'
    return 200, _render_form(proof, [], [], False)


def submit_issue_form(db: sqlite3.Connection, revision: int, form: dict[str, list[str]]) -> tuple[int, str]:
    first, second = form.get('first', []), form.get('second', [])
    borrow = form.get('borrow', [''])[0] == '1'
    try:
        pair = issue_pair(db, revision, first, second, borrow_enabled=borrow)
    except IssueRejected as error:
        proof = get_proof(db, revision)
        if proof is None:
            return 404, '<h1>校样不可查</h1>'
        return error.status, render_issue_conflict(proof, first, second, borrow, error)
    return 201, render_issue_confirmation(pair)


def render_issue_conflict(proof: ProofRevision, first: list[str], second: list[str], borrow: bool,
                          failure: IssueRejected) -> str:
    notice = f"<div class='notice' role='alert'><p>{escape(str(failure))}</p>"
    if failure.conflict is not None:
        left, right = failure.conflict.first, failure.conflict.second
        notice += f'''<p data-conflict-first='{escape(left.option_id)}'
 data-conflict-second='{escape(right.option_id)}'>
冲突组合：甲「{escape(left.label)}」({escape(left.option_id)})，
乙「{escape(right.label)}」({escape(right.option_id)})。</p>'''
    return _render_form(proof, first, second, borrow, notice + '</div>')


def render_issue_confirmation(pair: IssuedPair) -> str:
    cards = []
    for slip in pair.slips:
        options = ''.join(
            f"<li data-issued-option='{escape(option.option_id)}'>{escape(option.label)}"
            f" · {escape(option.option_id)}<p class='verbatim'>{escape(option.text)}</p></li>"
            for option in slip.options
        )
        cards.append(f'''<section data-issued-slip='{slip.number}'>
<h2>{slip.participant} · 原单 S{slip.number}</h2><ul>{options}</ul>
<p><a href='/slips/{slip.number}/print' data-print-slip='{slip.number}'>打开打印件</a>
 · <a href='/slips/{slip.number}/return'>办理回件</a></p></section>''')
    borrow_notice = (
        "<p class='status' data-borrow-enabled='1'>本对已启用单项借看轮：乙回件页可先留存开放前意见，"
        "再申请开放甲一项实读提示。</p>"
        if pair.borrow_enabled else
        "<p data-borrow-enabled='0'>本对为普通纸单，按原回件流程办理。</p>"
    )
    return f'''<h1>两张原单已签出</h1><p>校样 R{pair.revision}</p>
{borrow_notice}
<div class='pair'>{''.join(cards)}</div>'''
