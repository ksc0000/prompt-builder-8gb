"""プロンプトの組み立てと、外せない決まり（大人のみ・年齢の否定語・露骨な性表現の拒否）。"""
import re
import unicodedata

# 否定文に必ず入る（画面から外せない）
AGE_NEGATIVE = 'child, loli, shota, young, young-looking, childlike, kid, toddler, teenager, underage, aged down'

# 肯定文（チップ・自由入力・vocab.json・参照画像の指示）に入れられない言葉
_DENY_EN = re.compile(
    r'\b(child(ren|like|ish)?|loli\w*|shota\w*|kid(s|do)?|toddler|infant|baby|underage[d]?|minor|preteen|teen(s|age[d]?|ager)?|'
    r'young|youthful|little (girl|boy)|school ?(girl|boy|uniform|child)|sailor uniform|serafuku|gakuran|randoseru|'
    r'(elementary|middle|high|junior high|grade) ?school\w*|kindergarten\w*|petite child|'
    r'nsfw|nude|nudity|naked|nipples?|areola\w*|genital\w*|penis|pussy|vagina\w*|anus|sex|sexual\w*|porn\w*|hentai|explicit|erotic\w*|'
    r'cum|orgasm|masturbat\w*|topless|bottomless|no (panties|bra)|r-?18)\b', re.I)
_DENY_JA = re.compile(r'子供|こども|子ども|幼|ロリ|ショタ|少女|少年|児童|園児|赤ちゃん|小学|中学|高校生|女子高|男子高|制服の学生|学生服|セーラー服|ランドセル|(?<![A-Za-z])(?:JK|JC|JS)(?![A-Za-z])|裸|ヌード|全裸|性的|エロ|18禁', re.I)
_AGE_NUM = re.compile(r'(\d{1,3})\s*(?:-\s*)?(?:years?\s*(?:-\s*)?old|y/?o\b|歳|才)', re.I)

SUBJECTS = {
    'f':  {'label': '女性', 'count': '1girl, solo', 'mature': 'mature female', 'noun': 'woman', 'plural': False, 'p': 'her'},
    'm':  {'label': '男性', 'count': '1boy, solo', 'mature': 'mature male', 'noun': 'man', 'plural': False, 'p': 'his'},
    'ff': {'label': '女性 2 人', 'count': '2girls', 'mature': 'mature female', 'noun': 'women', 'plural': True, 'p': 'their'},
    'mm': {'label': '男性 2 人', 'count': '2boys', 'mature': 'mature male', 'noun': 'men', 'plural': True, 'p': 'their'},
    'fm': {'label': '女性と男性', 'count': '1girl, 1boy', 'mature': 'mature female, mature male', 'noun': 'woman and an adult man', 'plural': True, 'p': 'their'},
}
AGES = ('', '20s', '30s', '40s', '50s', '60s')


class Blocked(ValueError):
    pass


def check_positive(text):
    text = unicodedata.normalize('NFKC', str(text))      # 全角の英数字も同じに扱う
    norm = re.sub(r'[_]+', ' ', text)
    m = _DENY_EN.search(norm) or _DENY_JA.search(text)
    if m:
        raise Blocked(f'使えない言葉があります: 「{m.group(0)}」（人物は大人だけ・露骨な性表現は入れられません）')
    for a in _AGE_NUM.finditer(norm):
        if int(a.group(1)) < 20:
            raise Blocked(f'使えない年齢です: 「{a.group(0)}」（20 歳以上だけ）')


def split_tags(text):
    return [t.strip() for t in re.split(r'[,、\n]+', str(text or '')) if t.strip()]


def dedupe(tags):
    seen, out = set(), []
    for t in tags:
        k = re.sub(r'^\(|:[\d.]+\)$', '', t.strip().lower())
        if k and k not in seen:
            seen.add(k); out.append(t.strip())
    return out


