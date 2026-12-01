from contextlib import closing
import json
import sqlite3

from edition.lookup import read_edition
from scripts.proof import ProofInputError
from scripts.sample import initialize_sample
from tests.support import DATA, DeskCase, Elements


class HandoverTests(DeskCase):
    def test_v7_old_edition(self):
        old = self.save()
        first, second, edition = self.close_pair(old)
        path = f'/editions/{edition}/print'
        before = self.request(path)
        self.assertEqual(before[0], 200)
        new = self.save('revised.json')
        self.assertNotEqual(new, old)
        html = self.request(f'/proof/{new}')[1]
        self.assertIn('到新桥，停。', html)
        self.assertEqual(self.request(path), before)
        original = before[1]
        self.assertIn('到𠮷桥，停。', original)
        self.assertNotIn('到新桥，停。', original)
        self.assertEqual(Elements(original).values('data-slip'), [str(first), str(second)])
        self.assertEqual(Elements(original).values('data-choice'), [f'R{old}:full', f'R{old}:words'])
        with closing(sqlite3.connect(self.database)) as reopened:
            saved = read_edition(reopened, edition)
            self.assertEqual(saved.proof.number, old)
            self.assertEqual(saved.proof.source.reference, '志愿组来稿 · 桥段到入口')
            self.assertEqual([item.note for item in saved.annotations], ['甲注', '乙注'])
        self.issue(new)

    def test_v8_seed_replay(self):
        initial = self.seed()
        self.assertEqual(initial, '样例校样 R1 · /proof/1')
        self.assertEqual(self.rows('proof_revisions'), 1)
        _, _, edition = self.close_pair(1)
        user = self.save('revised.json')
        self.assertNotEqual(user, 1)
        self.issue(user)
        user_view = self.request(f'/proof/{user}')
        old_view = self.request(f'/editions/{edition}/print')
        for _ in range(2):
            self.assertEqual(self.seed(), initial)
            self.assertEqual(self.sql('SELECT revision_id FROM sample_registry'), [(1,)])
            self.assertEqual(self.rows('proof_revisions'), 2)
            self.assertEqual(self.rows('slips'), 4)
            self.assertEqual(self.rows('reading_receipts'), 2)
            self.assertEqual(self.rows('edition_snapshots'), 1)
            self.assertEqual(self.request(f'/proof/{user}'), user_view)
            self.assertEqual(self.request(f'/editions/{edition}/print'), old_view)
        self.assertIn('到新桥，停。', user_view[1])
        self.assertIn('到𠮷桥，停。', old_view[1])

    def test_v8_invalid_sample_does_not_register(self):
        wrong = self.database.parent / 'bad-sample.json'
        sample = json.loads((DATA / 'bridge.json').read_text(encoding='utf-8'))
        sample['pause_mark'][1] = 7
        wrong.write_text(json.dumps(sample, ensure_ascii=False), encoding='utf-8')
        with closing(sqlite3.connect(self.database)) as db:
            db.execute('PRAGMA foreign_keys = ON')
            with self.assertRaisesRegex(ProofInputError, '停顿位置越界'):
                initialize_sample(db, wrong)
        self.assertEqual(self.rows('sample_registry'), 0)
        self.assertEqual(self.rows('proof_revisions'), 0)
        self.assertEqual(self.seed(), '样例校样 R1 · /proof/1')
