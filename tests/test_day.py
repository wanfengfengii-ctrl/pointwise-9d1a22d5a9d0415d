import json

from tests.support import DeskCase, Elements


class DayTests(DeskCase):
    def test_day_handover(self):
        self.assertEqual(self.seed(), '样例校样 R1 · /proof/1')
        status, proof = self.request('/proof/1')
        self.assertEqual(status, 200)
        self.assertEqual(Elements(proof).values('data-segment', tag='section'), ['Z桥段', 'A入口段'])
        self.assertIn('<q>𠮷桥</q>', proof)
        full, words, pause = self.choices(1)
        status, rejected = self.request('/proof/1/issue', {'first': [full, pause], 'second': [words, pause]})
        self.assertEqual(status, 422)
        rejected = Elements(rejected)
        conflict = [rejected.values('data-conflict-first')[0], rejected.values('data-conflict-second')[0]]
        self.assertEqual(conflict, [pause, pause])
        count_after_rejection = self.rows('slips')
        self.assertEqual(count_after_rejection, 0)

        kept = [choice for choice in rejected.checked('first') if choice != pause]
        status, confirmed = self.request('/proof/1/issue', {'first': kept, 'second': rejected.checked('second')})
        self.assertEqual(status, 201)
        links = Elements(confirmed).attributes('data-print-slip')
        self.assertEqual(len(links), 2)
        paper_options = []
        for link in links:
            status, paper = self.request(link['href'])
            self.assertEqual(status, 200)
            self.assertEqual(Elements(paper).values('data-slip-number'), [link['data-print-slip']])
            paper_options.append(Elements(paper).values('data-paper-option'))
        self.assertEqual(paper_options, [[full], [words, pause]])
        first, second = (int(link['data-print-slip']) for link in links)

        status, received = self.return_form(first, 1, paper_options[0][0], '甲注')
        self.assertEqual(status, 200)
        waiting = Elements(received).values('data-state')
        self.assertEqual(waiting, ['waiting'])
        self.assertEqual(Elements(received).values('data-edition-number'), [])
        self.assertEqual(self.request('/editions/1')[0], 404)
        status, completed = self.return_form(second, 1, paper_options[1][0], '乙注')
        self.assertEqual(status, 200)
        self.assertEqual(Elements(completed).values('data-state'), ['closed'])
        edition_link = Elements(completed).attributes('data-edition-number')[0]
        status, replay = self.return_form(first, 1, full, '甲注')
        self.assertEqual(status, 200)
        self.assertEqual(Elements(replay).values('data-edition-number'), [edition_link['data-edition-number']])
        self.assertEqual(self.rows('reading_receipts'), 2)
        self.assertEqual(self.rows('edition_snapshots'), 1)

        print_path = edition_link['href'] + '/print'
        status, original = self.request(print_path)
        self.assertEqual(status, 200)
        new = self.save('revised.json')
        self.assertNotEqual(new, 1)
        self.assertEqual(self.seed(), '样例校样 R1 · /proof/1')
        status, old = self.request(print_path)
        self.assertEqual((status, old), (200, original))
        attributions = Elements(old).attributes('data-attribution')
        actual_rows = [[int(row['data-slip']), row['data-choice'], row['data-attribution']] for row in attributions]
        expected_rows = [[first, full, 'pause'], [second, words, 'words']]
        self.assertEqual(actual_rows, expected_rows)
        self.assertIn(f"<pre data-note-for='{first}'>甲注</pre>", old)
        self.assertIn(f"<pre data-note-for='{second}'>乙注</pre>", old)
        self.assertIn('到𠮷桥，停。', old)
        self.assertNotIn('到新桥，停。', old)

        print('POINTWISE_SCENARIO ' + json.dumps({
            'case_id': 'v3.reissue_after_conflict',
            'input': {'revision': 1, 'first': [full, pause], 'second': [words, pause], 'removed': pause},
            'expected': {'conflict': [pause, pause], 'new_slips_after_rejection': 0},
            'actual': {'conflict': conflict, 'new_slips_after_rejection': count_after_rejection},
            'downstream_expected': [[full], [words, pause]],
            'downstream_actual': paper_options,
            'code_paths': ['issue/coverage.py', 'issue/pair.py', 'desk/issue_form.py', 'desk/slip_print.py'],
            'oracle': '两份仅核断句的实读无法核字词。撤掉甲的该项后，印件应逐项等于双方剩余勾选。',
        }, ensure_ascii=False))
        print('POINTWISE_SCENARIO ' + json.dumps({
            'case_id': 'v5.frozen_annotations',
            'input': {'revision': 1, 'returned': [[first, full, '甲注'], [second, words, '乙注']]},
            'expected': ['waiting'],
            'actual': waiting,
            'downstream_expected': expected_rows,
            'downstream_actual': actual_rows,
            'code_paths': ['reading/intake.py', 'reading/assignment.py', 'edition/annotations.py',
                           'edition/snapshots.py', 'edition/printout.py'],
            'oracle': '乙的实际选项只能核字词，所以甲承担断句；改稿及再建样后按原号读取相同定稿。',
        }, ensure_ascii=False))
        print(f'校样 R1 拒绝双断句组合。重办后 S{first} 核断句、S{second} 核字词。'
              f'改存 R{new} 后仍可领取原定稿 E{edition_link["data-edition-number"]}。')
