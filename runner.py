"""GPU の番が来た後だけ gpu_turn.py が起動する。自分の ComfyUI を立て、順番待ちのジョブを作り、自分の ComfyUI だけを止める。
  runner.py --deadline <epoch 秒> --free <空きコミット GiB>
  runner.py --check      GPU もジョブも使わない：CPU で ComfyUI を立て、グラフのノード名・入力名・モデル名を確かめる
  runner.py --cleanup    前の回が落ちて残った自分の ComfyUI を止める"""
import datetime, glob, json, os, shutil, subprocess, sys, time, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C
import graphs
import probe
if sys.stdout:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

CFG = C.load_config()
MODELS = CFG.get('models')
MAX_TEMP = CFG['gate'].get('max_gpu_temp_c', 85)
PORT = CFG['comfy_port']
WORK = os.path.join(C.STATE, 'comfy')
PIDFILE = os.path.join(C.STATE, 'comfy.json')
EST = {'anima': 40, 'klein': 60}        # 1 本の見積り（秒）。窓に収まらないジョブは次の番へ
FIRST_LOAD = {'anima': 60, 'klein': 90, 'wan': 120}


def log(m):
    line = f'{datetime.datetime.now().astimezone().isoformat(timespec="seconds")} [runner] {m}'
    print(line, flush=True)


def api(path, data=None):
    req = urllib.request.Request(f'http://127.0.0.1:{PORT}{path}', data=json.dumps(data).encode() if data is not None else None,
                                 headers={'Content-Type': 'application/json'})
    return json.loads(urllib.request.urlopen(req, timeout=60).read())


def nvidia():
    """GPU の温度（℃）。読めなければ 0。"""
    return probe.gpu_temp()


def free_commit():
    return probe.free_commit_gib()


def kill_tree(pid):
    probe.kill_tree(pid)


def cleanup_orphan():
    """記録した pid が、まだ自分のフォルダと自分のポートの ComfyUI である時だけ止める。"""
    rec = C.read_json(PIDFILE)
    if not rec:
        return
    cl = probe.command_line(rec['pid'])
    if cl and f'--port {PORT}' in cl and C.STATE.lower() in cl.lower():
        log(f'stopping own orphan ComfyUI pid={rec["pid"]}'); kill_tree(rec['pid'])
    try:
        os.remove(PIDFILE)
    except OSError:
        pass


def port_busy():
    import socket
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(('127.0.0.1', PORT)) == 0


class Comfy:
    def __init__(self, profile, cpu=False):
        p = CFG['profiles'].get(profile)
        if not p or not p.get('py'):
            raise RuntimeError(f'config.json の profiles.{profile} がありません（config.example.json を見てください）')
        sub = lambda s: str(s).replace('{root}', C.ROOT)
        for _ in range(30):  # 直前に止めた自分の ComfyUI の port が空くまで待つ（最大 60 秒）
            if not port_busy():
                break
            time.sleep(2)
        else:
            raise RuntimeError(f'port {PORT} が使われています')
        dirs = {n: os.path.join(WORK, n) for n in ('input', 'output', 'temp', 'user')}
        for d in dirs.values():
            os.makedirs(d, exist_ok=True)
        env = dict(os.environ, PYTHONUTF8='1', PYTHONDONTWRITEBYTECODE='1', HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1',
                   **{k: sub(v) for k, v in p.get('env', {}).items()})
        env.pop('CUDA_VISIBLE_DEVICES', None)
        if cpu:
            env['CUDA_VISIBLE_DEVICES'] = '-1'
        db = os.path.join(dirs['user'], f'comfyui-{profile}.db').replace('\\', '/')
        extra = ['--extra-model-paths-config', C.path_in_repo(p['model_paths'])] if p.get('model_paths') else []
        args = [C.path_in_repo(p['py']) if os.sep in str(p['py']) or '/' in str(p['py']) else p['py']] + [sub(a) for a in p.get('args', [])] + [
            '--port', str(PORT), '--listen', '127.0.0.1', '--disable-auto-launch'] + extra + [
            '--input-directory', dirs['input'], '--output-directory', dirs['output'], '--temp-directory', dirs['temp'],
            '--user-directory', dirs['user'], '--database-url', 'sqlite:///' + db] + (['--cpu'] if cpu else [])
        self.log = open(os.path.join(C.STATE, 'logs', f'comfy-{profile}.log'), 'a', encoding='utf-8')
        self.profile = profile
        self.p = subprocess.Popen(args, cwd=C.path_in_repo(p.get('cwd') or '.'), env=env, stdout=self.log, stderr=subprocess.STDOUT, **probe.popen_group())
        C.write_json(PIDFILE, {'pid': self.p.pid, 'port': PORT, 'profile': profile})
        for _ in range(100):
            try:
                api('/system_stats'); return
            except Exception:
                if self.p.poll() is not None:
                    break
                time.sleep(3)
        self.stop()
        raise RuntimeError(f'ComfyUI が起動しませんでした（state/logs/comfy-{profile}.log）')

    def stop(self):
        if self.p.poll() is None:
            kill_tree(self.p.pid)
            try:
                self.p.wait(30)
            except Exception:
                pass
        self.log.close()
        try:
            os.remove(PIDFILE)
        except OSError:
            pass
        log(f'own ComfyUI ({self.profile}) stopped')


