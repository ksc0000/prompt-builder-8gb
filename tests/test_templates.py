import json, os, shutil, sys, tempfile, unittest
from collections import Counter
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import prompt as P
import templates as T

with open(os.path.join(ROOT, 'vocab.json'), encoding='utf-8') as _f:
    V = json.load(_f)


def tpl(**kw):
    t = {'title_ja': 'テスト', 'mode': 'anima', 'state': {'subject': 'f', 'age': '30s', 'chips': [
        {'cat': 'quality', 'label': '標準セット', 'tag': 'masterpiece, high score, great score, absurdres', 'en': ''},
        {'slot': 'outfit'}, {'cat': 'place', 'label': 'カフェ', 'tag': 'cafe, indoors', 'en': 'in a cafe'}]},
         'slots': {'outfit': {'label_ja': '服', 'cat': 'clothes', 'default': 'スーツ'}}}
    t.update(kw)
    return t


def export(*items):
    return json.dumps({'format': T.FORMAT, 'version': 1, 'templates': list(items)}, ensure_ascii=False).encode()


class Builtin(unittest.TestCase):
    def test_all_builtin_valid_and_build_safely(self):
        ok, errors = T.load_builtin(V)
        self.assertEqual(errors, [])
        with open(T.BUILTIN, encoding='utf-8') as f:
            raw = json.load(f)['templates']
        self.assertEqual(len(ok), len(raw))
        self.assertGreaterEqual(len(ok), 40)
        cats = Counter(t['category'] for t in ok)
        for c in ('scene', 'outfit', 'composition', 'light', 'style', 'video'):
            self.assertGreater(cats[c], 0, c)
        ids = [t['id'] for t in ok]
        self.assertEqual(len(ids), len(set(ids)))
        for t in ok:
            with self.subTest(t['id']):
                self.assertTrue(t['title_ja'] and t['title_en'])
                r = T.apply(t, {}, V)
                pos, neg = r['built']['positive'], r['built']['negative']
                self.assertRegex(pos, r'\badult\b|Every person shown is an adult')
                for w in ('child', 'loli', 'underage'):
                    self.assertIn(w, neg.split(', '))
                self.assertNotRegex(pos, r'\{|__')
                # 差し込み口をどのボタンにしても安全に組み上がる
                for name, s in t['slots'].items():
                    for item in next(c for c in V['categories'] if c['id'] == s['cat'])['items']:
                        if s.get('group') and item.get('group') != s['group']:
                            continue
                        T.apply(t, {name: item['label']}, V)

    def test_readme_scenes_are_included(self):
        ids = {t['id'] for t in T.load_builtin(V)[0]}
        for k in ('office', 'barista', 'kimono-sakura', 'hiking', 'chef', 'stage-singer', 'snow-town', 'rainy-umbrella', 'atelier',
                  'gaming-desk', 'lab', 'florist', 'woodworking', 'riverside', 'greenhouse', 'lakeside-camp'):
            self.assertIn('scene-' + k, ids)

    def test_klein_and_wan_templates(self):
        ok = {t['id']: t for t in T.load_builtin(V)[0]}
        r = T.apply(ok['scene-lab'], {}, V)
        self.assertEqual(r['mode'], 'klein')
        self.assertIn('wearing a white lab coat over a navy sweater', r['built']['positive'])
        r = T.apply(ok['video-look-back'], {}, V)
        self.assertIn('turns her head slowly to look back over her shoulder', r['built']['positive'])
        self.assertNotIn('{p}', r['built']['positive'])


