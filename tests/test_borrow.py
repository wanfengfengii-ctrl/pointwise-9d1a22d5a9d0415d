from tests.support import DeskCase, Elements


class BorrowApiTests(DeskCase):
    def _pair(self, revision, first, second, *, borrow=True):
        payload = {'first': first, 'second': second}
        if borrow:
            payload['borrow'] = True
        status, data = self.api('POST', f'/api/proof/{revision}/issue', payload)
        self.assertEqual(status, 201, data)
        return revision, data

    def _issue_sample_pair(self, first_names=('full',), second_names=('words', 'pause', 'full')):
        revision = self.save()
        full, words, pause = self.choices(revision)
        ids = {'full': full, 'words': words, 'pause': pause}
        revision, data = self._pair(revision, [ids[name] for name in first_names],
                                    [ids[name] for name in second_names])
        a, b = data['slips']
        return revision, a, b

    def _a_returns(self, revision, a, choice='full'):
        full, words, pause = self.choices(revision)
        choice_id = {'full': full, 'words': words, 'pause': pause}[choice]
        status, data = self.api('POST', f'/api/slips/{a}/return', {
            'revision': revision, 'choice': choice_id, 'note': '甲整句',
            'words_note': '甲：桥名中的字保留。', 'pause_note': '甲：逗号后稍停。',
        })
        self.assertEqual(status, 200, data)

    def test_issue_borrow_flag_defaults_off_and_is_echoed(self):
        revision = self.save()
        full, words, pause = self.choices(revision)
        status, data = self.api('POST', f'/api/proof/{revision}/issue',
                                {'first': [full], 'second': [words, pause]})
        self.assertEqual(status, 201)
        self.assertEqual(data['borrow'], False)
        self.assertEqual(len(data['slips']), 2)
        status, view = self.api('GET', f"/api/slips/{data['slips'][1]}/return")
        self.assertEqual(status, 200)
        self.assertNotIn('policy', view)
        status, data = self.api('POST', f'/api/proof/{revision}/issue',
                                {'first': [full], 'second': [words, pause], 'borrow': True})
        self.assertEqual(status, 201)
        self.assertEqual(data['borrow'], True)
        status, view = self.api('GET', f"/api/slips/{data['slips'][1]}/return")
        self.assertEqual(status, 200)
        self.assertEqual(view['policy'], 'at_return')
        self.assertIsNone(view['retained'])
        self.assertIsNone(view['opened_kind'])
        self.assertEqual(view['eligible'], {})

    def test_view_eligible_after_a_return_and_hint_text_hidden_until_open(self):
        revision, a, b = self._issue_sample_pair()
        self._a_returns(revision, a)
        full, words, pause = self.choices(revision)
        status, view = self.api('GET', f'/api/slips/{b}/return')
        self.assertEqual(status, 200)
        self.assertEqual(view['state'], 'waiting')
        self.assertEqual(view['eligible'], {
            words: ['words'], pause: ['pause'], full: ['pause', 'words'],
        })
        self.assertEqual(view['blocked'], {})
        self.assertNotIn('hint', view)

    def test_retain_rules(self):
        revision, a, b = self._issue_sample_pair(second_names=('words', 'pause'))
        full, words, pause = self.choices(revision)
        # 乙单选项不含 full，但留存项以核对项为准；words/pause 可留
        status, data = self.api('POST', f'/api/slips/{b}/retain', {'kind': 'words', 'note': 'W0'})
        self.assertEqual(status, 200, data)
        self.assertEqual(data, {'kind': 'words', 'note': 'W0'})
        # 每对只留一项
        status, data = self.api('POST', f'/api/slips/{b}/retain', {'kind': 'pause', 'note': 'P0'})
        self.assertEqual(status, 409, data)
        self.assertNotIn('hint', data)
        # 无效项 422
        status, data = self.api('POST', f'/api/slips/{b}/retain', {'kind': 'gap', 'note': 'X'})
        self.assertEqual(status, 422, data)
        # 甲单不能办留存
        status, data = self.api('POST', f'/api/slips/{a}/retain', {'kind': 'words', 'note': 'W0'})
        self.assertEqual(status, 422, data)
        # 开放后不能再留存
        self._a_returns(revision, a)
        status, data = self.api('POST', f'/api/slips/{b}/hint', {'kind': 'words'})
        self.assertEqual(status, 200)
        status, data = self.api('POST', f'/api/slips/{b}/retain', {'kind': 'words', 'note': 'W0改'})
        self.assertEqual(status, 409, data)

    def test_hint_requires_a_reading_one_kind_only_and_reopens_same(self):
        revision, a, b = self._issue_sample_pair()
        full, words, pause = self.choices(revision)
        # 甲未交：409 且无正文
        status, data = self.api('POST', f'/api/slips/{b}/hint', {'kind': 'words'})
        self.assertEqual(status, 409, data)
        self.assertNotIn('hint', data)
        self.assertEqual(data['opened_kind'], None)
        self._a_returns(revision, a)
        status, data = self.api('POST', f'/api/slips/{b}/hint', {'kind': 'words'})
        self.assertEqual(status, 200)
        self.assertEqual(data['kind'], 'words')
        self.assertEqual(data['hint'], '甲：桥名中的字保留。')
        self.assertEqual(data['policy'], 'at_return')
        # 每对只开一项
        status, data = self.api('POST', f'/api/slips/{b}/hint', {'kind': 'pause'})
        self.assertEqual(status, 409, data)
        self.assertNotIn('hint', data)
        # 同项重开复领原提示
        status, data = self.api('POST', f'/api/slips/{b}/hint', {'kind': 'words'})
        self.assertEqual(status, 200)
        self.assertEqual(data['hint'], '甲：桥名中的字保留。')

    def test_unretained_borrow_words_return_conflicts_then_pause_closes(self):
        revision, a, b = self._issue_sample_pair(second_names=('words', 'pause'))
        full, words, pause = self.choices(revision)
        self._a_returns(revision, a)
        status, opened = self.api('POST', f'/api/slips/{b}/hint', {'kind': 'words'})
        self.assertEqual(status, 200)
        # 开提示前的旧表单只交字词 -> 409，无定稿
        status, conflict = self.api('POST', f'/api/slips/{b}/return', {
            'revision': revision, 'choice': words, 'words_note': 'W1',
        })
        self.assertEqual(status, 409, conflict)
        self.assertNotIn('hint', conflict)
        self.assertEqual(conflict['opened_kind'], 'words')
        self.assertIn(words, conflict['blocked'])
        self.assertEqual(conflict['eligible'], {pause: ['pause']})
        self.assertIsNone(conflict['edition_number'])
        self.assertEqual(self.rows('edition_snapshots'), 0)
        # 改交仅断句：甲核字词、乙核断句
        status, done = self.api('POST', f'/api/slips/{b}/return', {
            'revision': revision, 'choice': pause, 'pause_note': '乙P',
        })
        self.assertEqual(status, 200, done)
        self.assertEqual(done['state'], 'closed')
        edition = done['edition_number']
        status, snap = self.api('GET', f'/api/editions/{edition}')
        self.assertEqual(status, 200)
        self.assertEqual([(row['slip_number'], row['kind'], row['source']) for row in snap['annotations']],
                         [(a, 'words', 'return'), (b, 'pause', 'return')])

    def test_retained_note_is_adopted_and_later_note_ignored(self):
        revision, a, b = self._issue_sample_pair()
        full, words, pause = self.choices(revision)
        status, _ = self.api('POST', f'/api/slips/{b}/retain',
                             {'kind': 'words', 'note': 'W0：乙在借看前已核过桥名。'})
        self.assertEqual(status, 200)
        self._a_returns(revision, a)
        status, opened = self.api('POST', f'/api/slips/{b}/hint', {'kind': 'words'})
        self.assertEqual(status, 200, opened)
        # 交件时再确认乙承担字词，另填 W1
        status, done = self.api('POST', f'/api/slips/{b}/return', {
            'revision': revision, 'choice': words, 'take': 'words',
            'words_note': 'W1：乙交件时的字词意见。',
        })
        self.assertEqual(status, 200, done)
        self.assertEqual(done['state'], 'closed')
        status, snap = self.api('GET', f"/api/editions/{done['edition_number']}")
        words_row = next(row for row in snap['annotations'] if row['slip_number'] == b)
        self.assertEqual(words_row['kind'], 'words')
        self.assertEqual(words_row['option_id'], words)
        self.assertEqual(words_row['note'], 'W0：乙在借看前已核过桥名。')
        self.assertEqual(words_row['source'], 'retained')
        # 重开复领，定稿按原号可查
        status, reopen = self.api('POST', f'/api/slips/{b}/hint', {'kind': 'words'})
        self.assertEqual(status, 200, reopen)
        self.assertEqual(reopen['hint'], '甲：桥名中的字保留。')
        status, again = self.api('GET', f"/api/editions/{done['edition_number']}")
        self.assertEqual(again, snap)

    def test_at_hint_policy_locks_division(self):
        revision, a, b = self._issue_sample_pair()
        full, words, pause = self.choices(revision)
        status, _ = self.api('POST', f'/api/slips/{b}/retain', {'kind': 'words', 'note': 'W0'})
        self.assertEqual(status, 200)
        self._a_returns(revision, a)
        # 开放时锁定乙核字词
        status, opened = self.api('POST', f'/api/slips/{b}/hint',
                                  {'kind': 'words', 'take': 'words'})
        self.assertEqual(status, 200, opened)
        status, view = self.api('GET', f'/api/slips/{b}/return')
        self.assertEqual(view['policy'], 'at_hint')
        self.assertEqual(view['locked_take'], 'words')
        self.assertIn(pause, view['blocked'])
        self.assertNotIn(pause, view['eligible'])
        # 旧页交断句已失资格 -> 409
        status, conflict = self.api('POST', f'/api/slips/{b}/return', {
            'revision': revision, 'choice': pause, 'pause_note': '乙P',
        })
        self.assertEqual(status, 409, conflict)
        self.assertEqual(self.rows('edition_snapshots'), 0)
        # 锁定方向可结稿
        status, done = self.api('POST', f'/api/slips/{b}/return', {
            'revision': revision, 'choice': words, 'words_note': 'W1',
        })
        self.assertEqual(status, 200, done)
        self.assertEqual(done['state'], 'closed')

    def test_at_hint_take_must_be_feasible_and_need_retain(self):
        revision, a, b = self._issue_sample_pair(second_names=('words', 'pause'))
        full, words, pause = self.choices(revision)
        self._a_returns(revision, a)
        # 未留存却锁乙核已开字词项 -> 409，开放不落存
        status, conflict = self.api('POST', f'/api/slips/{b}/hint',
                                    {'kind': 'words', 'take': 'words'})
        self.assertEqual(status, 409, conflict)
        self.assertNotIn('hint', conflict)
        status, view = self.api('GET', f'/api/slips/{b}/return')
        self.assertIsNone(view['opened_kind'])

    def test_no_opening_behaves_like_normal_return(self):
        revision, a, b = self._issue_sample_pair()
        full, words, pause = self.choices(revision)
        self._a_returns(revision, a)
        status, done = self.api('POST', f'/api/slips/{b}/return', {
            'revision': revision, 'choice': words, 'words_note': '乙W', 'note': '乙整句',
        })
        self.assertEqual(status, 200, done)
        self.assertEqual(done['state'], 'closed')
        status, snap = self.api('GET', f"/api/editions/{done['edition_number']}")
        self.assertEqual({row['source'] for row in snap['annotations']}, {'return'})
        b_row = next(row for row in snap['annotations'] if row['slip_number'] == b)
        self.assertEqual(b_row['note'], '乙W')

    def test_both_full_retainless_pause_hint_still_closes(self):
        revision, a, b = self._issue_sample_pair(first_names=('full',), second_names=('full',))
        full, words, pause = self.choices(revision)
        self._a_returns(revision, a)
        status, opened = self.api('POST', f'/api/slips/{b}/hint', {'kind': 'pause'})
        self.assertEqual(status, 200, opened)
        # 乙交整句：甲须承担断句（已开项无留存），乙承担字词
        status, done = self.api('POST', f'/api/slips/{b}/return', {
            'revision': revision, 'choice': full, 'words_note': '乙W', 'pause_note': '乙P',
        })
        self.assertEqual(status, 200, done)
        self.assertEqual(done['state'], 'closed')
        status, snap = self.api('GET', f"/api/editions/{done['edition_number']}")
        self.assertEqual([(row['slip_number'], row['kind']) for row in snap['annotations']],
                         [(a, 'pause'), (b, 'words')])

    def test_replay_and_changed_return_after_borrow(self):
        revision, a, b = self._issue_sample_pair()
        full, words, pause = self.choices(revision)
        self._a_returns(revision, a)
        status, _ = self.api('POST', f'/api/slips/{b}/hint', {'kind': 'words'})
        self.assertEqual(status, 200)
        body = {'revision': revision, 'choice': pause, 'pause_note': '乙P'}
        status, first = self.api('POST', f'/api/slips/{b}/return', body)
        self.assertEqual(status, 200, first)
        # 同件重投 200
        status, replay = self.api('POST', f'/api/slips/{b}/return', body)
        self.assertEqual(status, 200, replay)
        self.assertEqual(replay['edition_number'], first['edition_number'])
        # 改报 409
        changed = dict(body, pause_note='改注')
        status, conflict = self.api('POST', f'/api/slips/{b}/return', changed)
        self.assertEqual(status, 409, conflict)
        self.assertEqual(self.rows('reading_receipts'), 2)
        self.assertEqual(self.rows('edition_snapshots'), 1)

    def test_reopen_after_close_and_unknown_edition_404(self):
        revision, a, b = self._issue_sample_pair()
        full, words, pause = self.choices(revision)
        self._a_returns(revision, a)
        status, _ = self.api('POST', f'/api/slips/{b}/retain', {'kind': 'words', 'note': 'W0'})
        self.assertEqual(status, 200)
        status, _ = self.api('POST', f'/api/slips/{b}/hint', {'kind': 'words'})
        self.assertEqual(status, 200)
        status, done = self.api('POST', f'/api/slips/{b}/return', {
            'revision': revision, 'choice': words, 'words_note': 'W1',
        })
        self.assertEqual(status, 200)
        edition = done['edition_number']
        # 结册后同项重开可续办复领
        status, reopen = self.api('POST', f'/api/slips/{b}/hint', {'kind': 'words'})
        self.assertEqual(status, 200, reopen)
        self.assertEqual(reopen['hint'], '甲：桥名中的字保留。')
        # 结册后首开别的项仍被拒
        status, conflict = self.api('POST', f'/api/slips/{b}/hint', {'kind': 'pause'})
        self.assertEqual(status, 409, conflict)
        status, missing = self.api('GET', '/api/editions/999')
        self.assertEqual(status, 404, missing)

    def test_opening_without_any_feasible_division_conflicts(self):
        revision = self.save()
        full, words, pause = self.choices(revision)
        revision, data = self._pair(revision, [full], [pause])
        a, b = data['slips']
        self._a_returns(revision, a)
        # 乙单仅断句、未留存即开断句：唯一分工被留存规则阻断，开放本身 409
        status, conflict = self.api('POST', f'/api/slips/{b}/hint', {'kind': 'pause'})
        self.assertEqual(status, 409, conflict)
        self.assertNotIn('hint', conflict)
        status, view = self.api('GET', f'/api/slips/{b}/return')
        self.assertIsNone(view['opened_kind'])
        self.assertEqual(self.rows('edition_snapshots'), 0)
        # 先留存后同一开放即成立并可结稿
        status, _ = self.api('POST', f'/api/slips/{b}/retain', {'kind': 'pause', 'note': 'P0'})
        self.assertEqual(status, 200)
        status, opened = self.api('POST', f'/api/slips/{b}/hint', {'kind': 'pause'})
        self.assertEqual(status, 200, opened)
        status, done = self.api('POST', f'/api/slips/{b}/return', {
            'revision': revision, 'choice': pause, 'pause_note': 'P1',
        })
        self.assertEqual(status, 200, done)
        self.assertEqual(done['state'], 'closed')

    def test_retain_idempotent_but_single_kind_only(self):
        revision, a, b = self._issue_sample_pair(second_names=('words', 'pause'))
        status, first = self.api('POST', f'/api/slips/{b}/retain', {'kind': 'words', 'note': 'W0'})
        self.assertEqual(status, 200)
        # 完全相同的留存可重复提交
        status, again = self.api('POST', f'/api/slips/{b}/retain', {'kind': 'words', 'note': 'W0'})
        self.assertEqual(status, 200)
        self.assertEqual(again, first)
        # 改文字即被拒
        status, conflict = self.api('POST', f'/api/slips/{b}/retain', {'kind': 'words', 'note': 'W0改'})
        self.assertEqual(status, 409, conflict)
        status, view = self.api('GET', f'/api/slips/{b}/return')
        self.assertEqual(view['retained'], {'kind': 'words', 'note': 'W0'})

    def test_borrow_endpoints_reject_a_slip_and_plain_pairs(self):
        revision, a, b = self._issue_sample_pair()
        # 甲单不能留存/开放
        status, data = self.api('POST', f'/api/slips/{a}/retain', {'kind': 'words', 'note': 'W0'})
        self.assertEqual(status, 422, data)
        status, data = self.api('POST', f'/api/slips/{a}/hint', {'kind': 'words'})
        self.assertEqual(status, 422, data)
        # 普通对的乙单同样拒绝
        full, words, pause = self.choices(revision)
        status, plain = self.api('POST', f'/api/proof/{revision}/issue',
                                 {'first': [full], 'second': [words, pause]})
        self.assertEqual(status, 201)
        plain_b = plain['slips'][1]
        status, data = self.api('POST', f'/api/slips/{plain_b}/retain', {'kind': 'words', 'note': 'W0'})
        self.assertEqual(status, 422, data)
        status, data = self.api('POST', f'/api/slips/{plain_b}/hint', {'kind': 'words'})
        self.assertEqual(status, 422, data)
        status, view = self.api('GET', f'/api/slips/{plain_b}/return')
        self.assertEqual(status, 200)
        self.assertNotIn('opened_kind', view)

    def test_at_return_keeps_both_divisions_open_until_return(self):
        revision, a, b = self._issue_sample_pair()
        full, words, pause = self.choices(revision)
        self._a_returns(revision, a)
        status, _ = self.api('POST', f'/api/slips/{b}/retain', {'kind': 'words', 'note': 'W0'})
        self.assertEqual(status, 200)
        # 交件时确定规则：开放字词但不锁定，字词与断句两条分工都仍可办
        status, opened = self.api('POST', f'/api/slips/{b}/hint', {'kind': 'words'})
        self.assertEqual(status, 200, opened)
        status, view = self.api('GET', f'/api/slips/{b}/return')
        self.assertEqual(view['policy'], 'at_return')
        self.assertIsNone(view['locked_take'])
        self.assertIn(words, view['eligible'])
        self.assertIn(pause, view['eligible'])
        # 省略 take 沿用原归责顺位（优先乙核断句）
        status, done = self.api('POST', f'/api/slips/{b}/return', {
            'revision': revision, 'choice': full, 'words_note': '乙W', 'pause_note': '乙P',
        })
        self.assertEqual(status, 200, done)
        status, snap = self.api('GET', f"/api/editions/{done['edition_number']}")
        b_row = next(row for row in snap['annotations'] if row['slip_number'] == b)
        self.assertEqual(b_row['kind'], 'pause')
        self.assertEqual(b_row['source'], 'return')