def estimate(job):
    if job['mode'] != 'wan':
        return EST[job['mode']]
    s = job['settings']      # 実測：512x896・73 コマで約 150 秒
    return 30 + 150 * (s['width'] * s['height'] * s['length']) / (512 * 896 * 73)


def graph_for(job, image_name=None):
    s = job['settings']
    prefix = job['id']
    if job['mode'] == 'anima':
        return graphs.anima(job['positive'], job['negative'], job['seed'], s['width'], s['height'], s['steps'], s['cfg'], prefix, MODELS)
    if job['mode'] == 'klein':
        return graphs.klein(job['positive'], job['seed'], s['width'], s['height'], s['steps'], prefix, image_name, MODELS)
    return graphs.wan(job['positive'], job['negative'], job['seed'], s['width'], s['height'], s['length'], s['steps'], s['cfg'], prefix, image_name, MODELS)


def pingpong(src, dst):
    ff = CFG.get('ffmpeg')
    ff = ff and (shutil.which(ff) or (os.path.isfile(C.path_in_repo(ff)) and C.path_in_repo(ff)))
    if not ff:
        return False
    f = '[0:v]split[a][b];[b]reverse,trim=start_frame=1,setpts=PTS-STARTPTS[r];[a][r]concat=n=2:v=1[o]'
    r = subprocess.run([ff, '-y', '-loglevel', 'error', '-i', src, '-filter_complex', f, '-map', '[o]', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '18', dst],
                       capture_output=True, timeout=300, creationflags=probe.NOWIN)
    return r.returncode == 0


def save_output(job, src):
    day = datetime.date.today().isoformat()
    d = os.path.join(C.OUTPUTS, day)
    os.makedirs(d, exist_ok=True)
    name = job['id'] + os.path.splitext(src)[1].lower()
    dst = os.path.join(d, name)
    shutil.move(src, dst)
    files = [f'{day}/{name}']
    if job['settings'].get('pingpong') and name.endswith('.mp4'):
        pp = job['id'] + '-pingpong.mp4'
        if pingpong(dst, os.path.join(d, pp)):
            files.insert(0, f'{day}/{pp}')
    key = {'anima': 'anima_checkpoint', 'klein': 'klein_unet', 'wan': 'wan_unet_gguf'}[job['mode']]
    model = os.path.splitext(graphs._m(MODELS, key))[0]
    C.write_json(os.path.join(d, job['id'] + '.json'), {
        'id': job['id'], 'mode': job['mode'], 'model': model, 'positive': job['positive'], 'negative': job['negative'],
        'negative_applied': job['mode'] != 'klein', 'settings': job['settings'], 'seed': job['seed'], 'image': job.get('image'),
        'ui_state': job.get('ui_state'), 'auto_added': job.get('added'), 'files': files, 'created': datetime.datetime.now().astimezone().isoformat(timespec='seconds')})
    return files


def run_one(job, comfy, end):
    name = None
    if job.get('image'):
        src = C.resolve_image(job['image'])
        if not src:
            raise RuntimeError('元の画像が見つかりません')
        name = job['id'] + '-in' + os.path.splitext(src)[1].lower()
        shutil.copyfile(src, os.path.join(WORK, 'input', name))
    pid = api('/prompt', {'prompt': graph_for(job, name)})['prompt_id']
    n = 0
    while True:
        h = api('/history/' + pid)
        if pid in h:
            break
        n += 1
        if time.time() > end:
            raise TimeoutError('時間切れ（窓の終わり）')
        if nvidia() >= MAX_TEMP:
            raise TimeoutError(f'GPU が {MAX_TEMP}℃ に達したので止めました')
        if n % 8 == 0 and (free_commit() if free_commit() is not None else 99) < 6.0:
            raise TimeoutError('空きメモリ（コミット）が 6 GiB を切ったので止めました')
        if comfy.p.poll() is not None:
            raise RuntimeError('ComfyUI が落ちました')
        time.sleep(2)
    st = h[pid].get('status', {})
    if st.get('status_str') == 'error':
        raise RuntimeError(json.dumps(st)[-400:])
    out = sorted(glob.glob(os.path.join(WORK, 'output', job['id'] + '_*')), key=os.path.getmtime)
    if not out:
        raise RuntimeError('出力がありません')
    files = save_output(job, out[-1])
    if name:
        os.remove(os.path.join(WORK, 'input', name))
    return files