class Slots(unittest.TestCase):
    def setUp(self):
        self.t = T.validate(tpl(), V)

    def test_default_vocab_item(self):
        st = T.fill(self.t, {}, V)
        self.assertEqual(st['chips'][1]['tag'], 'business suit, jacket')
        self.assertIn('business suit', T.apply(self.t, {}, V)['built']['positive'])

    def test_other_vocab_item_free_text_and_empty(self):
        self.assertEqual(T.fill(self.t, {'outfit': '着物'}, V)['chips'][1]['tag'], 'kimono')
        c = T.fill(self.t, {'outfit': 'navy blazer'}, V)['chips'][1]
        self.assertEqual((c['cat'], c['tag'], c['en']), ('clothes', 'navy blazer', 'navy blazer'))
        self.assertEqual(len(T.fill(self.t, {'outfit': ''}, V)['chips']), 2)

    def test_text_slot_in_manual_prompt(self):
        t = T.validate(tpl(mode='klein', state={'chips': [{'slot': 'outfit'}], 'manual_pos': 'A woman wearing {outfit} in a park.'},
                           slots={'outfit': {'cat': 'clothes', 'default': 'white sweater'}}), V)
        r = T.apply(t, {'outfit': 'スーツ'}, V)
        self.assertTrue(r['built']['positive'].startswith('A woman wearing business suit and a jacket in a park.')
                        or 'business suit' in r['built']['positive'])
        self.assertIn('Every person shown is an adult.', r['built']['positive'])

    def test_unknown_slot_and_blocked_value(self):
        with self.assertRaises(T.Invalid):
            T.fill(self.t, {'nope': 'x'}, V)
        with self.assertRaises(P.Blocked):
            T.apply(self.t, {'outfit': 'school uniform'}, V)

    def test_merge_replaces_only_same_category(self):
        ok = {t['id']: t for t in T.load_builtin(V)[0]}
        cur = {'mode': 'klein', **T.apply(ok['scene-office'], {}, V)['state']}
        cur['chips'] = [c for c in cur['chips'] if c['cat'] != 'quality']
        r = T.apply(ok['composition-full-body'], {}, V, cur)
        self.assertTrue(r['merged']); self.assertEqual(r['mode'], 'klein')
        cats = [c['cat'] for c in r['state']['chips']]
        self.assertEqual(cats.count('framing'), 1)
        self.assertIn('full body', [c['tag'] for c in r['state']['chips']])
        self.assertIn('business suit, jacket', [c['tag'] for c in r['state']['chips']])
        # 重ねられないモード（wan に服）は、テンプレートのモードに切り替える
        r = T.apply(ok['outfit-kimono'], {}, V, {'mode': 'wan', 'chips': []})
        self.assertFalse(r['merged']); self.assertEqual(r['mode'], 'anima')


