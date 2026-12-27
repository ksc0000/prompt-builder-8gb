"""テンプレート：画面の状態（モード・ボタン・自由入力・否定・設定）を名前つきで保存して呼び出す。

テンプレートは「画面の状態」を作るだけで、プロンプトは必ず prompt.build() を通して作る。
読み込み・保存・取り込みのたびに、差し込み口（スロット）を既定値で埋めて prompt.build() を通し、
使えない言葉が入ったテンプレートは受け付けない（安全の決まりを避ける道にはならない）。
"""
import copy, json, os, re, time, uuid
import prompt as P

ROOT = os.path.dirname(os.path.abspath(__file__))
BUILTIN = os.path.join(ROOT, 'templates', 'builtin.json')
MODES = ('anima', 'klein', 'wan')
CATEGORIES = [
    {'id': 'scene', 'label_ja': '人物の場面', 'label_en': 'Scenes'},
    {'id': 'outfit', 'label_ja': '衣装', 'label_en': 'Outfits'},
    {'id': 'composition', 'label_ja': '構図', 'label_en': 'Composition'},
    {'id': 'light', 'label_ja': '光と時間', 'label_en': 'Light & time'},
    {'id': 'style', 'label_ja': '画風', 'label_en': 'Art style'},
    {'id': 'video', 'label_ja': '動画', 'label_en': 'Video'},
    {'id': 'user', 'label_ja': 'マイテンプレート', 'label_en': 'My templates'},
]
CATEGORY_IDS = {c['id'] for c in CATEGORIES}

TEMPLATE_KEYS = {'id', 'title_ja', 'title_en', 'category', 'mode', 'merge', 'note_ja', 'state', 'settings', 'slots', 'created'}
STATE_KEYS = {'subject', 'age', 'chips', 'neg_presets', 'neg_free', 'quality_last', 'return_text', 'manual_pos', 'manual_neg', 'scratch'}
CHIP_KEYS = {'cat', 'label', 'tag', 'en', 'group', 'w'}
SLOT_KEYS = {'label_ja', 'label_en', 'cat', 'group', 'default'}
SETTING_KEYS = {'width': (int, 256, 2048), 'height': (int, 256, 2048), 'steps': (int, 1, 100), 'cfg': (float, 0.0, 30.0),
                'length': (int, 1, 999), 'pingpong': (bool, None, None)}
SLOT_NAME = re.compile(r'[a-z][a-z0-9_]{0,23}')
IMPORT_MAX_BYTES = 256 * 1024
MAX_TEMPLATES = 300
MAX_CHIPS = 60
MAX_SLOTS = 8
FORMAT = 'prompt-builder-templates'


class Invalid(P.Blocked):
    """テンプレートの書き方の誤り（使えない言葉は P.Blocked のまま）。"""


def _need(cond, msg):
    if not cond:
        raise Invalid(msg)


def _str(v, name, limit, empty=True):
    _need(isinstance(v, str), f'{name} は文字列にしてください')
    _need(len(v) <= limit, f'{name} が長すぎます（{limit} 文字まで）')
    _need(empty or v.strip(), f'{name} が空です')
    return v


def _cats(vocab, mode):
    out = {c['id']: c for c in vocab.get('categories', []) if mode in c.get('modes', [])}
    return out


def _cat_ok(cat, vocab, mode):
    return cat == 'free' or cat in _cats(vocab, mode)


def default_negatives(vocab, mode):
    return [p['id'] for p in vocab.get('negative_presets', []) if p.get('default') and mode in p.get('modes', [])]


def fresh_state(vocab, mode):
    return {'subject': 'f', 'age': '', 'chips': [], 'neg_presets': default_negatives(vocab, mode), 'neg_free': '',
            'quality_last': False, 'return_text': False, 'manual_pos': None, 'manual_neg': None, 'scratch': ''}