def run(deadline, free):
    C.ensure_dirs()
    cleanup_orphan()
    comfy, loaded, tried = None, set(), set()
    try:
        while time.time() < deadline and not os.path.exists(C.CANCEL_ALL):
            if nvidia() >= MAX_TEMP:
                log(f'GPU >= {MAX_TEMP}C; ending turn'); break
            todo = [j for j in C.jobs_in(C.QUEUED) if j['id'] not in tried and CFG['min_free_gib'].get(j['mode'], 20) <= free]
            fit = []
            for j in todo:
                need = estimate(j) + (0 if j['mode'] in loaded else FIRST_LOAD[j['mode']])
                if time.time() + need < deadline:
                    fit.append(j)
            if not fit:
                break
            # 同じ ComfyUI のまま作れるものを先に（立て直しを減らす）
            cur = comfy.profile if comfy else None
            fit.sort(key=lambda j: (('wan' if j['mode'] == 'wan' else 'still') != cur, j['mode'], j['id']))
            job = fit[0]
            tried.add(job['id'])
            if not C.move_job(job['id'], C.QUEUED, C.RUNNING):
                continue          # その間に取り消された
            job.update(status='running', started=time.strftime('%Y-%m-%dT%H:%M:%S'))
            C.write_json(os.path.join(C.RUNNING, job['id'] + '.json'), job)
            try:
                profile = 'wan' if job['mode'] == 'wan' else 'still'
                if comfy is None or comfy.profile != profile:
                    if comfy:
                        comfy.stop(); comfy = None; loaded.clear()
                    comfy = Comfy(profile)
                files = run_one(job, comfy, deadline)
                loaded.add(job['mode'])
                C.finish_job(job, 'done', files=files)
                log(f'done {job["id"]}')
            except Exception as e:
                log(f'failed {job["id"]}: {e!r}')
                job['tries'] = job.get('tries', 0) + 1
                if isinstance(e, TimeoutError) and job['tries'] < 2:
                    job['status'] = 'queued'
                    C.write_json(os.path.join(C.RUNNING, job['id'] + '.json'), job)
                    C.move_job(job['id'], C.RUNNING, C.QUEUED)
                else:
                    C.finish_job(job, 'failed', error=str(e)[:400])
                if comfy:          # 失敗の後は立て直す
                    comfy.stop(); comfy = None; loaded.clear()
                if isinstance(e, TimeoutError):
                    break
    finally:
        if comfy:
            comfy.stop()


def check():
    """GPU を使わない事前確認：CPU で ComfyUI を立て、ノード名・入力名・モデル名がそろっているかを見る。"""
    C.ensure_dirs()
    args = ('pos', 'neg', 1)
    sample = {
        'still': [graphs.anima(*args, 832, 1216, 28, 5.5, 'x', MODELS), graphs.klein('pos', 1, 832, 1216, 4, 'x', None, MODELS),
                  graphs.klein('pos', 1, 832, 1216, 4, 'x', 'ref.png', MODELS)],
        'wan': [graphs.wan(*args, 512, 896, 49, 20, 5.0, 'x', 'ref.png', MODELS)],
    }
    ok = True
    for profile, gs in sample.items():
        comfy = Comfy(profile, cpu=True)
        try:
            info = api('/object_info'); bad = set()
            for g in gs:
                for n in g.values():
                    c = n['class_type']
                    if c not in info:
                        bad.add(f'missing node {c}'); continue
                    spec = dict(info[c]['input'].get('required', {}), **info[c]['input'].get('optional', {}))
                    for k, v in n['inputs'].items():
                        if k not in spec:
                            bad.add(f'{c}: unknown input {k}'); continue
                        if isinstance(v, list) or c == 'LoadImage':
                            continue
                        opts = spec[k][0]
                        if opts == 'COMBO' and len(spec[k]) > 1:
                            opts = spec[k][1].get('options')
                        if isinstance(opts, list) and v not in opts:
                            bad.add(f'{c}.{k}: {v} not offered')
                    for k in info[c]['input'].get('required', {}):
                        if k not in n['inputs']:
                            bad.add(f'{c}: required input {k} not set')
            for b in sorted(bad):
                log(b)
            log(f'check {profile}: ok={not bad}'); ok = ok and not bad
        finally:
            comfy.stop()
    return 0 if ok else 2


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['--check']:
        sys.exit(check())
    if a[:1] == ['--cleanup']:
        cleanup_orphan(); sys.exit(0)
    run(float(a[a.index('--deadline') + 1]), float(a[a.index('--free') + 1]))
