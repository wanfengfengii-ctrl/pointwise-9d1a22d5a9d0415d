import argparse
from contextlib import closing
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sqlite3
from urllib.parse import parse_qs, urlsplit

from desk.api import ApiError, api_edition, api_hint, api_issue, api_return_get, api_return_post, api_retain, write_json
from desk.issue_form import show_issue_form, submit_issue_form
from desk.proof_page import render_proof_form, submit_proof_form, view_proof
from desk.return_form import show_return_form, submit_return_form
from desk.slip_print import print_slip
from edition.printout import print_edition
from edition.snapshots import ensure_edition_schema
from issue.slips import ensure_slip_schema
from reading.receipts import ensure_receipt_schema
from scripts.revisions import ensure_revision_schema, valid_number
from borrow.records import ensure_borrow_schema
from scripts.sample import ensure_sample_schema, initialize_sample


_STYLES = '''
:root {color-scheme: light; font: 16px/1.6 system-ui, sans-serif; color: #20332d; background: #f3f5ee}
* {box-sizing: border-box}
body {margin: 0}
header {background: #173c32; color: white}
header a {color: white; text-decoration: none; font-weight: 650}
header nav, main {max-width: 62rem; margin: auto; padding: 1rem 1.5rem}
main {padding-bottom: 4rem}
h1, h2, h3 {line-height: 1.25}
a {color: #14583e}
fieldset, .script, .pair section {margin: 0 0 1rem; padding: 1rem; border: 1px solid #bbc9bf; border-radius: .5rem; background: #fff}
legend {font-weight: 650}
label {display: block; margin-bottom: .65rem}
input, select, textarea, button {font: inherit; padding: .35rem .55rem}
input:not([type=checkbox], [type=radio]), textarea {display: block; max-width: 100%; width: 30rem}
button {background: #176148; color: #fff; border: 0; border-radius: .3rem; padding: .55rem .9rem; cursor: pointer}
.choice {display: flex; align-items: baseline; gap: .5rem}
.choice small {display: block}
.verbatim, pre {white-space: pre-wrap; overflow-wrap: anywhere}
.pair {display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 19rem), 1fr)); gap: 1rem}
.notice, .status {border-left: .3rem solid #8d5927; padding: .5rem 1rem; background: #fff4df}
.status {border-color: #176148; background: #e5f3e9}
@media print {
  :root {background: white; color: black}
  .no-print {display: none}
  main {max-width: none; padding: 0}
  .script, li {break-inside: avoid}
}
'''

_HOME = '''<h1>桥湾导览试读</h1><p><a href='/proof/new'>录入新校样</a></p>
<form action='/lookup' method='get'>
<label>按号查找 <select name='kind'>
<option value='proof'>校样</option><option value='slip'>原单打印</option>
<option value='return'>原单回件</option><option value='edition'>定稿</option></select></label>
<label>编号 <input name='number' inputmode='numeric' required></label>
<button type='submit'>打开</button></form>'''


def _connect(database: Path) -> sqlite3.Connection:
    db = sqlite3.connect(database)
    db.execute('PRAGMA foreign_keys = ON')
    return db


def initialize_store(database: str | Path) -> None:
    with closing(_connect(Path(database))) as db, db:
        ensure_revision_schema(db)
        ensure_slip_schema(db)
        ensure_receipt_schema(db)
        ensure_edition_schema(db)
        ensure_borrow_schema(db)
        ensure_sample_schema(db)


def _number(text: str) -> int:
    if not text.isascii() or not text.isdecimal() or len(text) > 19:
        return 0
    value = int(text)
    return value if valid_number(value) else 0


