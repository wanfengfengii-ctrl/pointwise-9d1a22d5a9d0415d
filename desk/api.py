"""借看轮与原流程的 JSON 接口（application/json）。"""
import json
import sqlite3

from borrow.eligibility import BorrowRejected
from borrow.records import get_borrow_state
from borrow.services import borrow_view, open_hint, retain_note
from edition.lookup import EditionUnavailable, read_edition
from issue.pair import IssueRejected, issue_pair
from issue.slips import get_pair, get_slip
from reading.intake import ReadingRejected, return_reading
from reading.pending import get_progress


class ApiError(ValueError):
    def __init__(self, message: str, status: int, extra: dict | None = None):
        super().__init__(message)
        self.status = status
        self.extra = extra or {}


def _decode(body: bytes) -> dict:
    if not body:
        raise ApiError('请求体为空。', 400)
    try:
        payload = json.loads(body.decode('utf-8'))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ApiError('请求体不是有效 JSON。', 400) from error
    if not isinstance(payload, dict):
        raise ApiError('JSON 请求体须为对象。', 400)
    return payload


def _ids(payload: dict, key: str) -> list[str]:
    value = payload.get(key)
    if not isinstance(value, list) or not value or not all(isinstance(item, str) for item in value):
        raise ApiError(f'{key} 须为非空选项 ID 字符串数组。', 422)
    return value


def api_issue(db: sqlite3.Connection, revision: int, body: bytes) -> tuple[int, dict]:
    payload = _decode(body)
    first = _ids(payload, 'first')
    second = _ids(payload, 'second')
    borrow = payload.get('borrow', False)
    if not isinstance(borrow, bool):
        raise ApiError('borrow 须为布尔值。', 422)
    try:
        pair = issue_pair(db, revision, first, second, borrow_enabled=borrow)
    except IssueRejected as error:
        raise ApiError(str(error), error.status) from error
    return 201, {'pair_number': pair.number, 'slips': [slip.number for slip in pair.slips],
                 'borrow': pair.borrow_enabled}


def _slip_or_404(db: sqlite3.Connection, number: int):
    slip = get_slip(db, number)
    if slip is None:
        raise ApiError('原单不可查。', 404)
    pair = get_pair(db, slip.pair_number)
    if pair is None:
        raise ApiError('该原单缺少正式签出对。', 409)
    return slip, pair


def _conflict_snapshot(db, pair, slip, message: str) -> ApiError:
    progress = get_progress(db, pair)
    detail = {'error': message, 'state': progress.state,
              'edition_number': progress.edition_number,
              'slip_number': slip.number, 'pair_number': pair.number}
    if pair.borrow_enabled and slip.position == 2:
        detail.update(borrow_view(db, slip.number))
    return ApiError(message, 409, detail)


def api_return_get(db: sqlite3.Connection, number: int) -> tuple[int, dict]:
    slip, pair = _slip_or_404(db, number)
    progress = get_progress(db, pair)
    result = {'state': progress.state, 'edition_number': progress.edition_number}
    if pair.borrow_enabled and slip.position == 2:
        result.update(borrow_view(db, number))
    return 200, result


def api_return_post(db: sqlite3.Connection, number: int, body: bytes) -> tuple[int, dict]:
    payload = _decode(body)
    revision = payload.get('revision')
    choice = payload.get('choice')
    if type(revision) is not int or not isinstance(choice, str):
        raise ApiError('revision 须为整数，choice 须为选项 ID 字符串。', 422)
    note = payload.get('note', '')
    words_note = payload.get('words_note')
    pause_note = payload.get('pause_note')
    take = payload.get('take')
    if not isinstance(note, str) or (take is not None and not isinstance(take, str)):
        raise ApiError('note 须为文字，take 须为项 ID。', 422)
    slip, pair = _slip_or_404(db, number)
    try:
        progress = return_reading(db, number, revision, choice, note,
                                  words_note=words_note, pause_note=pause_note, take=take)
    except ReadingRejected as error:
        if error.status == 409:
            raise _conflict_snapshot(db, pair, slip, str(error)) from error
        raise ApiError(str(error), error.status) from error
    result = {'state': progress.state, 'edition_number': progress.edition_number,
              'received': list(progress.received)}
    if pair.borrow_enabled and slip.position == 2:
        result.update(borrow_view(db, number))
    return 200, result


def api_retain(db: sqlite3.Connection, number: int, body: bytes) -> tuple[int, dict]:
    payload = _decode(body)
    kind = payload.get('kind')
    note = payload.get('note', '')
    if not isinstance(kind, str) or not isinstance(note, str):
        raise ApiError('kind 须为项 ID，note 须为文字。', 422)
    slip, pair = _slip_or_404(db, number)
    try:
        retained = retain_note(db, number, kind, note)
    except BorrowRejected as error:
        if error.status == 409:
            raise _conflict_snapshot(db, pair, slip, str(error)) from error
        raise ApiError(str(error), error.status) from error
    return 200, {'kind': retained.kind.value, 'note': retained.note}


def api_hint(db: sqlite3.Connection, number: int, body: bytes) -> tuple[int, dict]:
    payload = _decode(body)
    kind = payload.get('kind')
    take = payload.get('take')
    if not isinstance(kind, str) or (take is not None and not isinstance(take, str)):
        raise ApiError('kind 须为项 ID，take 须为项 ID。', 422)
    slip, pair = _slip_or_404(db, number)
    try:
        opened, hint = open_hint(db, number, kind, take)
    except BorrowRejected as error:
        if error.status == 409:
            raise _conflict_snapshot(db, pair, slip, str(error)) from error
        raise ApiError(str(error), error.status) from error
    state = get_borrow_state(db, pair.number)
    return 200, {'kind': opened.value, 'hint': hint,
                 'policy': state.policy if state is not None else 'at_return',
                 'locked_take': state.locked_take.value
                 if state is not None and state.locked_take is not None else None}


def api_edition(db: sqlite3.Connection, number: int) -> tuple[int, dict]:
    try:
        snapshot = read_edition(db, number)
    except EditionUnavailable as error:
        raise ApiError(str(error), 404) from error
    return 200, {
        'number': snapshot.number,
        'pair_number': snapshot.pair_number,
        'revision': snapshot.proof.number,
        'annotations': [
            {
                'kind': item.mark.kind.value,
                'slip_number': item.slip_number,
                'option_id': item.option_id,
                'note': item.note,
                'source': item.source,
            }
            for item in snapshot.annotations
        ],
    }


def write_json(handler, status: int, payload: dict) -> None:
    body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    handler.send_response(status)
    handler.send_header('Content-Type', 'application/json; charset=utf-8')
    handler.send_header('Content-Length', str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)
