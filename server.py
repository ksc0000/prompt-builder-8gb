"""127.0.0.1 だけで待つローカルのサーバー。起動: python -I server.py [--open]"""
import http.server, json, mimetypes, os, random, re, socketserver, subprocess, sys, threading, time, uuid, webbrowser
from urllib.parse import parse_qs, unquote, urlparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C
import prompt as P
import templates as T
if sys.stdout:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

CFG = C.load_config()
PORT = int(os.environ.get('PB_PORT') or CFG['ui_port'])
LOCK = threading.Lock()
WORKER = {'p': None}
NOWIN = getattr(subprocess, 'CREATE_NO_WINDOW', 0) | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)

def _arg(name):
    a = sys.argv[1:]
    return a[a.index(name) + 1] if name in a[:-1] else None


# GPU の順番表に書く名前。gpu_turn.py には常にコマンドラインで渡す（ps / タスクマネージャーで誰の行か分かる）
QUEUE_NAME = _arg('--queue-name') or CFG['gpu_lease'].get('name') or 'prompt-builder'
TURN = [sys.executable, '-I', os.path.join(C.ROOT, 'gpu_turn.py'), '--queue-name', QUEUE_NAME]
PRESETS = os.path.join(C.STATE, 'presets.json')
HISTORY = os.path.join(C.STATE, 'history.json')
USER_TEMPLATES = os.path.join(C.STATE, 'templates.json')      # 自分のテンプレート（公開しない）
# 既定値と範囲： mode -> (幅, 高さ, steps, cfg)
DEFAULTS = {'anima': (832, 1216, 28, 5.5), 'klein': (832, 1216, 4, 1.0), 'wan': (512, 896, 20, 5.0)}


def vocab():
    return C.read_json(os.path.join(C.ROOT, 'vocab.json')) or {'categories': [], 'negative_presets': [], 'error': 'vocab.json が読めません（書き方を確かめてください）'}


def clamp(v, lo, hi, d):
    try:
        v = type(d)(v)
    except (TypeError, ValueError):
        return d
    return min(hi, max(lo, v))


def clean_settings(mode, s):
    w, h, steps, cfg = DEFAULTS[mode]
    step = 16 if mode != 'anima' else 8
    lim = 1280 if mode != 'wan' else 960
    out = {'width': clamp(s.get('width'), 384, 1536 if mode != 'wan' else lim, w) // step * step,
           'height': clamp(s.get('height'), 384, 1536 if mode != 'wan' else lim, h) // step * step,
           'steps': clamp(s.get('steps'), 1, 50 if mode != 'klein' else 12, steps),
           'cfg': clamp(s.get('cfg'), 1.0, 12.0, cfg)}
    if out['width'] * out['height'] > (1024 * 1536 if mode != 'wan' else 896 * 640):
        raise P.Blocked('解像度が大きすぎます（8 GB の GPU の範囲にしてください）')
    if mode == 'wan':
        out['length'] = 73 if clamp(s.get('length'), 1, 999, 49) >= 73 else 49
        out['pingpong'] = bool(s.get('pingpong'))
    return out


def make_jobs(req):
    state = dict(req.get('state') or {})
    mode = state.get('mode')
    if mode not in DEFAULTS:
        raise P.Blocked('モードが不正です')
    image = req.get('image') or None
    if mode == 'anima':
        image = None
    if image and not C.resolve_image(image):
        raise P.Blocked('元の画像が見つかりません')
    if mode == 'wan' and not image:
        raise P.Blocked('動画には最初のコマの画像が必要です（アップロードか「この絵を動画に」）')
    state['has_ref'] = bool(image) and mode == 'klein'
    built = P.build(state, vocab())
    settings = clean_settings(mode, req.get('settings') or {})
    count = clamp(req.get('count'), 1, 8 if mode != 'wan' else 4, 1)
    seed = clamp(req.get('seed'), -1, 2**53, -1)
    if len(C.jobs_in(C.QUEUED)) + count > 40:
        raise P.Blocked('順番待ちが多すぎます（40 件まで）')
    ids = []
    for i in range(count):
        jid = time.strftime('%Y%m%d-%H%M%S') + f'-{mode}-{uuid.uuid4().hex[:6]}'
        job = {'id': jid, 'mode': mode, 'status': 'queued', 'positive': built['positive'], 'negative': built['negative'],
               'settings': settings, 'seed': (seed + i) if seed >= 0 else random.randrange(1, 2**31), 'image': image,
               'added': {k: built[k] for k in ('added_positive', 'added_negative', 'removed_negative')},
               'ui_state': state, 'created': time.strftime('%Y-%m-%dT%H:%M:%S')}
        C.write_json(os.path.join(C.QUEUED, jid + '.json'), job)
        ids.append(jid)
    add_history(state, built)
    return ids, built


