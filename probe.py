"""GPU・メモリ・ディスク・プロセスを読むだけの小さな道具（Windows を主に、Linux でも動くように）。"""
import os, shutil, signal, subprocess, sys

WIN = sys.platform == 'win32'
NOWIN = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def nvidia():
    """{'vram_used_mib', 'gpu_temp_c'}。nvidia-smi が無ければ None の値。"""
    try:
        out = subprocess.run(['nvidia-smi', '--query-gpu=memory.used,temperature.gpu', '--format=csv,noheader,nounits'],
                             capture_output=True, text=True, timeout=10, creationflags=NOWIN).stdout
        used, temp = (int(x.strip()) for x in out.strip().splitlines()[0].split(','))
        return {'vram_used_mib': used, 'gpu_temp_c': temp}
    except Exception:
        return {'vram_used_mib': None, 'gpu_temp_c': None}


def gpu_temp():
    return nvidia()['gpu_temp_c'] or 0


def free_commit_gib():
    """Windows：空きコミット（物理メモリ＋ページファイル）。Linux：MemAvailable＋SwapFree。読めなければ None。"""
    try:
        if WIN:
            import ctypes

            class M(ctypes.Structure):
                _fields_ = [('dwLength', ctypes.c_ulong), ('dwMemoryLoad', ctypes.c_ulong)] + [(n, ctypes.c_ulonglong) for n in
                            ('tp', 'ap', 'totalPageFile', 'availPageFile', 'tv', 'av', 'aev')]
            m = M(); m.dwLength = ctypes.sizeof(M)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return m.availPageFile / 2**30
        kb = {}
        with open('/proc/meminfo') as f:
            for line in f:
                k, v = line.split(':', 1)
                kb[k] = int(v.split()[0])
        return (kb.get('MemAvailable', 0) + kb.get('SwapFree', 0)) / 2**20
    except Exception:
        return None


def disk_free_gib(path):
    try:
        return shutil.disk_usage(path).free / 2**30
    except OSError:
        return None


def pid_alive(pid):
    if not pid:
        return False
    if WIN:          # os.kill(pid, 0) は Windows ではプロセスを止めてしまうので使わない
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, int(pid))      # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return ctypes.GetLastError() == 5            # ERROR_ACCESS_DENIED：他人のプロセスだが生きている
        code = ctypes.c_ulong()
        ok = k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return bool(ok) and code.value == 259            # STILL_ACTIVE
    try:
        os.kill(int(pid), 0)
        return True
    except PermissionError:
        return True
    except OSError:
        return False


def popen_group():
    """kill_tree で子ごと止められるように Popen に渡す引数。"""
    return {'creationflags': NOWIN} if WIN else {'start_new_session': True}


def kill_tree(pid):
    if WIN:
        subprocess.run(['taskkill', '/PID', str(pid), '/T', '/F'], capture_output=True, creationflags=NOWIN)
        return
    try:
        os.killpg(int(pid), signal.SIGKILL)
    except OSError:
        try:
            os.kill(int(pid), signal.SIGKILL)
        except OSError:
            pass


def command_line(pid):
    """pid のコマンドライン（読めなければ ''）。自分の ComfyUI か確かめるのに使う。"""
    try:
        if WIN:
            q = f'(Get-CimInstance Win32_Process -Filter "ProcessId={int(pid)}").CommandLine'
            return subprocess.run(['powershell', '-NoProfile', '-Command', q], capture_output=True, text=True,
                                  timeout=60, creationflags=NOWIN).stdout.strip()
        with open(f'/proc/{int(pid)}/cmdline', 'rb') as f:
            return f.read().replace(b'\0', b' ').decode('utf-8', 'replace').strip()
    except Exception:
        return ''