class BorrowWebTests(DeskCase):
    def test_web_borrow_round_and_print_sources(self):
        revision = self.save()
        full, words, pause = self.choices(revision)
        status, html = self.request(f'/proof/{revision}/issue', {
            'first': [full], 'second': [words, pause, full], 'borrow': ['1'],
        })
        self.assertEqual(status, 201, html)
        numbers = Elements(html).values('data-issued-slip')
        a, b = map(int, numbers)
        self.assertEqual(Elements(html).values('data-borrow-enabled'), ['1'])
        # 甲分项实读
        status, _ = self.request(f'/slips/{a}/return', {
            'revision': revision, 'choice': full, 'note': '甲整句',
        })
        self.assertEqual(status, 200)
        # 乙页：留存面板与开放面板，暂无正文
        status, page = self.request(f'/slips/{b}/return')
        self.assertEqual(status, 200)
        self.assertIn("data-retain-panel", page)
        self.assertIn("data-hint-panel", page)
        self.assertNotIn('data-hint-body', page)
        # 留存 W0
        status, page = self.request(f'/slips/{b}/retain', {'kind': 'words', 'note': 'W0纸单留存'})
        self.assertEqual(status, 200, page)
        self.assertEqual(Elements(page).values('data-retained-kind'), ['words'])
        # 开放字词提示，正文只在成功后出现
        status, page = self.request(f'/slips/{b}/hint', {'kind': 'words'})
        self.assertEqual(status, 200, page)
        self.assertEqual(Elements(page).values('data-opened-kind'), ['words'])
        self.assertIn('data-hint-body', page)
        self.assertIn('甲整句', page)
        # 规则说明
        self.assertEqual(Elements(page).values('data-policy'), ['at_return'])
        # 交件表单显示可办选项与分工
        eligible = Elements(page).values('data-eligible-option')
        self.assertEqual(set(eligible), {words, pause, full})
        # 乙交字词并在交件时确认分工；定稿取留存 W0
        status, page = self.request(f'/slips/{b}/return', {
            'revision': revision, 'choice': words, 'take': 'words',
            'words_note': 'W1交件意见', 'pause_note': '', 'note': '',
        })
        self.assertEqual(status, 200, page)
        edition = int(Elements(page).values('data-edition-number')[0])
        status, printed = self.request(f'/editions/{edition}/print')
        self.assertEqual(status, 200, printed)
        sources = Elements(printed).values('data-source')
        self.assertEqual(sorted(sources), ['retained', 'return'])
        self.assertIn('W0纸单留存', printed)
        self.assertNotIn('W1交件意见', printed)
        self.assertIn('意见出处：开放前留存（retained）', printed)
        self.assertIn('意见出处：实际回件（return）', printed)

    def test_web_conflict_page_shows_situation_and_no_hint_body(self):
        revision = self.save()
        full, words, pause = self.choices(revision)
        status, html = self.request(f'/proof/{revision}/issue', {
            'first': [full], 'second': [words, pause], 'borrow': ['1'],
        })
        self.assertEqual(status, 201)
        a, b = map(int, Elements(html).values('data-issued-slip'))
        self.request(f'/slips/{a}/return', {'revision': revision, 'choice': full, 'note': '甲'})
        status, _ = self.request(f'/slips/{b}/hint', {'kind': 'words'})
        self.assertEqual(status, 200)
        status, page = self.request(f'/slips/{b}/return', {
            'revision': revision, 'choice': words, 'words_note': 'W1',
        })
        self.assertEqual(status, 409)
        self.assertIn(f"data-blocked-option='{words}'", page)
        self.assertIn('现无此项留存', page)
        self.assertNotIn('data-hint-body', page)
        self.assertEqual(self.rows('edition_snapshots'), 0)

    def test_plain_issue_has_no_borrow_panels(self):
        revision = self.save()
        full, words, pause = self.choices(revision)
        status, html = self.request(f'/proof/{revision}/issue',
                                    {'first': [full], 'second': [words, pause]})
        self.assertEqual(status, 201)
        self.assertEqual(Elements(html).values('data-borrow-enabled'), ['0'])
        b = int(Elements(html).values('data-issued-slip')[1])
        status, page = self.request(f'/slips/{b}/return')
        self.assertEqual(status, 200)
        self.assertNotIn('data-retain-panel', page)
        self.assertNotIn('data-hint-panel', page)