def add_history(state, built):
    with LOCK:
        h = C.read_json(HISTORY, [])
        if h and h[0]['positive'] == built['positive'] and h[0]['negative'] == built['negative'] and h[0]['state'] == state:
            return
        h.insert(0, {'at': time.strftime('%m/%d %H:%M'), 'mode': state.get('mode'), 'state': state, **built})
        C.write_json(HISTORY, h[:200])


def ensure_worker():
    if not C.jobs_in(C.QUEUED) and not C.jobs_in(C.RUNNING):
        return
    with LOCK:
        if WORKER['p'] and WORKER['p'].poll() is None:
            return
        out = open(os.path.join(C.STATE, 'logs', 'gpu_turn.log'), 'a', encoding='utf-8')
        env = dict(os.environ, PB_PYTHON=sys.executable)
        WORKER['p'] = subprocess.Popen(TURN,
                                       stdout=out, stderr=subprocess.STDOUT, env=env, creationflags=NOWIN)
        out.close()


def heartbeat():
    while True:
        try:
            with open(os.path.join(C.STATE, 'server.alive'), 'w') as f:
                f.write(str(os.getpid()))
            ensure_worker()
        except Exception as e:
            print('heartbeat:', e, flush=True)
        time.sleep(5)


def status():
    w = C.read_json(os.path.join(C.STATE, 'worker.json'), {})
    alive = bool(WORKER['p'] and WORKER['p'].poll() is None)
    short = lambda j: {k: j.get(k) for k in ('id', 'mode', 'status', 'positive', 'files', 'error', 'seed')}
    done = sorted(C.jobs_in(C.DONE), key=lambda j: j.get('finished', ''), reverse=True)[:12]
    return {'worker_alive': alive, 'worker': w if alive else {'phase': 'idle', 'note': w.get('note')},
            'queued': [short(j) for j in C.jobs_in(C.QUEUED)], 'running': [short(j) for j in C.jobs_in(C.RUNNING)], 'done': [short(j) for j in done]}


def gallery(limit=60):
    items = []
    for day in sorted((d for d in os.listdir(C.OUTPUTS) if re.fullmatch(r'\d{4}-\d\d-\d\d', d)), reverse=True):
        names = sorted((n for n in os.listdir(os.path.join(C.OUTPUTS, day)) if n.endswith('.json')), reverse=True)
        for n in names:
            j = C.read_json(os.path.join(C.OUTPUTS, day, n))
            if j:
                items.append(j)
            if len(items) >= limit:
                return items
    return items


def cancel(req):
    target = req.get('id')
    n = 0
    for j in C.jobs_in(C.QUEUED):
        if target in (None, j['id']) and C.move_job(j['id'], C.QUEUED, C.RUNNING):
            C.finish_job(j, 'canceled'); n += 1
    return {'canceled': n}


def save_upload(body):
    ext = ('.png' if body.startswith(b'\x89PNG\r\n\x1a\n') else '.jpg' if body.startswith(b'\xff\xd8\xff')
           else '.webp' if body[:4] == b'RIFF' and body[8:12] == b'WEBP' else None)
    if not ext:
        raise P.Blocked('PNG / JPEG / WebP の画像だけ使えます')
    name = time.strftime('%Y%m%d-%H%M%S-') + uuid.uuid4().hex[:6] + ext
    with open(os.path.join(C.UPLOADS, name), 'wb') as f:
        f.write(body)
    return {'image': 'upload:' + name}


def preset(req):
    with LOCK:
        all_ = C.read_json(PRESETS, {})
        name = str(req.get('name') or '').strip()[:60]
        if not name:
            raise P.Blocked('名前を入れてください')
        if req.get('delete'):
            all_.pop(name, None)
        else:
            all_[name] = req.get('state') or {}
        C.write_json(PRESETS, all_)
        return all_


