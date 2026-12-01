from tests.support import DeskCase, Elements


class IssueTests(DeskCase):
    def test_v3_reissue_after_conflict(self):
        revision = self.save()
        full, words, pause = self.choices(revision)
        status, html = self.request(f'/proof/{revision}/issue', {'first': [full, pause], 'second': [words, pause]})
        self.assertEqual(status, 422)
        rejected = Elements(html)
        self.assertEqual(rejected.checked('first'), [full, pause])
        self.assertEqual(rejected.checked('second'), [words, pause])
        self.assertEqual(self.rows('slips'), 0)
        fields = {'first': [value for value in rejected.checked('first') if value != pause],
                  'second': rejected.checked('second')}
        status, html = self.request(f'/proof/{revision}/issue', fields)
        self.assertEqual(status, 201)
        confirmed = Elements(html)
        self.assertEqual(confirmed.values('data-issued-option'), [full, words, pause])
        links = confirmed.attributes('data-print-slip')
        self.assertEqual([entry['data-print-slip'] for entry in links], confirmed.values('data-issued-slip'))
        self.assertEqual(len(links), 2)
        for link, expected in zip(links, ([full], [words, pause])):
            status, paper = self.request(link['href'])
            self.assertEqual(status, 200)
            printed = Elements(paper)
            self.assertEqual(printed.values('data-paper-option'), expected)
            self.assertEqual(printed.values('data-slip-number'), [link['data-print-slip']])
            self.assertEqual(printed.values('data-revision'), [str(revision)])
            self.assertEqual(self.request(link['href']), (status, paper))
        self.assertEqual(self.rows('slip_pairs'), 1)
        self.assertEqual(self.rows('slips'), 2)

    def test_v3_unknown_slip(self):
        status, html = self.request('/slips/99/print')
        self.assertEqual(status, 404)
        self.assertEqual(Elements(html).values('data-paper-option'), [])

    def test_v4_pause_collision(self):
        revision = self.save()
        full, words, pause = self.choices(revision)
        status, html = self.request(f'/proof/{revision}/issue', {'first': [full, pause], 'second': [words, pause]})
        self.assertEqual(status, 422)
        elements = Elements(html)
        self.assertEqual(elements.values('data-conflict-first'), [pause])
        self.assertEqual(elements.values('data-conflict-second'), [pause])
        self.assertEqual(elements.checked('first'), [full, pause])
        self.assertEqual(elements.checked('second'), [words, pause])
        self.assertEqual(elements.values('data-issued-slip'), [])
        self.assertEqual(self.rows('slip_pairs'), 0)
        self.assertEqual(self.rows('slips'), 0)
        self.assertEqual(self.request('/slips/1/print')[0], 404)

    def test_v4_conflict_uses_submitted_order(self):
        revision = self.save()
        _, words, pause = self.choices(revision)
        status, html = self.request(f'/proof/{revision}/issue', {'first': [pause, words], 'second': [words, pause]})
        self.assertEqual(status, 422)
        elements = Elements(html)
        self.assertEqual(elements.values('data-conflict-first'), [pause])
        self.assertEqual(elements.values('data-conflict-second'), [pause])

    def test_v4_invalid_second_and_empty_selection(self):
        revision = self.save()
        full, words, _ = self.choices(revision)
        wrong = 'R999:words'
        for first, second, explanation in (([full], [words, wrong], '不属于本修订'),
                                           ([full], [], '至少勾选'), ([], [words], '至少勾选')):
            with self.subTest(first=first, second=second):
                status, html = self.request(f'/proof/{revision}/issue', {'first': first, 'second': second})
                self.assertEqual(status, 422)
                self.assertIn(explanation, html)
                elements = Elements(html)
                self.assertEqual(elements.checked('first'), first)
                self.assertEqual(elements.checked('second'), [item for item in second if item != wrong])
                self.assertEqual(elements.values('data-invalid-option'), [wrong] if wrong in second else [])
                self.assertEqual(self.rows('slips'), 0)
                self.assertEqual(self.rows('slip_pairs'), 0)

    def test_v4_write_failure_leaves_no_half_pair(self):
        revision = self.save()
        self.sql('''CREATE TRIGGER unavailable_second_slip BEFORE INSERT ON slips
                    WHEN NEW.position = 2 BEGIN SELECT RAISE(ABORT, 'paper store unavailable'); END''')
        full, words, _ = self.choices(revision)
        status, _ = self.request(f'/proof/{revision}/issue', {'first': [full], 'second': [words]})
        self.assertEqual(status, 500)
        self.assertEqual(self.rows('slips'), 0)
        self.assertEqual(self.rows('slip_pairs'), 0)
        self.sql('DROP TRIGGER unavailable_second_slip')
        self.issue(revision)
        self.assertEqual(self.rows('slips'), 2)
