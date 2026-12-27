"""ファイルで GPU を譲り合うための道具（gpu_lease.mode = "file" の時だけ使う）。

1 台の GPU を、このツールを含む複数のツール・エージェントで順番に使うための決まり：
- 順番表（queue_file）：1 行に 1 者の名前。先頭の者だけが GPU を使ってよい。並ぶ時は末尾に足す（割り込まない）。
- 旗（flag_file）：GPU を使っている間だけ置く。排他的に作る（既にあれば作れない）。中身は
  `owner=<名前> phase=<gen|score…> created=<時刻> pid=<pid> (...)`。持ち主だけが消す。
- 横の旗（flag_file + ".sidecar"）：旗の持ち主が GPU を使わない作業（phase=score か gpu=none）で、
  VRAM もほぼ空いている時に限り、順番が次の者が旗の横で 1 回分だけ動いてよい。
ファイルは UTF-8（BOM なし）・CRLF で書き、読む時は先頭の BOM や化けた BOM を落とす。
"""
import os, re, time

_JUNK = re.compile(r'^(?:\ufeff|o;\?|ï»¿)+')


def clean_line(s):
    return _JUNK.sub('', _JUNK.sub('', str(s)).strip()).strip()


def parse_queue(text):
    return [x for x in (clean_line(l) for l in re.split(r'\r?\n', str(text))) if x]


def read_queue(path):
    """順番表の名前の並び。読めなければ None（空のファイルは []）。"""
    try:
        with open(path, encoding='utf-8') as f:
            return parse_queue(f.read())
    except OSError:
        return None


def _tmp(path):
    return os.path.join(os.path.dirname(path) or '.', f'{os.path.basename(path)}.pb.{os.getpid()}.{time.time_ns()}.tmp')


def write_atomic(path, text):
    tmp = _tmp(path)
    with open(tmp, 'w', encoding='utf-8', newline='') as f:
        f.write(str(text).lstrip('\ufeff'))
    try:
        os.replace(tmp, path)
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def write_queue(path, names):
    write_atomic(path, ''.join(n + '\r\n' for n in (clean_line(x) for x in names) if n))


def create_flag_exclusive(path, text):
    """既に旗があれば False（上書きしない）。中身を書き終えたファイルを link で置くので、半端な旗は見えない。"""
    tmp = _tmp(path)
    with open(tmp, 'x', encoding='utf-8', newline='') as f:
        f.write(str(text).lstrip('\ufeff'))
    try:
        os.link(tmp, path)
        return True
    except FileExistsError:
        return False
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def flag_text(path):
    try:
        with open(path, encoding='utf-8') as f:
            return _JUNK.sub('', f.read())
    except OSError:
        return ''


def flag_owner(path):
    m = re.search(r'owner=(\S+)', flag_text(path))
    return m.group(1) if m else None


def remove_own_flag(path, me):
    """持ち主が me の旗だけ消す。"""
    if flag_owner(path) != me:
        return False
    try:
        os.remove(path)
        return True
    except OSError:
        return False


def remove_queue_line(path, me):
    """自分の行だけ順番表から消す（他の行はそのまま）。"""
    q = read_queue(path)
    if not q or me not in q:
        return False
    write_queue(path, [x for x in q if x != me])
    return True


def sidecar(path):
    return path + '.sidecar'


def holder_name(flag_txt):
    m = re.search(r'owner=(\S+)', str(flag_txt or ''))
    return m.group(1) if m else None


def cpu_only_holder(g, max_vram_mib=2500):
    """旗の持ち主が GPU を使わない作業で、VRAM もほぼ空いているか。"""
    return bool(g and g.get('flag') and re.search(r'\b(?:phase=score|gpu=none)\b', str(g.get('flag_text')))
                and g.get('vram_used_mib') is not None and g['vram_used_mib'] < max_vram_mib)
