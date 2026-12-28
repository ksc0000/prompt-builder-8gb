import json, os, sys, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import prompt as P
import graphs

V = json.load(open(os.path.join(ROOT, 'vocab.json'), encoding='utf-8'))


def chip(cat, label):
    for c in V['categories']:
        if c['id'] == cat:
            for i in c['items']:
                if i['label'] == label:
                    return dict(cat=cat, tag=i['tag'], en=i['en'], w=1)
    raise KeyError(label)


class Assemble(unittest.TestCase):
    def test_anima_order_weight_and_fixed_rules(self):
        st = {'mode': 'anima', 'subject': 'f', 'age': '30s', 'neg_presets': [], 'chips': [
            {**chip('eyes', '目の下のほくろ'), 'w': 1.2}, chip('place', 'カフェ'), chip('quality', '標準セット')]}
        r = P.build(st, V)
        self.assertTrue(r['positive'].startswith('masterpiece, high score, great score, absurdres, 1girl, solo, adult, mature female, woman in her 30s'))
        self.assertIn('(mole under eye:1.2)', r['positive'])
        for t in ('child', 'loli', 'shota', 'young-looking', '2girls'):
            self.assertIn(t, r['negative'].split(', '))
        st['quality_last'] = True
        self.assertTrue(P.build(st, V)['positive'].endswith('masterpiece, high score, great score, absurdres'))

    def test_two_people_not_blocked_by_single_negative(self):
        r = P.build({'mode': 'anima', 'subject': 'ff', 'chips': []}, V)
        self.assertIn('2girls', r['positive'])
        self.assertNotIn('2girls', r['negative'].split(', '))

    def test_adult_cannot_be_negated(self):
        r = P.build({'mode': 'anima', 'subject': 'm', 'chips': [], 'neg_free': 'adult, mature male, hat'}, V)
        neg = r['negative'].split(', ')
        self.assertNotIn('adult', neg); self.assertNotIn('mature male', neg); self.assertIn('hat', neg)
        self.assertIn('adult', r['positive'])

    def test_blocked_words(self):
        for bad in ('loli', 'child', 'young girl', 'school_uniform', 'nude', '15 years old', '17歳', 'ロリ', '女子高生', 'teenager', 'nsfw'):
            for mode in ('anima', 'klein', 'wan'):
                with self.assertRaises(P.Blocked, msg=bad):
                    P.build({'mode': mode, 'subject': 'f', 'chips': [{'cat': 'free', 'tag': bad, 'en': bad}]}, V)
        P.build({'mode': 'anima', 'subject': 'f', 'chips': [{'cat': 'free', 'tag': '25 years old', 'en': ''}]}, V)
        with self.assertRaises(P.Blocked):
            P.build({'mode': 'anima', 'subject': 'f', 'age': '10s', 'chips': []}, V)

    def test_every_vocab_item_passes_and_builds(self):
        for c in V['categories']:
            for mode in c['modes']:
                for i in c['items']:
                    with self.subTest(mode=mode, item=i['label']):
                        r = P.build({'mode': mode, 'subject': 'f', 'chips': [dict(cat=c['id'], tag=i['tag'], en=i['en'])]}, V)
                        self.assertNotRegex(r['positive'], r'\{|__')

    def test_klein_sentence(self):
        st = {'mode': 'klein', 'subject': 'f', 'has_ref': True, 'chips': [chip('place', '公園'), chip('expression', 'ほほえみ'), chip('framing', 'ひざ上')]}
        self.assertEqual(P.build(st, V)['positive'],
            'Draw the same adult woman from the reference image in a new scene: smiling, in a park with trees. Knees-up shot. Same anime art style. No text.')
        st['has_ref'] = False
        self.assertTrue(P.build(st, V)['positive'].startswith('An illustration of an adult woman smiling'))

    def test_wan_sentence_matches_experiment(self):
        st = {'mode': 'wan', 'subject': 'f', 'neg_presets': ['wan_quality', 'sfw'], 'chips': [
            chip('motion', '手を振る'), chip('vexpr', '笑顔'), chip('camera', '固定'), chip('vframing', 'ひざ上'), chip('vplace', '書店')]}
        self.assertEqual(P.build(st, V)['positive'],
            '1girl, the adult woman raises one hand and waves in greeting, smiling, locked-off static camera, anime illustration, cowboy shot, eye-level camera, consistent character design and outfit, clean lineart, flat colors, bookstore background')

    def test_wan_always_says_adult(self):
        breeze = {'cat': 'motion', 'tag': '__breeze__', 'en': '__breeze__', 'w': 1}
        cam = chip('camera', '寄る')
        for sub in ('f', 'm', 'ff', 'mm', 'fm'):
            for chips in ([], [breeze], [cam], [breeze, cam], [{'cat': 'free', 'tag': 'rain', 'en': 'rain', 'w': 1}]):
                r = P.build({'mode': 'wan', 'subject': sub, 'neg_presets': [], 'chips': chips}, V)
                self.assertRegex(r['positive'], r'\badult\b')

    def test_wan_camera_lead_and_return(self):
        st = {'mode': 'wan', 'subject': 'm', 'return_text': True, 'chips': [chip('motion', 'まばたき'), chip('camera', '寄る')]}
        p = P.build(st, V)['positive']
        self.assertTrue(p.startswith('Camera push-in shot, the camera moves steadily forward toward his face. 1boy, the adult man blinks'))
        self.assertIn('seamless loop', p); self.assertNotIn('static camera', p)