def copy_text(req):
    """コピー用：ComfyUI に送るのと同じ文（サーバーで組み立てた後）と、整えた設定。"""
    state = dict(req.get('state') or {})
    mode = state.get('mode')
    if mode not in DEFAULTS:
        raise P.Blocked('モードが不正です')
    built = P.build(state, vocab())
    settings = clean_settings(mode, req.get('settings') or {})
    seed = clamp(req.get('seed'), -1, 2**53, -1)
    return {'mode': mode, 'positive': built['positive'], 'negative': built['negative'], 'settings': settings, 'seed': seed,
            'text': format_copy(mode, built['positive'], built['negative'], settings, seed)}


def format_copy(mode, positive, negative, settings, seed):
    lines = [f'Positive: {positive}', f'Negative: {negative}']
    if mode == 'wan':
        s = settings or {}
        lines.append(f'Settings: {s.get("width")}x{s.get("height")}, {s.get("length")} frames, {s.get("steps")} steps, '
                     f'CFG {float(s.get("cfg") or 0):g}, seed {seed if seed is not None and seed >= 0 else "random"}'
                     + (', ping-pong' if s.get('pingpong') else ''))
    return '\n'.join(lines)


def templates_list():
    v = vocab()
    builtin, errors = T.load_builtin(v)
    user = []
    for t in T.load_user(USER_TEMPLATES):
        try:
            user.append(T.validate(t, v))
        except P.Blocked as e:
            errors.append(f'{t.get("title_ja", "?")}: {e}')
    return {'categories': T.CATEGORIES, 'builtin': builtin, 'user': user, 'errors': errors}


def templates_post(path, req, body):
    v = vocab()
    with LOCK:
        if path == '/api/templates/apply':
            t = T.find(str(req.get('id') or ''), v, USER_TEMPLATES)
            cur = req.get('current') if isinstance(req.get('current'), dict) else None
            return T.apply(t, req.get('values') or {}, v, cur)
        if path == '/api/templates/save':
            t = T.from_ui(req.get('title'), req.get('state'), req.get('settings'), req.get('slot_cats') or [], v)
            T.save_user(USER_TEMPLATES, t, v)
        elif path == '/api/templates/rename':
            T.rename_user(USER_TEMPLATES, str(req.get('id') or ''), req.get('title'))
        elif path == '/api/templates/delete':
            T.delete_user(USER_TEMPLATES, str(req.get('id') or ''))
        elif path == '/api/templates/import':
            _, n = T.import_user(USER_TEMPLATES, body, v)
            return {**templates_list(), 'imported': n}
        else:
            return None
    return templates_list()