# ---- 書き方の確認 ----
def _check_chip(c, vocab, mode, slots, where):
    _need(isinstance(c, dict), f'{where}: ボタンの書き方が不正です')
    if 'slot' in c:
        _need(set(c) == {'slot'}, f'{where}: 差し込み口のボタンには slot だけを書きます')
        _need(c['slot'] in slots, f'{where}: 差し込み口「{c["slot"]}」が slots にありません')
        return {'slot': c['slot']}
    extra = set(c) - CHIP_KEYS
    _need(not extra, f'{where}: 知らない項目があります: {", ".join(sorted(extra))}')
    cat = _str(c.get('cat'), f'{where}.cat', 40, empty=False)
    _need(_cat_ok(cat, vocab, mode), f'{where}: カテゴリ「{cat}」は {mode} では使えません')
    tag = _str(c.get('tag', ''), f'{where}.tag', 400)
    en = _str(c.get('en', ''), f'{where}.en', 400)
    _need(tag.strip() or en.strip(), f'{where}: tag か en を入れてください')
    label = _str(c.get('label', '') or tag or en, f'{where}.label', 120)
    out = {'cat': cat, 'label': label, 'tag': tag or en, 'en': en or tag}
    if c.get('group') is not None:
        out['group'] = _str(c['group'], f'{where}.group', 40)
    w = c.get('w', 1)
    _need(isinstance(w, (int, float)) and not isinstance(w, bool) and 0.5 <= w <= 1.6, f'{where}: 強さは 0.5〜1.6 です')
    out['w'] = w
    return out


def _check_slots(slots, vocab, mode):
    if slots is None:
        return {}
    _need(isinstance(slots, dict), 'slots の書き方が不正です')
    _need(len(slots) <= MAX_SLOTS, f'差し込み口は {MAX_SLOTS} 個までです')
    out = {}
    for name, d in slots.items():
        _need(isinstance(name, str) and SLOT_NAME.fullmatch(name), f'差し込み口の名前「{name}」は英小文字・数字・_ にしてください')
        _need(isinstance(d, dict), f'差し込み口「{name}」の書き方が不正です')
        extra = set(d) - SLOT_KEYS
        _need(not extra, f'差し込み口「{name}」に知らない項目があります: {", ".join(sorted(extra))}')
        cat = _str(d.get('cat'), f'slots.{name}.cat', 40, empty=False)
        _need(_cat_ok(cat, vocab, mode), f'差し込み口「{name}」のカテゴリ「{cat}」は {mode} では使えません')
        s = {'cat': cat, 'label_ja': _str(d.get('label_ja') or name, f'slots.{name}.label_ja', 40),
             'label_en': _str(d.get('label_en') or name, f'slots.{name}.label_en', 40),
             'default': _str(d.get('default', ''), f'slots.{name}.default', 300)}
        if d.get('group') is not None:
            s['group'] = _str(d['group'], f'slots.{name}.group', 40)
        for k in ('label_ja', 'label_en', 'default'):
            P.check_positive(s[k])
        out[name] = s
    return out


def _check_settings(s):
    if s is None:
        return {}
    _need(isinstance(s, dict), 'settings の書き方が不正です')
    extra = set(s) - set(SETTING_KEYS)
    _need(not extra, f'settings に知らない項目があります: {", ".join(sorted(extra))}')
    out = {}
    for k, v in s.items():
        typ, lo, hi = SETTING_KEYS[k]
        if typ is bool:
            _need(isinstance(v, bool), f'settings.{k} は true / false です')
        else:
            _need(isinstance(v, (int, float)) and not isinstance(v, bool) and lo <= v <= hi, f'settings.{k} が範囲の外です')
            v = typ(v)
        out[k] = v
    return out


def _check_state(st, vocab, mode, slots):
    _need(isinstance(st, dict), 'state の書き方が不正です')
    extra = set(st) - STATE_KEYS
    _need(not extra, f'state に知らない項目があります: {", ".join(sorted(extra))}')
    out = {}
    if 'subject' in st:
        _need(st['subject'] in P.SUBJECTS, '人物の指定が不正です')
        out['subject'] = st['subject']
    if 'age' in st:
        _need(st['age'] in P.AGES, '年齢層は大人だけです（20s〜60s か空）')
        out['age'] = st['age']
    chips = st.get('chips', [])
    _need(isinstance(chips, list) and len(chips) <= MAX_CHIPS, f'ボタンは {MAX_CHIPS} 個までのリストにしてください')
    out['chips'] = [_check_chip(c, vocab, mode, slots, f'chips[{i}]') for i, c in enumerate(chips)]
    if 'neg_presets' in st:
        ids = {p['id'] for p in vocab.get('negative_presets', []) if mode in p.get('modes', [])}
        np_ = st['neg_presets']
        _need(isinstance(np_, list) and all(isinstance(x, str) and x in ids for x in np_), '否定の定型の指定が不正です')
        out['neg_presets'] = list(dict.fromkeys(np_))
    if 'neg_free' in st:
        out['neg_free'] = _str(st['neg_free'], 'neg_free', 1000)
    for k in ('quality_last', 'return_text'):
        if k in st:
            _need(isinstance(st[k], bool), f'{k} は true / false です')
            out[k] = st[k]
    for k in ('manual_pos', 'manual_neg'):
        if st.get(k) is not None:
            out[k] = _str(st[k], k, P.MANUAL_LIMIT)
    if 'scratch' in st:
        out['scratch'] = _str(st['scratch'], 'scratch', P.MANUAL_LIMIT)
        if out['scratch'].strip():
            P.check_positive(out['scratch'])
    return out