class Graphs(unittest.TestCase):
    def test_links_resolve(self):
        for g in (graphs.anima('p', 'n', 1, 832, 1216, 28, 5.5, 'x'), graphs.klein('p', 1, 832, 1216, 4, 'x'),
                  graphs.klein('p', 1, 832, 1216, 4, 'x', 'r.png'), graphs.wan('p', 'n', 1, 512, 896, 49, 20, 5.0, 'x', 'r.png')):
            self.assertIn('12', g)
            for n in g.values():
                for v in n['inputs'].values():
                    if isinstance(v, list):
                        self.assertIn(v[0], g)


if __name__ == '__main__':
    unittest.main()


class Manual(unittest.TestCase):
    def build(self, mode='anima', **kw):
        return P.build({'mode': mode, 'subject': 'f', 'chips': [], **kw}, V)

    def test_text_used_verbatim_and_adult_ensured(self):
        r = self.build(manual_pos='1girl, (red hair:1.3), adult,  cafe')
        self.assertEqual((r['positive'], r['added_positive']), ('1girl, (red hair:1.3), adult,  cafe', []))
        r = self.build(manual_pos='1girl, cafe')
        self.assertEqual((r['positive'], r['added_positive']), ('adult, 1girl, cafe', ['adult']))
        self.assertEqual(self.build(manual_pos='1girl, (adult:0.5)')['added_positive'], ['adult'])
        r = self.build('klein', manual_pos='A woman reads in a cafe.')
        self.assertEqual(r['positive'], 'A woman reads in a cafe. Every person shown is an adult.')

    def test_age_negatives_always_appended(self):
        r = self.build(manual_pos='adult', manual_neg='(bad hands:1.2), child, mature female')
        self.assertTrue(r['negative'].startswith('(bad hands:1.2), child, loli, shota'))
        self.assertNotIn('mature', r['negative'])
        self.assertEqual(r['removed_negative'], ['mature female'])
        self.assertIn('loli', r['added_negative']); self.assertNotIn('child', r['added_negative'])
        self.assertIn('underage', self.build(manual_pos='adult', manual_neg='')['negative'])

    def test_blocked_and_empty(self):
        for bad in ('adult, loli', 'ｌｏｌｉ', 'a child', 'ＪＫ の服', '', '   '):
            with self.assertRaises(P.Blocked, msg=repr(bad)):
                self.build(manual_pos=bad)

    def test_one_side_manual(self):
        r = P.build({'mode': 'anima', 'subject': 'f', 'chips': [chip('place', 'カフェ')], 'manual_neg': 'hat'}, V)
        self.assertIn('cafe', r['positive']); self.assertTrue(r['negative'].startswith('hat, child'))
        r = self.build(manual_pos='adult, dog', neg_presets=['sfw'])
        self.assertIn('nsfw', r['negative'])

    def test_parse_tags(self):
        r = P.parse_tags('masterpiece, 1boy, solo, adult, man in his 40s, (mole under eye:1.2), cafe, indoors, red scarf', V)
        self.assertEqual((r['subject'], r['age']), ('m', '40s'))
        self.assertEqual([(c['tag'], c['cat']) for c in r['chips']],
                         [('masterpiece', 'quality'), ('mole under eye', 'eyes'), ('cafe', 'free'), ('indoors', 'free'), ('red scarf', 'free')])
        self.assertEqual(r['chips'][1]['w'], 1.2)
        with self.assertRaises(P.Blocked):
            P.parse_tags('1girl, loli', V)


class SavedText(unittest.TestCase):
    """server：手で書いた文がジョブ・履歴・プリセットに残る（サーバーは起動しない）。"""
    def test_job_history_preset(self):
        import shutil, tempfile
        import common as C, server as S
        d = tempfile.mkdtemp(prefix='pbsrv-')
        self.addCleanup(shutil.rmtree, d, True)
        old = (C.QUEUED, S.HISTORY, S.PRESETS)
        self.addCleanup(lambda: (setattr(C, 'QUEUED', old[0]), setattr(S, 'HISTORY', old[1]), setattr(S, 'PRESETS', old[2])))
        C.QUEUED, S.HISTORY, S.PRESETS = d, os.path.join(d, 'h.txt'), os.path.join(d, 'p.txt')
        state = {'mode': 'anima', 'subject': 'f', 'chips': [], 'manual_pos': '1girl, tea', 'manual_neg': 'hat', 'scratch': 'memo'}
        ids, built = S.make_jobs({'state': state, 'seed': 3})
        job = C.read_json(os.path.join(d, ids[0] + '.json'))
        self.assertEqual(job['positive'], 'adult, 1girl, tea')
        self.assertEqual(job['added']['added_positive'], ['adult'])
        self.assertEqual(job['ui_state']['manual_pos'], '1girl, tea')
        self.assertEqual(C.read_json(S.HISTORY)[0]['state']['manual_neg'], 'hat')
        self.assertEqual(S.preset({'name': 'a', 'state': state})['a']['scratch'], 'memo')
