"""GPU の番を待って 1 回分の番を取り、runner.py を動かす。サーバーが必要な時に起動する。
  python gpu_turn.py            待っているジョブが無くなるまで、番を取っては runner.py を動かす
  python gpu_turn.py --status   読むだけ（順番表・旗に何も書かない）。1 行の JSON を出す
  --queue-name <名前>  順番表と旗に書く名前（config の gpu_lease.name より優先。server.py が常に渡す）
  PB_DRY=1 ：待つ処理は同じだが、順番表にも旗にも書かず、番を取らない

GPU の譲り合い（config の gpu_lease.mode）：
  "none"（既定）：他のツールとは譲り合わない。このツールの順番待ち（state/queued）だけを順に作る。
                  VRAM・温度・空きメモリ・ディスクの確認だけはする。
  "file"        ：順番表と旗のファイルで、同じ GPU を使う他のツール・エージェントと譲り合う（lease.py）。
"""
import datetime, json, os, re, subprocess, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C
import lease as L
import probe

CFG = C.load_config()
LEASE = CFG['gpu_lease']
GATE = CFG['gate']
STATE = C.STATE
# PB_TEST_DIR はテストだけ：門（GPU の状態）と runner をそのフォルダの偽物にし、待ち時間を短くする
TEST = os.environ.get('PB_TEST_DIR', '')
FILE_MODE = LEASE.get('mode') == 'file'
Q = C.path_in_repo(LEASE.get('queue_file')) if FILE_MODE else None
FLAG = C.path_in_repo(LEASE.get('flag_file')) if FILE_MODE else None
SIDECAR_OK = FILE_MODE and LEASE.get('sidecar_next_to_cpu_only', True)
RUNNER = os.path.join(TEST, 'runner.py') if TEST else os.path.join(C.ROOT, 'runner.py')


def arg(name, argv=None):
    """`--name 値` の値（無ければ None）。"""
    a = sys.argv[1:] if argv is None else argv
    return a[a.index(name) + 1] if name in a[:-1] else None


# 順番表と旗に書く名前。--queue-name があれば設定より優先（プロセスのコマンドラインに名前が出る）
ME = L.clean_line(arg('--queue-name') or LEASE.get('name') or 'prompt-builder')
if not re.fullmatch(r'[\w.\-]{1,64}', ME):
    sys.exit(f'queue name must be 1-64 letters, digits, ".", "_" or "-": {ME!r}')
PY = os.environ.get('PB_PYTHON') or sys.executable
DRY = os.environ.get('PB_DRY') == '1'
MAX_VRAM = GATE.get('max_vram_used_mib')
BUSY = '他の作業が GPU を使用中'