def validate(t, vocab, builtin=False):
    """テンプレートを確かめて、きれいにした写しを返す。だめなら Invalid / Blocked。"""
    _need(isinstance(t, dict), 'テンプレートの書き方が不正です')
    extra = set(t) - TEMPLATE_KEYS
    _need(not extra, f'知らない項目があります: {", ".join(sorted(extra))}')
    mode = t.get('mode')
    _need(mode in MODES, 'mode は anima / klein / wan のどれかです')
    out = {'mode': mode}
    if builtin or 'id' in t:
        out['id'] = _str(t.get('id'), 'id', 64, empty=False)
        _need(re.fullmatch(r'[A-Za-z0-9_-]+', out['id']), 'id は英数字・_・- にしてください')
    out['title_ja'] = _str(t.get('title_ja'), 'title_ja', 60, empty=False).strip()
    out['title_en'] = _str(t.get('title_en', '') or '', 'title_en', 80).strip()
    if builtin:
        _need(out['title_en'], 'title_en が空です')
    cat = _str(t.get('category', 'user') or 'user', 'category', 40)
    _need(cat in CATEGORY_IDS, f'カテゴリ「{cat}」は使えません')
    _need(not builtin or cat != 'user', '組み込みのテンプレートに user カテゴリは使えません')
    out['category'] = cat
    out['merge'] = bool(t.get('merge', False))
    if t.get('note_ja'):
        out['note_ja'] = _str(t['note_ja'], 'note_ja', 200)
    if t.get('created'):
        out['created'] = _str(t['created'], 'created', 40)
    for k in ('title_ja', 'title_en', 'note_ja'):
        if out.get(k):
            P.check_positive(out[k])
    out['slots'] = _check_slots(t.get('slots'), vocab, mode)
    out['state'] = _check_state(t.get('state'), vocab, mode, out['slots'])
    out['settings'] = _check_settings(t.get('settings'))
    # 安全の確認：差し込み口を既定値で埋めて、本番と同じ prompt.build() を通す
    applied = apply(out, {}, vocab)
    if not applied['state']['chips'] and applied['state'].get('manual_pos') is None and not out['merge']:
        raise Invalid('ボタンが 1 つもありません')
    return out


# ---- 差し込み口を埋めて、画面の状態にする ----
def _vocab_item(vocab, mode, cat, label, group=None):
    for item in _cats(vocab, mode).get(cat, {}).get('items', []):
        if item['label'] == label and (group is None or item.get('group') == group):
            return item
    return None


def slot_chip(slot, value, vocab, mode):
    """差し込み口の値（vocab のボタン名か自由な文）をボタン 1 つにする。空なら None。"""
    _need(value is None or isinstance(value, str), '差し込み口の値は文字列にしてください')
    value = (value or '').strip()[:300]
    if not value:
        return None
    item = _vocab_item(vocab, mode, slot['cat'], value, slot.get('group'))
    if item:
        c = {'cat': slot['cat'], 'label': item['label'], 'tag': item['tag'], 'en': item['en'], 'w': 1}
        if item.get('group'):
            c['group'] = item['group']
        return c
    P.check_positive(value)
    return {'cat': slot['cat'], 'label': value, 'tag': value, 'en': value, 'w': 1}


def _token(chip, mode):
    return (chip['tag'] if mode == 'anima' else chip['en'] or chip['tag']) if chip else ''