class DeskHandler(BaseHTTPRequestHandler):
    def __init__(self, *args, database: Path, **kwargs):
        self.database = database
        super().__init__(*args, **kwargs)

    def _write(self, status: int, fragment: str) -> None:
        body = f'''<!doctype html><html lang='zh'><head><meta charset='utf-8'>
<meta name='viewport' content='width=device-width, initial-scale=1'>
<title>桥湾 · 讲词试读</title><style>{_STYLES}</style></head><body>
<header class='no-print'><nav><a href='/'>桥湾试读工作台</a></nav></header>
<main>{fragment}</main></body></html>'''.encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _api_dispatch(self, db, parts, body: bytes):
        # parts 形如 ['api', 'proof', '3', 'issue']
        if len(parts) < 2 or parts[0] != 'api':
            return None
        if len(parts) == 4 and parts[1] == 'proof' and parts[3] == 'issue':
            return api_issue(db, _number(parts[2]), body)
        if len(parts) == 4 and parts[1] == 'slips' and parts[3] == 'return':
            if self.command == 'GET':
                return api_return_get(db, _number(parts[2]))
            return api_return_post(db, _number(parts[2]), body)
        if len(parts) == 4 and parts[1] == 'slips' and parts[3] == 'retain':
            return api_retain(db, _number(parts[2]), body)
        if len(parts) == 4 and parts[1] == 'slips' and parts[3] == 'hint':
            return api_hint(db, _number(parts[2]), body)
        if len(parts) == 3 and parts[1] == 'editions':
            return api_edition(db, _number(parts[2]))
        raise ApiError('JSON 接口不可查。', 404)

    def _dispatch(self, db, parts, query, form):
        if form is None:
            if not parts:
                return 200, _HOME
            if parts == ['lookup']:
                number = _number(query.get('number', [''])[0])
                kind = query.get('kind', [''])[0]
                destinations = {
                    'proof': ['proof', str(number)],
                    'slip': ['slips', str(number), 'print'],
                    'return': ['slips', str(number), 'return'],
                    'edition': ['editions', str(number)],
                }
                if kind in destinations:
                    return self._dispatch(db, destinations[kind], {}, None)
            if parts == ['proof', 'new']:
                return 200, render_proof_form()
            if len(parts) == 2 and parts[0] == 'proof':
                return view_proof(db, _number(parts[1]))
            if len(parts) in (2, 3) and parts[0] == 'editions':
                if len(parts) == 2 or parts[2] == 'print':
                    return print_edition(db, _number(parts[1]), printing=len(parts) == 3)
        elif parts == ['proof']:
            return submit_proof_form(db, form)

        if len(parts) == 3:
            group, raw_number, action = parts
            number = _number(raw_number)
            if group == 'proof' and action == 'issue':
                if form is None:
                    return show_issue_form(db, number)
                return submit_issue_form(db, number, form)
            if group == 'slips' and action == 'print' and form is None:
                return print_slip(db, number)
            if group == 'slips' and action == 'return':
                if form is None:
                    return show_return_form(db, number)
                return submit_return_form(db, number, form)
            if group == 'slips' and action == 'retain' and form is not None:
                from desk.return_form import submit_retain_form
                return submit_retain_form(db, number, form)
            if group == 'slips' and action == 'hint' and form is not None:
                from desk.return_form import submit_hint_form
                return submit_hint_form(db, number, form)
        return 404, '<h1>页面不可查</h1><p>请从工作台按正式编号打开。</p>'

    def _route(self, form=None, json_body=None) -> None:
        try:
            target = urlsplit(self.path)
            parts = target.path.strip('/').split('/') if target.path.strip('/') else []
            query = parse_qs(target.query, keep_blank_values=True, max_num_fields=64, errors='strict')
        except ValueError:
            if json_body is not None:
                write_json(self, 400, {'error': '请求地址无效。'})
            else:
                self._write(400, '<h1>请求地址无效</h1>')
            return
        try:
            with closing(_connect(self.database)) as db:
                if json_body is not None:
                    status, payload = self._api_dispatch(db, parts, json_body)
                    write_json(self, status, payload)
                    return
                status, fragment = self._dispatch(db, parts, query, form)
        except ApiError as error:
            payload = {'error': str(error), **error.extra}
            write_json(self, error.status, payload)
            return
        except sqlite3.Error as error:
            self.log_error('SQLite operation failed: %s', error)
            if json_body is not None:
                write_json(self, 500, {'error': '存档操作失败，请保留原资料后从原入口重办。'})
            else:
                status, fragment = 500, '<h1>存档操作失败</h1><p>请保留原资料，稍后从原入口重办。</p>'
        if json_body is None:
            self._write(status, fragment)

    def do_GET(self) -> None:
        target = urlsplit(self.path)
        if target.path.startswith('/api/'):
            self._route(json_body=b'')
            return
        self._route()

    def do_POST(self) -> None:
        content_type = self.headers.get_content_type()
        if content_type == 'application/json':
            try:
                length = int(self.headers.get('Content-Length', '-1'))
            except ValueError:
                length = -1
            if not 0 <= length <= 262144:
                write_json(self, 400, {'error': '请求长度无效。'})
                return
            body = self.rfile.read(length)
            if len(body) != length:
                write_json(self, 400, {'error': '请求体不完整。'})
                return
            self._route(json_body=body)
            return
        if content_type != 'application/x-www-form-urlencoded':
            self._write(415, '<h1>请从网页表单提交</h1>')
            return
        try:
            length = int(self.headers.get('Content-Length', '-1'))
        except ValueError:
            length = -1
        if not 0 <= length <= 262144:
            self._write(400, '<h1>表单长度无效</h1>')
            return
        try:
            body = self.rfile.read(length)
            if len(body) != length:
                raise ValueError('Incomplete request body')
            form = parse_qs(body.decode('utf-8'), keep_blank_values=True, max_num_fields=128, errors='strict')
        except ValueError:
            self._write(400, '<h1>表单无法读取</h1>')
            return
        self._route(form)


def create_server(database: str | Path, host: str = '127.0.0.1', port: int = 8000) -> ThreadingHTTPServer:
    path = Path(database).resolve()
    initialize_store(path)
    return ThreadingHTTPServer((host, port), partial(DeskHandler, database=path))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='桥湾讲词试读工作台')
    commands = parser.add_subparsers(dest='command', required=True)
    seed = commands.add_parser('seed', help='准备或读回固定样例')
    serve = commands.add_parser('serve', help='启动网页工作台')
    for command in (seed, serve):
        command.add_argument('--db', type=Path, default=Path('bridge.sqlite3'))
    serve.add_argument('--host', default='127.0.0.1')
    serve.add_argument('--port', type=int, default=8000)
    args = parser.parse_args(argv)
    if args.command == 'seed':
        initialize_store(args.db)
        with closing(_connect(args.db)) as db:
            number = initialize_sample(db)
        print(f'样例校样 R{number} · /proof/{number}')
        return 0
    with create_server(args.db, args.host, args.port) as server:
        print(f'桥湾试读工作台 · http://{args.host}:{server.server_port}/', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