def iso(t=None):
    return datetime.datetime.fromtimestamp(time.time() if t is None else t, datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%f')[:-3] + 'Z'


def log(m):
    print(f'{iso()} [gpu_turn{" dry" if DRY else ""}] {m}', flush=True)


def status(**o):
    try:
        C.write_json(os.path.join(STATE, 'worker.json'), {'pid': os.getpid(), 'dry': DRY, 'lease': LEASE.get('mode'), 'at': iso(), **o})
    except OSError:
        pass


def gate():
    """GPU の状態。file モードでは旗の有無も入る。"""
    flag = {'flag': bool(FLAG and os.path.exists(FLAG)), 'flag_text': L.flag_text(FLAG) if FLAG else ''}
    if TEST:
        return {**(C.read_json(os.path.join(TEST, 'gate.json'), {}) or {}), **flag}
    return {**probe.nvidia(), 'free_commit_gib': probe.free_commit_gib(), **flag}


def gate_reasons(g, need_gib, disk_gib):
    if not g:
        return ['GPU の状態が読めません']
    r = []
    if MAX_VRAM is not None and g.get('vram_used_mib') is None:
        return ['GPU の状態が読めません（nvidia-smi）']
    if g.get('flag'):
        r.append(f'{BUSY}（{L.holder_name(g.get("flag_text")) or "?"}）')
    if MAX_VRAM is not None and not g['vram_used_mib'] < MAX_VRAM:
        r.append(f'VRAM 使用中 {g["vram_used_mib"]} MiB')
    if g.get('gpu_temp_c') is not None and g['gpu_temp_c'] >= GATE.get('max_gpu_temp_c', 85):
        r.append(f'GPU {g["gpu_temp_c"]}℃')
    if g.get('free_commit_gib') is not None and not g['free_commit_gib'] >= need_gib:
        r.append(f'空きメモリ {g["free_commit_gib"]:.1f} GiB < {need_gib}')
    if disk_gib is not None and disk_gib < GATE.get('min_disk_free_gib', 8):
        r.append(f'出力先の空き {disk_gib:.1f} GB < {GATE.get("min_disk_free_gib", 8)}')
    return r


def disk_free():
    return None if TEST else probe.disk_free_gib(C.OUTPUTS if os.path.isdir(C.OUTPUTS) else C.ROOT)


def _names(d):
    try:
        return sorted(n for n in os.listdir(os.path.join(STATE, d)) if n.endswith('.json'))
    except OSError:
        return []


def queued_modes():
    return [m for m in ((C.read_json(os.path.join(STATE, 'queued', n)) or {}).get('mode') for n in _names('queued')) if m]


def queued_ids():
    return ','.join(_names('queued'))


def fail_queued(why):
    for n in _names('queued'):
        f = os.path.join(STATE, 'queued', n)
        j = C.read_json(f)
        if j:
            try:
                C.write_json(f, {**j, 'status': 'failed', 'error': why})
                os.replace(f, os.path.join(STATE, 'done', n))
            except OSError:
                pass


def need_for(modes):
    return min(CFG['min_free_gib'].get(m, 20) for m in modes) if modes else 14


def server_alive():
    try:
        return time.time() - os.stat(os.path.join(STATE, 'server.alive')).st_mtime < 45
    except OSError:
        return False


def read_q():
    """順番表。none モードでは常に空の順番表（＝いつでも自分が先頭）。"""
    return L.read_queue(Q) if FILE_MODE else []


def position(q):
    if q is None:
        return {'pos': None, 'len': None}
    return {'pos': q.index(ME) + 1, 'len': len(q)} if ME in q else {'pos': len(q) + 1, 'len': len(q) + 1}


def add_line():
    if not FILE_MODE:
        return
    q = L.read_queue(Q)
    if q is not None and ME not in q:
        again = L.read_queue(Q)
        if again is not None and ME not in again:
            L.write_queue(Q, again + [ME])


def drop_line():
    if FILE_MODE and not DRY:
        try:
            L.remove_queue_line(Q, ME)
        except OSError as e:
            log(f'queue line remove failed: {e}')


def python(args, **kw):
    # runner の出力（進み具合・失敗の理由）を自分のログに残す。Windows では明示して渡さないと子に引き継がれない
    try:
        out = sys.stdout if sys.stdout and sys.stdout.fileno() >= 0 else subprocess.DEVNULL
    except (OSError, ValueError, AttributeError):
        out = subprocess.DEVNULL
    if out is not subprocess.DEVNULL:
        out.flush()
    kw.setdefault('stdout', out)
    kw.setdefault('stderr', subprocess.STDOUT)
    return subprocess.Popen([PY, '-I', RUNNER] + args, **probe.popen_group(), **kw)


def run_wait(args):
    try:
        return python(args).wait()
    except OSError:
        return -1


def clean_own_leftovers():
    """前の回が落ちて残った自分の旗（pid が死んでいる時だけ）を片づける。"""
    if not FILE_MODE:
        run_wait(['--cleanup']); return
    for F in (FLAG, L.sidecar(FLAG)):
        if L.flag_owner(F) != ME:
            continue
        m = re.search(r'\bpid=(\d+)', L.flag_text(F))
        if m and probe.pid_alive(int(m.group(1))):
            continue
        run_wait(['--cleanup'])
        if L.remove_own_flag(F, ME):
            log(f'removed our orphaned {"flag" if F == FLAG else "sidecar flag"}')


def head_ok(q, side, g):
    if q is None:
        return False
    if side:
        h = L.holder_name(g.get('flag_text'))
        return bool(q) and (q[0] == ME or (q[0] == h and len(q) > 1 and q[1] == ME))
    return not q or q[0] == ME


def take_turn(need, side=False):
    minutes = min(CFG['turn_minutes'], 25)
    ends = time.time() + (minutes + 2) * 60          # 旗は 30 分以内
    g = gate()
    q = read_q()
    if side:
        r = [x for x in gate_reasons(g, need, disk_free()) if not x.startswith(BUSY)]
        if r or not L.cpu_only_holder(g, MAX_VRAM if MAX_VRAM is not None else 2500) or not head_ok(q, True, g):
            return False
    elif gate_reasons(g, need, disk_free()) or not head_ok(q, False, g):
        return False
    my = None
    if FILE_MODE:
        text = f'owner={ME} phase=gen{" sidecar=1" if side else ""} created={iso()} pid={os.getpid()} (prompt-builder, ends by {iso(ends)})'
        my = L.sidecar(FLAG) if side else FLAG
        if not L.create_flag_exclusive(my, text):
            return False
    try:
        if not side:
            drop_line()
        status(phase='running', ends=iso(ends))
        log(f'{"sidecar flag taken next to " + str(L.holder_name(g.get("flag_text"))) if side else "turn taken"}; until {iso(ends)}')
        p = python(['--deadline', str(ends - 120), '--free', str(g.get('free_commit_gib') if g.get('free_commit_gib') is not None else 999)])
        # 見張り：期限を過ぎたら自分が起動した runner（と子の ComfyUI）だけを止める
        dog = threading.Timer(max(1.0, ends - time.time() - 45), lambda: (log('watchdog: killing own runner'), probe.kill_tree(p.pid)))
        dog.daemon = True
        dog.start()
        code = p.wait()
        dog.cancel()
        log(f'runner exit {code}')
    finally:
        run_wait(['--cleanup'])
        if my:
            L.remove_own_flag(my, ME)
        drop_line()
        log(f'turn closed{" (sidecar)" if side else ""}')
    return True


def requeue_stuck():
    """実行中のまま残ったジョブ（runner が落ちた）は 1 回だけ待ちに戻す。"""
    for n in _names('running'):
        f = os.path.join(STATE, 'running', n)
        j = C.read_json(f)
        if not j:
            continue
        j['tries'] = j.get('tries', 0) + 1
        to = 'queued' if j['tries'] < 2 else 'done'
        j['status'] = 'queued' if j['tries'] < 2 else 'failed'
        if to == 'done':
            j['error'] = '生成の途中で止まりました'
        C.write_json(f, j)
        os.replace(f, os.path.join(STATE, to, n))


def take_lock():
    lock = os.path.join(STATE, 'worker.lock')
    try:
        with open(lock, 'x') as f:
            f.write(str(os.getpid()))
        return lock
    except FileExistsError:
        try:
            other = int(open(lock).read().strip() or 0)
        except (OSError, ValueError):
            other = 0
        w = C.read_json(os.path.join(STATE, 'worker.json'), {}) or {}
        try:
            fresh = time.time() - datetime.datetime.fromisoformat(str(w.get('at')).replace('Z', '+00:00')).timestamp() < 45 * 60
        except ValueError:
            fresh = False
        if other and other != os.getpid() and probe.pid_alive(other) and fresh:
            return None
        with open(lock, 'w') as f:
            f.write(str(os.getpid()))
        return lock


def main_status():
    g, q, need = gate(), read_q(), need_for(queued_modes())
    reasons = gate_reasons(g, need, disk_free())
    print(json.dumps({**position(q), 'lease': LEASE.get('mode'), 'queue': q, 'gate': g, 'need_gib': need, 'reasons': reasons,
                      'would_start': not reasons and head_ok(q, False, g)}, ensure_ascii=False))


def main():
    lock = take_lock()
    if not lock:
        return
    started = time.time()
    blocked_at_head, note, stalled = None, None, 0
    try:
        if not DRY:
            clean_own_leftovers()
        requeue_stuck()
        while True:
            modes = queued_modes()
            if not modes:
                break
            if not server_alive():
                log('server is gone; leaving the queue'); break
            if time.time() - started > CFG['max_wait_hours'] * 3600:
                note = f'{CFG["max_wait_hours"]} 時間待っても GPU が空かなかったので待つのをやめました'; break
            need = need_for(modes)
            if not DRY:
                add_line()
            q, g = read_q(), gate()
            reasons = gate_reasons(g, need, disk_free())
            pos = position(q)
            head = q[0] if q else None
            if q is None:
                reasons.append('順番表が読めません')
            elif head and head != ME:
                reasons.insert(0, f'先に {head} が並んでいます')
            h = L.holder_name(g.get('flag_text'))
            side_ok = bool(SIDECAR_OK and q is not None and L.cpu_only_holder(g, MAX_VRAM if MAX_VRAM is not None else 2500)
                           and head_ok(q, True, g) and all(x.startswith(BUSY) or x == f'先に {h} が並んでいます' for x in reasons))
            status(phase='waiting', position=pos['pos'], queue_len=pos['len'], reasons=reasons, gate=g, sidecar_ok=side_ok)
            if not DRY and (not reasons or side_ok):
                try:
                    os.remove(C.CANCEL_ALL)
                except OSError:
                    pass
                before = queued_ids()
                if take_turn(need, bool(reasons)):        # 残りがあれば末尾に並び直す
                    blocked_at_head = None
                    requeue_stuck()
                    # 1 本も進まない番が 3 回続いたら、GPU を取り続けないようにやめる
                    stalled = stalled + 1 if queued_ids() == before else 0
                    if stalled >= 3:
                        note = '3 回続けて 1 本も作れなかったので止めました（state/logs を見てください）'
                        fail_queued(note); break
                    time.sleep(0.2 if TEST else 15)
                    continue
            # 先頭なのに自分の都合（旗以外）で 10 分始められない時は、後ろの人を止めないように末尾へ下がる
            if FILE_MODE and not DRY and head == ME and g and not g.get('flag') and reasons and len(q) > 1:
                blocked_at_head = blocked_at_head or time.time()
                if time.time() - blocked_at_head > 600:
                    again = L.read_queue(Q)
                    if again and again[0] == ME:
                        L.write_queue(Q, again[1:] + [ME])
                    blocked_at_head = None
            else:
                blocked_at_head = None
            for _ in range(1 if TEST else 20):       # 取り消しにはすぐ気づく
                if not queued_modes() or not server_alive():
                    break
                time.sleep(0.2 if TEST else 1)
    finally:
        drop_line()
        status(phase='idle', note=note)
        try:
            os.remove(lock)
        except OSError:
            pass


if __name__ == '__main__':
    if sys.stdout:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    if '--status' in sys.argv:
        main_status()
    else:
        main()
