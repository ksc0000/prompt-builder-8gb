"""共通：置き場・設定・ジョブのファイル。"""
import json, os, time, uuid

ROOT = os.path.dirname(os.path.abspath(__file__))
STATE = os.environ.get('PB_STATE') or os.path.join(ROOT, 'state')
OUTPUTS = os.environ.get('PB_OUTPUTS') or os.path.join(ROOT, 'outputs')
UPLOADS = os.path.join(STATE, 'uploads')
QUEUED, RUNNING, DONE = (os.path.join(STATE, n) for n in ('queued', 'running', 'done'))
CANCEL_ALL = os.path.join(STATE, 'stop-after-current')

# config.json が無い時の値（config.example.json と同じ考え方）。config.json は上書きしたい所だけ書けばよい。
DEFAULT_CONFIG = {
    'ui_port': 8765,
    'comfy_port': 8391,
    'turn_minutes': 20,
    'max_wait_hours': 14,
    'min_free_gib': {'anima': 14, 'klein': 20, 'wan': 20},
    'gate': {'max_vram_used_mib': 2500, 'max_gpu_temp_c': 85, 'min_disk_free_gib': 8},
    'gpu_lease': {'mode': 'none', 'name': 'prompt-builder', 'queue_file': 'gpu-lease/GPU-QUEUE.txt',
                  'flag_file': 'gpu-lease/GPU-WINDOW-ACTIVE', 'sidecar_next_to_cpu_only': True},
    'ffmpeg': 'ffmpeg',
    'models': {
        'anima_checkpoint': 'animagine-xl-4.0.safetensors',
        'klein_unet': 'flux-2-klein-4b-fp8.safetensors',
        'klein_text_encoder': 'qwen_3_4b.safetensors',
        'klein_vae': 'flux2-vae.safetensors',
        'wan_unet_gguf': 'Wan2.2-TI2V-5B-Q5_K_M.gguf',
        'wan_text_encoder': 'umt5_xxl_fp8_e4m3fn_scaled.safetensors',
        'wan_vae': 'wan2.2_vae.safetensors',
    },
    'profiles': {},
}


def _merge(a, b):
    out = dict(a)
    for k, v in (b or {}).items():
        out[k] = _merge(a[k], v) if isinstance(v, dict) and isinstance(a.get(k), dict) and k != 'profiles' else v
    return out


def load_config():
    """config.json（無ければ config.example.json）を既定値に重ねる。PB_CONFIG で別のファイルも指定できる。"""
    for f in (os.environ.get('PB_CONFIG'), os.path.join(ROOT, 'config.json'), os.path.join(ROOT, 'config.example.json')):
        if f and os.path.isfile(f):
            return _merge(DEFAULT_CONFIG, read_json(f, {}))
    return dict(DEFAULT_CONFIG)


def path_in_repo(p):
    """設定の相対パスはこのフォルダから数える。{root} もこのフォルダに置き換える。"""
    if not p:
        return p
    p = str(p).replace('{root}', ROOT)
    return p if os.path.isabs(p) else os.path.normpath(os.path.join(ROOT, p))


def ensure_dirs():
    for d in (STATE, OUTPUTS, UPLOADS, QUEUED, RUNNING, DONE, os.path.join(STATE, 'logs')):
        os.makedirs(d, exist_ok=True)


def read_json(f, default=None):
    for _ in range(3):
        try:
            with open(f, encoding='utf-8-sig') as h:
                return json.load(h)
        except FileNotFoundError:
            return default
        except Exception:
            time.sleep(0.05)
    return default


def write_json(f, obj):
    tmp = f'{f}.{os.getpid()}.{uuid.uuid4().hex[:6]}.tmp'
    with open(tmp, 'w', encoding='utf-8') as h:
        json.dump(obj, h, ensure_ascii=False, indent=1)
    for i in range(20):
        try:
            os.replace(tmp, f); return
        except PermissionError:      # 読み手が開いている間は置き換えられない（Windows）
            time.sleep(0.05)
    os.replace(tmp, f)


def jobs_in(d):
    out = []
    try:
        names = sorted(os.listdir(d))
    except OSError:
        return out
    for n in names:
        if n.endswith('.json'):
            j = read_json(os.path.join(d, n))
            if j:
                out.append(j)
    return out


def move_job(jid, src, dst):
    """src→dst の rename。取れた 1 者だけが True（キャンセルと実行の取り合い）。"""
    try:
        os.rename(os.path.join(src, jid + '.json'), os.path.join(dst, jid + '.json'))
        return True
    except OSError:
        return False


def finish_job(job, status, **extra):
    job.update(status=status, finished=time.strftime('%Y-%m-%dT%H:%M:%S'), **extra)
    write_json(os.path.join(RUNNING, job['id'] + '.json'), job)
    move_job(job['id'], RUNNING, DONE)


def resolve_image(ref):
    """'upload:<name>' か 'output:<date>/<name>' を実ファイルへ。置き場の外は拒否。"""
    kind, _, rest = str(ref or '').partition(':')
    base = {'upload': UPLOADS, 'output': OUTPUTS}.get(kind)
    if not base or not rest:
        return None
    base = os.path.realpath(base)
    p = os.path.realpath(os.path.join(base, rest))
    if not p.startswith(base + os.sep) or not os.path.isfile(p) or os.path.splitext(p)[1].lower() not in ('.png', '.jpg', '.jpeg', '.webp'):
        return None
    return p