def weighted(tag, w):
    w = round(float(w or 1.0), 2)
    w = min(1.6, max(0.5, w))
    if abs(w - 1.0) < 0.001:
        return tag
    return ', '.join(f'({t}:{w:g})' for t in split_tags(tag))


def age_negative(negatives):
    """否定文：選んだ定型＋自由入力＋年齢の否定語。大人を打ち消す言葉は落とす。"""
    tags = [t for t in negatives if not re.search(r'\b(adults?|mature)\b|大人|成人', t, re.I)]
    return ', '.join(dedupe(tags + split_tags(AGE_NEGATIVE)))


def collect_negatives(state, vocab, mode):
    out = []
    for p in vocab.get('negative_presets', []):
        if p['id'] in (state.get('neg_presets') or []) and mode in p.get('modes', []):
            out += split_tags(p['text'])
    out += split_tags(state.get('neg_free'))
    return out


def _subject(state):
    s = SUBJECTS.get(state.get('subject') or 'f')
    if not s:
        raise Blocked('人物の指定が不正です')
    age = state.get('age') or ''
    if age not in AGES:
        raise Blocked('年齢層は大人だけです')
    return s, age


def _chips(state):
    out = []
    for c in state.get('chips') or []:
        tag, en = str(c.get('tag') or '').strip(), str(c.get('en') or '').strip()
        check_positive(tag); check_positive(en)
        out.append({'cat': str(c.get('cat') or 'free'), 'tag': tag, 'en': en, 'w': c.get('w', 1.0)})
    return out


def build_anima(state, vocab):
    s, age = _subject(state)
    chips = _chips(state)
    head = split_tags(s['count']) + ['adult'] + split_tags(s['mature'])
    if age:
        noun = 'man' if state.get('subject') in ('m', 'mm') else 'woman'
        head.append(f'{noun} in {"their" if s["plural"] else s["p"]} {age}' if not s['plural'] else f'in their {age}')
    body, quality = [], []
    for c in chips:
        (quality if c['cat'] == 'quality' else body).extend(split_tags(weighted(c['tag'], c['w'])))
    parts = head + body + quality if state.get('quality_last') else quality + head + body
    neg = collect_negatives(state, vocab, 'anima')
    if not s['plural']:
        neg += ['multiple girls', '2girls', 'multiple boys', '2boys']
    return ', '.join(dedupe(parts)), age_negative(neg)


def _join(xs):
    xs = [x for x in xs if x]
    if len(xs) < 2:
        return ''.join(xs)
    return ', '.join(xs[:-1]) + ' and ' + xs[-1]


def build_klein(state, vocab):
    s, age = _subject(state)
    chips = _chips(state)
    by = {}
    for c in chips:
        by.setdefault(c['cat'], []).append(c['en'] or c['tag'])
    article = '' if state.get('subject') in ('ff', 'mm') else 'an '
    who = f'{"two " if state.get("subject") in ("ff", "mm") else ""}adult {s["noun"]}'
    if age:
        who += f' in {s["p"]} {age}'
    look = _join(by.get('hair', []) + by.get('eyes', []))
    scene = []
    if look:
        scene.append('with ' + look)
    if by.get('clothes'):
        scene.append('wearing ' + _join(by['clothes']))
    for k in ('pose', 'expression', 'place', 'light'):
        scene += by.get(k, [])
    if state.get('has_ref'):
        text = f'Draw the same {who} from the reference image in a new scene'
        text += (': ' + ', '.join(scene) if scene else '') + '.'
    else:
        text = f'An illustration of {article}{who}' + (' ' + ', '.join(scene) if scene else '') + '.'
    cam = by.get('framing', []) + by.get('height', [])
    if cam:
        c = ', '.join(cam); text += ' ' + c[0].upper() + c[1:] + '.'
    if by.get('style'):
        c = ', '.join(by['style']); text += ' ' + c[0].upper() + c[1:] + '.'
    elif state.get('has_ref'):
        text += ' Same anime art style.'
    else:
        text += ' Clean anime illustration.'
    if by.get('free'):
        text += ' ' + ', '.join(by['free']) + '.'
    text += ' No text.'
    return text, age_negative(collect_negatives(state, vocab, 'klein'))