def fill(t, values, vocab, mode=None):
    """差し込み口を埋めたボタンの列と、文の中の {name} を置き換えた state を返す。"""
    mode = mode or t['mode']
    values = values or {}
    _need(isinstance(values, dict), '差し込み口の値の書き方が不正です')
    unknown = set(values) - set(t['slots'])
    _need(not unknown, f'知らない差し込み口です: {", ".join(sorted(unknown))}')
    filled = {n: slot_chip(s, values.get(n, s['default']), vocab, mode) for n, s in t['slots'].items()}
    st = copy.deepcopy(t['state'])
    chips = []
    for c in st.get('chips', []):
        if 'slot' in c:
            if filled[c['slot']]:
                chips.append(dict(filled[c['slot']]))
        else:
            chips.append(c)
    st['chips'] = chips
    for k in ('manual_pos', 'manual_neg', 'scratch'):
        if st.get(k):
            st[k] = re.sub(r'\{([a-z][a-z0-9_]*)\}', lambda m: _token(filled.get(m[1]), mode) if m[1] in filled else m[0], st[k])
    return st


def _compatible(t, vocab, mode):
    cats = {c['cat'] for c in t['state'].get('chips', []) if 'cat' in c} | {s['cat'] for s in t['slots'].values()}
    return all(_cat_ok(c, vocab, mode) for c in cats)


def apply(t, values, vocab, current=None):
    """テンプレートを画面の状態にする。merge のものは今の状態に重ねる（同じカテゴリのボタンは入れ替え）。
    返す前に prompt.build() を通す（使えない言葉なら Blocked）。"""
    cur_mode = (current or {}).get('mode')
    merged = bool(t.get('merge') and current and cur_mode in MODES and _compatible(t, vocab, cur_mode))
    mode = cur_mode if merged else t['mode']
    st = fill(t, values, vocab, mode)
    if merged:
        base = {k: copy.deepcopy(v) for k, v in current.items() if k in STATE_KEYS}
        base = {**fresh_state(vocab, mode), **base}
        cats = {c['cat'] for c in st['chips']} | {s['cat'] for s in t['slots'].values()}
        order = [c['id'] for c in vocab.get('categories', []) if mode in c.get('modes', [])]
        rank = lambda cat: order.index(cat) if cat in order else len(order)
        chips = [c for c in base.get('chips') or [] if c.get('cat') not in cats]
        for c in st['chips']:
            at = next((i for i, x in enumerate(chips) if rank(x.get('cat')) > rank(c['cat'])), len(chips))
            chips.insert(at, c)
        base['chips'] = chips
        base['neg_presets'] = list(dict.fromkeys((base.get('neg_presets') or []) + st.get('neg_presets', [])))
        if st.get('neg_free'):
            base['neg_free'] = ', '.join(x for x in (base.get('neg_free') or '', st['neg_free']) if x.strip())
        for k in ('subject', 'age', 'quality_last', 'return_text', 'manual_pos', 'manual_neg', 'scratch'):
            if k in t['state']:
                base[k] = st[k]
        state = base
    else:
        state = {**fresh_state(vocab, mode), **st}
    built = P.build({**state, 'mode': mode}, vocab)
    return {'mode': mode, 'state': state, 'settings': dict(t.get('settings') or {}), 'merged': merged, 'built': built}


# ---- 組み込み ----
def load_builtin(vocab, path=BUILTIN):
    """(使えるテンプレートのリスト, 誤りのリスト)。"""
    with open(path, encoding='utf-8') as f:
        data = json.load(f)
    ok, errors, seen = [], [], set()
    for i, t in enumerate(data.get('templates', [])):
        try:
            v = validate(t, vocab, builtin=True)
            _need(v['id'] not in seen, f'id「{v["id"]}」が重複しています')
            seen.add(v['id']); ok.append(v)
        except P.Blocked as e:
            errors.append(f'{t.get("id", i) if isinstance(t, dict) else i}: {e}')
    return ok, errors


# ---- 自分のテンプレート（state/ に置く。公開しない） ----
def load_user(path):
    try:
        with open(path, encoding='utf-8-sig') as f:
            data = json.load(f)
    except FileNotFoundError:
        return []
    return [t for t in data.get('templates', []) if isinstance(t, dict)]


def _write_user(path, items):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f'{path}.{os.getpid()}.{uuid.uuid4().hex[:6]}.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump({'format': FORMAT, 'version': 1, 'templates': items}, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _new_id():
    return 'u-' + uuid.uuid4().hex[:10]


