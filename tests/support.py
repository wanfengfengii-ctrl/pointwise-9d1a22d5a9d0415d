from contextlib import closing, redirect_stdout
from html.parser import HTMLParser
from http.client import HTTPConnection
from io import StringIO
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import urlencode
import unittest

from desk.app import create_server, main


DATA = Path(__file__).resolve().parents[1] / 'data'


class Elements(HTMLParser):
    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.elements = []
        self.feed(html)

    def handle_starttag(self, name, attributes):
        self.elements.append((name, dict(attributes)))

    def attributes(self, key, *, tag=None):
        return [attrs for name, attrs in self.elements if key in attrs and (tag is None or tag == name)]

    def values(self, key, *, tag=None):
        return [attrs[key] for attrs in self.attributes(key, tag=tag)]

    def checked(self, name):
        return [attrs['value'] for tag, attrs in self.elements
                if tag == 'input' and attrs.get('name') == name and 'checked' in attrs]


def proof_fields(fixture='bridge.json'):
    sample = json.loads((DATA / fixture).read_text(encoding='utf-8'))
    first, second = sample['segments']
    indices = {first[0]: '1', second[0]: '2'}
    word_segment, start, end = sample['word_mark']
    pause_segment, at = sample['pause_mark']
    return {
        'source': sample['source'], 'reference': sample['reference'],
        'name1': first[0], 'text1': first[1], 'name2': second[0], 'text2': second[1],
        'word_segment': indices[word_segment], 'word_start': str(start), 'word_end': str(end),
        'pause_segment': indices[pause_segment], 'pause_at': str(at),
    }


class DeskCase(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database = Path(directory.name) / 'desk.sqlite3'
        self.server = create_server(self.database, port=0)
        self.addCleanup(self.server.server_close)
        thread = Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)

    def request(self, path, form=None):
        with closing(HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)) as conn:
            if form is None:
                conn.request('GET', path)
            else:
                payload = urlencode(form, doseq=True)
                conn.request('POST', path, body=payload,
                             headers={'Content-Type': 'application/x-www-form-urlencoded'})
            response = conn.getresponse()
            return response.status, response.read().decode('utf-8')

    def api(self, method, path, payload=None):
        with closing(HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)) as conn:
            body = json.dumps(payload, ensure_ascii=False).encode('utf-8') if payload is not None else None
            headers = {'Content-Type': 'application/json'} if body is not None else {}
            conn.request(method, path, body=body, headers=headers)
            response = conn.getresponse()
            raw = response.read().decode('utf-8')
            return response.status, json.loads(raw) if raw else {}

    def sql(self, text, parameters=()):
        with closing(sqlite3.connect(self.database)) as db, db:
            return db.execute(text, parameters).fetchall()

    def rows(self, table):
        return self.sql(f'SELECT COUNT(*) FROM {table}')[0][0]

    def save(self, fixture='bridge.json', **changes):
        fields = proof_fields(fixture)
        fields.update(changes)
        status, html = self.request('/proof', fields)
        self.assertEqual(status, 201, html)
        return int(Elements(html).values('data-revision')[0])

    def seed(self):
        output = StringIO()
        with redirect_stdout(output):
            self.assertEqual(main(['seed', '--db', str(self.database)]), 0)
        return output.getvalue().strip()

    def choices(self, revision):
        return tuple(f'R{revision}:{name}' for name in ('full', 'words', 'pause'))

    def issue(self, revision, first=None, second=None):
        full, words, pause = self.choices(revision)
        status, html = self.request(f'/proof/{revision}/issue', {
            'first': [full] if first is None else first,
            'second': [words, pause] if second is None else second,
        })
        self.assertEqual(status, 201, html)
        numbers = tuple(map(int, Elements(html).values('data-issued-slip')))
        self.assertEqual(len(numbers), 2)
        return numbers

    def return_form(self, number, revision, choice, note=''):
        return self.request(f'/slips/{number}/return', {'revision': revision, 'choice': choice, 'note': note})

    def close_pair(self, revision):
        first, second = self.issue(revision)
        full, words, _ = self.choices(revision)
        status, first_return = self.return_form(first, revision, full, '甲注')
        self.assertEqual(status, 200, first_return)
        self.assertEqual(Elements(first_return).values('data-state'), ['waiting'])
        status, completed = self.return_form(second, revision, words, '乙注')
        self.assertEqual(status, 200, completed)
        self.assertEqual(Elements(completed).values('data-state'), ['closed'])
        return first, second, int(Elements(completed).values('data-edition-number')[0])