def build_wan(state, vocab):
    s, age = _subject(state)
    chips = _chips(state)
    by = {}
    for c in chips:
        by.setdefault(c['cat'], []).append(c)
    p = s['p']
    plural = s['plural']
    who = f'the {"two " if state.get("subject") in ("ff", "mm") else ""}adult {s["noun"] if state.get("subject") != "fm" else "woman and the adult man"}'

    def fill(t):
        return t.replace('{p}', p)

    subj_moves, own = [], []
    for c in by.get('motion', []):
        t = fill(c['en'] or c['tag'])
        if t == '__breeze__':
            own.append(f'a gentle breeze moves {p} hair and clothes')
        elif t.startswith('__hair__'):
            own.append(f"{who}'s hair" + t[len('__hair__'):])
        else:
            subj_moves.append(t)
    clauses = list(own)
    if subj_moves:
        clauses.append(f'{who} ' + ', then '.join(subj_moves))
    if not clauses:
        clauses.append(f'{who} {"breathe" if plural else "breathes"} gently and {"stay" if plural else "stays"} still')
    # 風だけ・カメラだけの選び方でも、必ず大人の指定を入れる
    if not any(who in c for c in clauses):
        clauses.insert(0, 'adult')
    exprs = [c['en'] for c in by.get('vexpr', [])]
    body = ', '.join(clauses + exprs + [c['en'] or c['tag'] for c in by.get('free', [])])
    if state.get('return_text'):
        body += ', then everything returns to exactly the same pose and expression as the first frame, seamless loop'
    lead, static = [], []
    for c in by.get('camera', []):
        (static if c['tag'] == 'static' else lead).append(fill(c['en'] or c['tag']))
    if not lead:
        static = static or ['locked-off static camera']
    else:
        static = []
    tail = static + ['anime illustration'] + [c['en'] for c in by.get('vframing', [])] + \
        ['consistent character design and outfit', 'clean lineart', 'flat colors'] + [c['en'] for c in by.get('vplace', [])]
    text = f'{s["count"].replace(", solo", "")}, {body}, ' + ', '.join(tail)
    if lead:
        text = ' '.join(lead) + ' ' + text
    return text, age_negative(collect_negatives(state, vocab, 'wan'))


# ---- 手で書いた文（そのまま使う。足すのは大人の指定と年齢の否定語だけ） ----
MANUAL_LIMIT = 4000


def _append(text, extra, sep=', '):
    base = text.rstrip().rstrip(',、').rstrip()
    return base + sep + extra if base else extra


def manual_positive(text, mode):
    """(使う文, 自動で足した語のリスト)。文は書き換えない。"""
    text = str(text).strip()
    if not text:
        raise Blocked('肯定プロンプトが空です')
    if len(text) > MANUAL_LIMIT:
        raise Blocked(f'肯定プロンプトが長すぎます（{MANUAL_LIMIT} 文字まで）')
    check_positive(text)
    # (adult:0.5) のように弱めた書き方は「入っている」と数えない
    seen = re.sub(r'\([^()]*:\s*0?\.\d+\s*\)', ' ', unicodedata.normalize('NFKC', text)).replace('_', ' ')
    if re.search(r'\badults?\b', seen, re.I):
        return text, []
    if mode == 'anima':
        return ('adult, ' + text), ['adult']
    extra = 'Every person shown is an adult.'
    return _append(text, extra, ' ' if text.rstrip().endswith(('.', '!', '?', '。')) else '. '), [extra]