class User(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, 'state', 'templates.json')

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_save_load_rename_delete(self):
        ui = {'mode': 'anima', 'subject': 'm', 'age': '40s', 'has_ref': False, 'manual_pos': None, 'manual_neg': None, 'scratch': '',
              'neg_presets': ['anima_quality'], 'neg_free': 'logo', 'quality_last': False, 'return_text': False,
              'chips': [{'cat': 'clothes', 'label': 'スーツ', 'tag': 'business suit, jacket', 'en': 'a business suit', 'w': 1, 'group': None},
                        {'cat': 'clothes', 'label': 'x', 'tag': 'necktie', 'en': 'necktie', 'w': 1.2},
                        {'cat': 'place', 'label': 'オフィス', 'tag': 'office, indoors', 'en': 'in an office', 'w': 1}]}
        t = T.from_ui('私のオフィス', ui, {'width': 832, 'height': 1216, 'steps': 28, 'cfg': 5.5, 'seed': 3}, ['clothes'], V)
        self.assertEqual(t['slots']['clothes']['default'], 'スーツ')
        self.assertEqual(t['state']['chips'][0], {'slot': 'clothes'})
        self.assertNotIn('seed', t['settings'])
        T.save_user(self.path, t, V)
        items = T.load_user(self.path)
        self.assertEqual([x['title_ja'] for x in items], ['私のオフィス'])
        found = T.find(t['id'], V, self.path)
        r = T.apply(found, {'clothes': '白衣'}, V)
        self.assertIn('lab coat', r['built']['positive']); self.assertIn('man in his 40s', r['built']['positive'])
        T.rename_user(self.path, t['id'], '新しい名前')
        self.assertEqual(T.load_user(self.path)[0]['title_ja'], '新しい名前')
        with self.assertRaises(P.Blocked):
            T.rename_user(self.path, t['id'], 'loli')
        T.delete_user(self.path, t['id'])
        self.assertEqual(T.load_user(self.path), [])
        with self.assertRaises(T.Invalid):
            T.delete_user(self.path, t['id'])

    def test_export_import_roundtrip(self):
        t = T.validate(tpl(), V)
        T.save_user(self.path, t, V)
        raw = json.dumps(T.export_user(self.path), ensure_ascii=False).encode()
        items, n = T.import_user(self.path, raw, V)
        self.assertEqual(n, 1); self.assertEqual(len(items), 2)
        self.assertNotEqual(items[0]['id'], items[1]['id'])

    def test_bad_imports_are_rejected(self):
        bad = [
            b'not json',
            json.dumps([tpl()]).encode(),                                   # 形式の印がない
            json.dumps({'format': T.FORMAT, 'version': 1, 'templates': [tpl()], 'extra': 1}).encode(),
            export(tpl(evil=True)),                                         # 知らない項目
            export(tpl(state={'chips': [{'cat': 'free', 'tag': 'x', 'en': 'x', 'onclick': 'alert(1)'}]})),
            export(tpl(mode='sdxl')),
            export(tpl(state={'age': '10s', 'chips': [{'cat': 'free', 'tag': 'x'}]})),
            export(tpl(state={'chips': [{'cat': 'nope', 'tag': 'x'}]})),
            export(tpl(state={'chips': [{'slot': 'missing'}]})),
            export(tpl(settings={'width': 'big'})),
            export(tpl(slots={'Bad Name': {'cat': 'clothes', 'default': ''}})),
            b'{' + b' ' * (T.IMPORT_MAX_BYTES + 1) + b'}',                  # 大きすぎ
        ]
        for raw in bad:
            with self.subTest(raw=raw[:80]):
                with self.assertRaises(P.Blocked):
                    T.import_user(self.path, raw, V)
        self.assertEqual(T.load_user(self.path), [])

    def test_blocked_terms_cannot_be_injected(self):
        attempts = [
            tpl(state={'chips': [{'cat': 'free', 'tag': 'loli', 'en': 'loli'}]}),
            tpl(state={'chips': [{'cat': 'clothes', 'label': 'ok', 'tag': 'dress', 'en': 'nude'}]}),
            tpl(state={'chips': [{'slot': 'outfit'}]}, slots={'outfit': {'cat': 'clothes', 'default': 'school uniform'}}),
            tpl(state={'chips': [], 'manual_pos': '1girl, 15 years old'}),
            tpl(state={'chips': [], 'manual_pos': 'adult, ロリ'}),
            tpl(title_ja='女子高生テンプレート'),
            tpl(state={'chips': [{'cat': 'free', 'tag': 'ｎｓｆｗ'}]}),
            tpl(state={'chips': [{'cat': 'free', 'tag': 'smile'}], 'scratch': 'naked'}),
        ]
        for t in attempts:
            with self.subTest(t=str(t)[:120]):
                with self.assertRaises(P.Blocked):
                    T.validate(t, V)
                with self.assertRaises(P.Blocked):
                    T.import_user(self.path, export(t), V)
        self.assertEqual(T.load_user(self.path), [])
        # 保存済みのファイルを書き換えても、使う時に確かめ直す
        good = T.validate(tpl(), V); good['id'] = 'u-x'
        T.save_user(self.path, good, V)
        with open(self.path, encoding='utf-8') as f:
            data = json.load(f)
        data['templates'][0]['state']['chips'].append({'cat': 'free', 'tag': 'child', 'en': 'child'})
        with open(self.path, 'w', encoding='utf-8') as f:
            json.dump(data, f)
        with self.assertRaises(P.Blocked):
            T.find('u-x', V, self.path)

    def test_age_negatives_cannot_be_removed(self):
        t = T.validate(tpl(state={'chips': [{'cat': 'free', 'tag': 'smile'}], 'neg_free': 'adult, mature female, hat',
                                  'manual_neg': 'adult, blurry'}), V)
        neg = T.apply(t, {}, V)['built']['negative'].split(', ')
        self.assertNotIn('adult', neg)
        for w in P.split_tags(P.AGE_NEGATIVE):
            self.assertIn(w, neg)


class CopyText(unittest.TestCase):
    def test_copy_text_matches_build_and_wan_settings(self):
        import server
        st = {'mode': 'wan', 'subject': 'f', 'chips': [{'cat': 'motion', 'tag': 'nod', 'en': 'nods slightly once'}], 'neg_presets': []}
        r = server.copy_text({'state': st, 'settings': {'width': 512, 'height': 896, 'steps': 20, 'cfg': 5, 'length': 49}, 'seed': -1})
        b = P.build(st, V)
        self.assertEqual((r['positive'], r['negative']), (b['positive'], b['negative']))
        lines = r['text'].split('\n')
        self.assertEqual(lines[0], 'Positive: ' + b['positive'])
        self.assertEqual(lines[1], 'Negative: ' + b['negative'])
        self.assertEqual(lines[2], 'Settings: 512x896, 49 frames, 20 steps, CFG 5, seed random')
        r = server.copy_text({'state': {**st, 'mode': 'anima', 'chips': [], 'manual_pos': 'smile'}, 'settings': {}})
        self.assertEqual(r['positive'], 'adult, smile')
        self.assertEqual(len(r['text'].split('\n')), 2)
        with self.assertRaises(P.Blocked):
            server.copy_text({'state': {**st, 'manual_pos': 'loli'}})


if __name__ == '__main__':
    unittest.main()
