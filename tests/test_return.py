from tests.support import DeskCase, Elements


class ReturnTests(DeskCase):
    def assert_edition(self, number, revision, slips, choices, kinds):
        status, html = self.request(f'/editions/{number}')
        self.assertEqual(status, 200)
        elements = Elements(html)
        self.assertEqual(elements.values('data-revision'), [str(revision)])
        records = elements.attributes('data-attribution')
        self.assertEqual([(int(row['data-slip']), row['data-choice'], row['data-attribution']) for row in records],
                         list(zip(slips, choices, kinds)))
        locations = {'words': ('1', '3'), 'pause': ('4', '4')}
        self.assertEqual([(row['data-segment'], row['data-start'], row['data-end']) for row in records],
                         [('Z桥段', *locations[kind]) for kind in kinds])
        self.assertIn(f"<pre data-note-for='{slips[0]}'>甲注</pre>", html)
        self.assertIn(f"<pre data-note-for='{slips[1]}'>乙注</pre>", html)

    def test_v5_waiting_lookup(self):
        revision = self.save()
        first, second = self.issue(revision)
        full, words, pause = self.choices(revision)
        for number, allowed in ((first, [full]), (second, [words, pause])):
            status, html = self.request(f'/slips/{number}/return')
            self.assertEqual(status, 200)
            elements = Elements(html)
            self.assertEqual(elements.values('data-state'), ['unreturned'])
            self.assertEqual([a['value'] for name, a in elements.elements
                              if name == 'input' and a.get('name') == 'choice'], allowed)
        status, html = self.return_form(second, revision, words, '乙注')
        self.assertEqual(status, 200)
        self.assertEqual(Elements(html).values('data-state'), ['waiting'])
        self.assertEqual(Elements(html).values('data-edition-number'), [])
        self.assertEqual(Elements(html).values('data-attribution'), [])
        self.assertEqual(self.rows('edition_snapshots'), 0)
        self.assertEqual(self.request('/editions/1')[0], 404)
        self.assertEqual(self.sql('SELECT slip_id, option_id, note FROM reading_receipts'), [(second, words, '乙注')])

    def test_v5_reverse_arrival_other_choice_tie_order_and_frozen_annotations(self):
        revision = self.save()
        full, words, pause = self.choices(revision)
        cases = ((words, False, ('pause', 'words')), (words, True, ('pause', 'words')),
                 (pause, False, ('words', 'pause')), (full, True, ('words', 'pause')))
        for second_choice, reverse, kinds in cases:
            with self.subTest(second_choice=second_choice, reverse=reverse):
                prior_editions = self.rows('edition_snapshots')
                first, second = self.issue(revision, second=[full] if second_choice == full else [words, pause])
                contents = [(first, full, '甲注'), (second, second_choice, '乙注')]
                if reverse:
                    contents.reverse()
                number, option, note = contents[0]
                status, waiting = self.return_form(number, revision, option, note)
                self.assertEqual(status, 200)
                self.assertEqual(Elements(waiting).values('data-state'), ['waiting'])
                self.assertEqual(Elements(waiting).values('data-edition-number'), [])
                self.assertEqual(self.rows('edition_snapshots'), prior_editions)
                number, option, note = contents[1]
                status, closed = self.return_form(number, revision, option, note)
                self.assertEqual(status, 200)
                self.assertEqual(Elements(closed).values('data-state'), ['closed'])
                edition = int(Elements(closed).values('data-edition-number')[0])
                self.assert_edition(edition, revision, (first, second), (full, second_choice), kinds)

    def test_v6_same_text_and_wrong_revision(self):
        revision = self.save()
        other = self.save('revised.json')
        first, _ = self.issue(revision)
        full, words, _ = self.choices(revision)
        _, candidates = self.request(f'/proof/{revision}/issue')
        self.assertEqual(candidates.count('到𠮷桥，停。'), 6)
        for version, choice, message in ((revision, words, '未获该原单授权'),
                                         (other, full, '修订与原单不符')):
            with self.subTest(version=version, choice=choice):
                status, html = self.return_form(first, version, choice)
                self.assertEqual(status, 422)
                self.assertIn(message, html)
                self.assertEqual(Elements(html).values('data-state'), ['unreturned'])
                self.assertEqual(self.rows('reading_receipts'), 0)
        status, _ = self.return_form(first, revision, full)
        self.assertEqual(status, 200)
        self.assertEqual(self.sql('SELECT option_id, note FROM reading_receipts'), [(full, '')])

    def test_v6_replay_and_changed_choice(self):
        revision = self.save()
        first, second = self.issue(revision)
        full, words, pause = self.choices(revision)
        for _ in range(2):
            status, html = self.return_form(second, revision, words, '乙注')
            self.assertEqual(status, 200)
            self.assertEqual(Elements(html).values('data-state'), ['waiting'])
        for changed, note in ((pause, '乙注'), (words, '改注')):
            status, _ = self.return_form(second, revision, changed, note)
            self.assertEqual(status, 409)
        self.assertEqual(self.sql('SELECT option_id, note FROM reading_receipts'), [(words, '乙注')])
        status, completed = self.return_form(first, revision, full, '甲注')
        self.assertEqual(status, 200)
        status, replayed = self.return_form(second, revision, words, '乙注')
        self.assertEqual(status, 200)
        replay = Elements(replayed)
        self.assertEqual(replay.values('data-state'), ['closed'])
        self.assertEqual(replay.values('data-edition-number'), Elements(completed).values('data-edition-number'))
        self.assertEqual(self.rows('reading_receipts'), 2)
        self.assertEqual(self.rows('edition_snapshots'), 1)

    def test_v5_failed_freeze_rolls_back_only_second_receipt(self):
        revision = self.save()
        first, second = self.issue(revision)
        full, words, _ = self.choices(revision)
        self.assertEqual(self.return_form(first, revision, full, '甲注')[0], 200)
        self.sql('''CREATE TRIGGER unavailable_edition BEFORE INSERT ON edition_snapshots
                    BEGIN SELECT RAISE(ABORT, 'edition store unavailable'); END''')
        self.assertEqual(self.return_form(second, revision, words, '乙注')[0], 500)
        self.assertEqual(self.sql('SELECT slip_id, option_id, note FROM reading_receipts'), [(first, full, '甲注')])
        self.assertEqual(self.rows('edition_snapshots'), 0)
        self.assertEqual(self.request('/editions/1')[0], 404)
        self.sql('DROP TRIGGER unavailable_edition')
        status, html = self.return_form(second, revision, words, '乙注')
        self.assertEqual(status, 200)
        edition = int(Elements(html).values('data-edition-number')[0])
        self.assert_edition(edition, revision, (first, second), (full, words), ('pause', 'words'))