def from_ui(title, state, settings, slot_cats, vocab, category='user'):
    """画面の状態から自分のテンプレートを作る。slot_cats のカテゴリのボタンは差し込み口にする。"""
    st = dict(state or {})
    mode = st.pop('mode', None)
    st.pop('has_ref', None)
    st = {k: v for k, v in st.items() if k in STATE_KEYS}
    _need(mode in MODES, 'mode は anima / klein / wan のどれかです')
    chips, slots = [], {}
    for c in st.get('chips') or []:
        c = {k: v for k, v in (c or {}).items() if k in CHIP_KEYS and v is not None}
        cat = c.get('cat')
        if cat in (slot_cats or []) and cat != 'quality':
            if cat not in slots:
                vc = _cats(vocab, mode).get(cat, {})
                name = re.sub(r'[^a-z0-9_]', '_', cat.lower())[:24] or 'slot'
                if not name[0].isalpha():
                    name = 's' + name[:23]
                slots[cat] = (name, {'cat': cat, 'label_ja': vc.get('label', cat)[:40], 'label_en': cat, 'default': c.get('label') or c.get('tag', '')})
                chips.append({'slot': name})
            continue
        chips.append(c)
    st['chips'] = chips
    t = {'id': _new_id(), 'title_ja': str(title or '').strip(), 'category': category, 'mode': mode, 'state': st,
         'settings': {k: v for k, v in (settings or {}).items() if k in SETTING_KEYS}, 'slots': dict(slots.values()),
         'created': time.strftime('%Y-%m-%dT%H:%M:%S')}
    return validate(t, vocab)


def save_user(path, t, vocab):
    t = validate(t, vocab)
    t.setdefault('id', _new_id())
    items = [x for x in load_user(path) if x.get('id') != t['id']]
    _need(len(items) < MAX_TEMPLATES, f'自分のテンプレートは {MAX_TEMPLATES} 個までです')
    items.insert(0, t)
    _write_user(path, items)
    return items


def rename_user(path, tid, title):
    title = _str(title, '名前', 60, empty=False).strip()
    P.check_positive(title)
    items = load_user(path)
    hit = [t for t in items if t.get('id') == tid]
    _need(hit, 'そのテンプレートはありません')
    hit[0]['title_ja'] = title
    _write_user(path, items)
    return items


def delete_user(path, tid):
    items = load_user(path)
    rest = [t for t in items if t.get('id') != tid]
    _need(len(rest) < len(items), 'そのテンプレートはありません')
    _write_user(path, rest)
    return rest


def export_user(path):
    return {'format': FORMAT, 'version': 1, 'templates': load_user(path)}


def parse_import(raw, vocab):
    """書き出した JSON（バイト列）を確かめて、テンプレートのリストにする。1 つでもだめなら全部断る。"""
    _need(isinstance(raw, (bytes, bytearray)), '読み込めません')
    _need(len(raw) <= IMPORT_MAX_BYTES, f'ファイルが大きすぎます（{IMPORT_MAX_BYTES // 1024} KB まで）')
    try:
        data = json.loads(bytes(raw).decode('utf-8-sig'))
    except (UnicodeDecodeError, ValueError):
        raise Invalid('JSON として読めません')
    _need(isinstance(data, dict), 'テンプレートのファイルではありません')
    extra = set(data) - {'format', 'version', 'templates'}
    _need(not extra, f'知らない項目があります: {", ".join(sorted(extra))}')
    _need(data.get('format') == FORMAT and data.get('version') == 1, 'テンプレートのファイルではありません（format / version が違います）')
    items = data.get('templates')
    _need(isinstance(items, list) and 0 < len(items) <= MAX_TEMPLATES, f'templates は 1〜{MAX_TEMPLATES} 個のリストにしてください')
    out = []
    for i, t in enumerate(items):
        try:
            v = validate(t, vocab)
        except P.Blocked as e:
            name = t.get('title_ja') if isinstance(t, dict) and isinstance(t.get('title_ja'), str) else ''
            raise type(e)(f'{i + 1} 個目{f"「{name[:30]}」" if name else ""}: {e}')
        v['id'] = _new_id()
        v['category'] = 'user'
        out.append(v)
    return out


def import_user(path, raw, vocab):
    new = parse_import(raw, vocab)
    items = load_user(path)
    _need(len(items) + len(new) <= MAX_TEMPLATES, f'自分のテンプレートは {MAX_TEMPLATES} 個までです')
    items = new + items
    _write_user(path, items)
    return items, len(new)


def find(tid, vocab, user_path, builtin_path=BUILTIN):
    for t in load_builtin(vocab, builtin_path)[0]:
        if t['id'] == tid:
            return t
    for t in load_user(user_path):
        if t.get('id') == tid:
            return validate(t, vocab)     # 自分のテンプレートも使う時に確かめ直す
    raise Invalid('そのテンプレートはありません')
