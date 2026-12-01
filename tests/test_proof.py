from tests.support import DeskCase, Elements, proof_fields


class ProofTests(DeskCase):
    def test_v1_segment_order_and_unicode_marks(self):
        revision = self.save()
        status, html = self.request(f'/proof/{revision}')
        self.assertEqual(status, 200)
        self.assertIn('桥湾社区当天路线稿', html)
        self.assertIn('志愿组来稿 · 桥段到入口', html)
        self.assertIn('到𠮷桥，停。', html)
        self.assertIn('请沿左侧进入。', html)
        elements = Elements(html)
        self.assertEqual(elements.values('data-segment', tag='section'), ['Z桥段', 'A入口段'])
        marks = elements.attributes('data-check')
        self.assertEqual([(m['data-check'], m['data-segment'], m['data-start'], m['data-end']) for m in marks],
                         [('words', 'Z桥段', '1', '3'), ('pause', 'Z桥段', '4', '4')])
        self.assertIn('<q>𠮷桥</q>', html)
        self.assertIn('<q>，</q> ｜ <q>停</q>', html)

    def test_v1_unknown_revision(self):
        status, html = self.request('/proof/99')
        self.assertEqual(status, 404)
        self.assertIn('校样不可查', html)

    def test_v2_out_of_range_and_empty_text(self):
        revision = self.save()
        original = self.request(f'/proof/{revision}')
        for field, value, error in (('pause_at', '7', '停顿位置越界'), ('text1', '', '讲词不能为空'),
                                    ('word_end', '', '整数位置')):
            with self.subTest(field=field):
                fields = proof_fields()
                fields[field] = value
                status, html = self.request('/proof', fields)
                self.assertEqual(status, 422)
                self.assertIn(error, html)
                self.assertEqual(self.rows('proof_revisions'), 1)
                self.assertEqual(self.request(f'/proof/{revision}'), original)

    def test_v2_accepts_beginning_and_end_gaps(self):
        for gap in (0, 6):
            with self.subTest(gap=gap):
                revision = self.save(pause_at=str(gap))
                status, html = self.request(f'/proof/{revision}')
                self.assertEqual(status, 200)
                self.assertEqual(Elements(html).values('data-start', tag='li'), ['1', str(gap)])