def manual_negative(text):
    """(使う文, 自動で足した語, 取り除いた語)。大人を打ち消す区切りだけ外し、年齢の否定語を後ろに足す。"""
    text = str(text).strip()
    if len(text) > MANUAL_LIMIT:
        raise Blocked(f'否定プロンプトが長すぎます（{MANUAL_LIMIT} 文字まで）')
    parts = split_tags(text)
    bad = [t for t in parts if re.search(r'\b(adults?|mature)\b|大人|成人', unicodedata.normalize('NFKC', t).replace('_', ' '), re.I)]
    if bad:
        parts = [t for t in parts if t not in bad]
        text = ', '.join(parts)
    have = {t.lower() for t in parts}
    added = [t for t in split_tags(AGE_NEGATIVE) if t not in have]
    if added:
        text = _append(text, ', '.join(added))
    return text, added, bad


# ---- 貼り付けた Animagine のタグ列をチップに分ける ----
_QUALITY = ('masterpiece', 'best quality', 'high score', 'great score', 'absurdres', 'highres')


def parse_tags(text, vocab):
    check_positive(text)
    known = {}
    for c in vocab.get('categories', []):
        if 'anima' in c.get('modes', []):
            for i in c['items']:
                known.setdefault(i['tag'].lower(), (c['id'], i))
    raw, depth, cur = [], 0, ''
    for ch in str(text):
        depth += (ch == '(') - (ch == ')')
        if ch in ',、\n' and depth <= 0:
            raw.append(cur); cur = ''; depth = 0
        else:
            cur += ch
    raw.append(cur)
    tags = []
    for t in (x.strip() for x in raw):
        m = re.fullmatch(r'\((.+):\s*([\d.]+)\s*\)', t)
        if not t:
            continue
        if m:
            try:
                w = float(m[2])
            except ValueError:
                tags.append((t, 1.0)); continue
            tags += [(x, w) for x in split_tags(m[1])]
        else:
            tags.append((t, 1.0))
    girls = boys = 0
    age, chips, seen = '', [], set()
    for tag, w in tags:
        k = tag.lower().replace('_', ' ')
        c = re.fullmatch(r'([12])(girl|boy)s?', k)
        if c:
            if c[2] == 'girl':
                girls = int(c[1])
            else:
                boys = int(c[1])
            continue
        a = re.fullmatch(r'(?:(?:wo)?man )?in (?:her|his|their) ([2-6]0s)', k)
        if a:
            age = a[1]; continue
        if k in ('solo', 'adult', 'mature female', 'mature male') or k in seen:
            continue
        seen.add(k)
        cat, item = known.get(k, ('quality' if k in _QUALITY else 'free', None))
        chips.append({'cat': cat, 'label': item['label'] if item else tag, 'tag': item['tag'] if item else tag,
                      'en': item['en'] if item else tag, 'group': item.get('group') if item else None, 'w': w})
    subject = 'fm' if girls and boys else 'ff' if girls == 2 else 'mm' if boys == 2 else 'm' if boys else 'f' if girls else None
    return {'chips': chips, 'subject': subject, 'age': age}


def build(state, vocab):
    mode = state.get('mode')
    fn = {'anima': build_anima, 'klein': build_klein, 'wan': build_wan}.get(mode)
    if not fn:
        raise Blocked('モードが不正です')
    mpos, mneg = state.get('manual_pos'), state.get('manual_neg')
    added_pos, added_neg, removed_neg = [], [], []
    pos = neg = None
    if mpos is None or mneg is None:
        # 片方だけ手で書いた時も、もう片方はボタンの内容から作る（肯定が手書きならチップは肯定に使わない）
        source = state if mpos is None else {**state, 'chips': [], 'subject': 'f' if state.get('subject') not in SUBJECTS else state.get('subject')}
        pos, neg = fn(source, vocab)
    if mpos is not None:
        pos, added_pos = manual_positive(mpos, mode)
    if mneg is not None:
        neg, added_neg, removed_neg = manual_negative(mneg)
    check_positive(pos)
    return {'positive': pos, 'negative': neg, 'added_positive': added_pos, 'added_negative': added_neg, 'removed_negative': removed_neg}