class H(http.server.BaseHTTPRequestHandler):
    server_version = 'pb'

    def log_message(self, *a):
        pass

    def send(self, code, body, ctype='application/json; charset=utf-8', headers=()):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def host_ok(self):
        return self.headers.get('Host') in (f'127.0.0.1:{PORT}', f'localhost:{PORT}')

    def do_GET(self):
        if not self.host_ok():
            return self.send(403, {'error': 'host'})
        u = urlparse(self.path)
        try:
            if u.path in ('/', '/index.html'):
                with open(os.path.join(C.ROOT, 'web', 'index.html'), 'rb') as f:
                    return self.send(200, f.read(), 'text/html; charset=utf-8')
            if u.path == '/api/vocab':
                return self.send(200, vocab())
            if u.path == '/api/status':
                return self.send(200, status())
            if u.path == '/api/gallery':
                return self.send(200, gallery())
            if u.path == '/api/presets':
                return self.send(200, C.read_json(PRESETS, {}))
            if u.path == '/api/history':
                return self.send(200, C.read_json(HISTORY, [])[:60])
            if u.path == '/api/templates':
                return self.send(200, templates_list())
            if u.path == '/api/templates/export':
                data = json.dumps(T.export_user(USER_TEMPLATES), ensure_ascii=False, indent=1).encode()
                return self.send(200, data, 'application/json; charset=utf-8',
                                 [('Content-Disposition', 'attachment; filename="prompt-builder-templates.json"')])
            if u.path == '/api/gpu':      # 読むだけ
                r = subprocess.run(TURN + ['--status'],
                                   capture_output=True, text=True, encoding='utf-8', timeout=120, creationflags=NOWIN)
                return self.send(200, json.loads(r.stdout.strip().splitlines()[-1]))
            if u.path.startswith('/file/'):
                return self.send_file(unquote(u.path[len('/file/'):]))
            return self.send(404, {'error': 'not found'})
        except Exception as e:
            return self.send(500, {'error': str(e)})

    def send_file(self, rel):
        kind, _, rest = rel.partition('/')
        base = {'output': C.OUTPUTS, 'upload': C.UPLOADS}.get(kind)
        if not base:
            return self.send(404, {'error': 'not found'})
        base = os.path.realpath(base)
        p = os.path.realpath(os.path.join(base, rest))
        if not p.startswith(base + os.sep) or not os.path.isfile(p) or os.path.splitext(p)[1].lower() not in ('.png', '.jpg', '.jpeg', '.webp', '.mp4'):
            return self.send(404, {'error': 'not found'})
        with open(p, 'rb') as f:
            data = f.read()
        ctype = mimetypes.guess_type(p)[0] or 'application/octet-stream'
        m = re.match(r'bytes=(\d+)-(\d*)$', self.headers.get('Range') or '')
        if m and int(m[1]) < len(data):
            a, b = int(m[1]), min(int(m[2] or len(data) - 1), len(data) - 1)
            return self.send(206, data[a:b + 1], ctype, [('Content-Range', f'bytes {a}-{b}/{len(data)}'), ('Accept-Ranges', 'bytes')])
        return self.send(200, data, ctype, [('Accept-Ranges', 'bytes')])

    def do_POST(self):
        # 他のサイトのページからの操作を断る（独自ヘッダーは別のオリジンから送れない）
        if not self.host_ok() or self.headers.get('X-PB') != '1':
            return self.send(403, {'error': 'forbidden'})
        try:
            n = int(self.headers.get('Content-Length') or 0)
            if n > 20 * 2**20:
                return self.send(413, {'error': '大きすぎます（20 MB まで）'})
            body = self.rfile.read(n)
            path = urlparse(self.path).path
            if path == '/api/upload':
                return self.send(200, save_upload(body))
            if path == '/api/templates/import':
                return self.send(200, templates_post(path, {}, body))
            req = json.loads(body or b'{}')
            if path == '/api/preview':
                return self.send(200, P.build(req, vocab()))
            if path == '/api/generate':
                ids, built = make_jobs(req)
                ensure_worker()
                return self.send(200, {'ids': ids, **built})
            if path == '/api/parse':
                return self.send(200, P.parse_tags(str(req.get('text') or '')[:P.MANUAL_LIMIT], vocab()))
            if path == '/api/history':
                add_history(req, P.build(req, vocab()))
                return self.send(200, {'ok': True})
            if path == '/api/cancel':
                return self.send(200, cancel(req))
            if path == '/api/stop-after-current':
                open(C.CANCEL_ALL, 'w').close()
                return self.send(200, {'ok': True, **cancel({})})
            if path == '/api/presets':
                return self.send(200, preset(req))
            if path == '/api/copy-text':
                return self.send(200, copy_text(req))
            if path.startswith('/api/templates/'):
                r = templates_post(path, req, body)
                if r is not None:
                    return self.send(200, r)
            return self.send(404, {'error': 'not found'})
        except P.Blocked as e:
            return self.send(400, {'error': str(e)})
        except Exception as e:
            return self.send(500, {'error': f'{type(e).__name__}: {e}'})


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = False      # 二重起動はここで失敗させる


def main():
    C.ensure_dirs()
    url = f'http://127.0.0.1:{PORT}/'
    try:
        srv = Server(('127.0.0.1', PORT), H)
    except OSError:
        print(f'{url} はもう起動しています。')
        if '--open' in sys.argv:
            webbrowser.open(url)
        return
    threading.Thread(target=heartbeat, daemon=True).start()
    print(f'プロンプトビルダー: {url}\nこの窓を閉じると終了します（順番待ちは取り下げます）。', flush=True)
    if '--open' in sys.argv:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
