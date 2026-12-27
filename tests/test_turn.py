"""番の取り方（順番表・旗・後片づけ）と runner のジョブ処理を、一時フォルダの偽の順番表・門（GPU の状態）・ComfyUI で確かめる。GPU は使わない。"""
import json, os, shutil, subprocess, sys, tempfile, time, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

FAKE_RUNNER = r'''import os, sys, json
if sys.argv[1] == '--cleanup': sys.exit(0)
T, S = os.environ['PB_TEST_DIR'], os.environ['PB_STATE']
sc = os.path.join(T, 'GPU-WINDOW-ACTIVE.sidecar')
rec = {'sidecar': open(sc, encoding='utf-8').read() if os.path.exists(sc) else None, 'flag': open(os.path.join(T, 'GPU-WINDOW-ACTIVE'), encoding='utf-8').read() if os.path.exists(os.path.join(T, 'GPU-WINDOW-ACTIVE')) else None, 'queue': open(os.path.join(T, 'GPU-QUEUE.txt'), encoding='utf-8').read() if os.path.exists(os.path.join(T, 'GPU-QUEUE.txt')) else None, 'args': sys.argv[1:]}
json.dump(rec, open(os.path.join(T, 'seen.json'), 'w'))
print('fake-runner-output', flush=True)
if not os.path.exists(os.path.join(T, 'stall')):
    for n in os.listdir(os.path.join(S, 'queued')): os.rename(os.path.join(S, 'queued', n), os.path.join(S, 'done', n))
'''


class Turn(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix='pbturn-')
        self.state = os.path.join(self.d, 'state')
        for n in ('queued', 'running', 'done', 'logs'):
            os.makedirs(os.path.join(self.state, n))
        with open(os.path.join(self.d, 'runner.py'), 'w') as f:
            f.write(FAKE_RUNNER)
        self.write('gate.json', json.dumps({'vram_used_mib': 500, 'gpu_temp_c': 40, 'free_commit_gib': 30}))
        self.config('file')
        self.write('GPU-QUEUE.txt', 'other-tool\r\n')
        with open(os.path.join(self.state, 'queued', 'j1.json'), 'w') as f:
            json.dump({'id': 'j1', 'mode': 'anima'}, f)
        with open(os.path.join(self.state, 'server.alive'), 'w') as f:
            f.write('x')

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def config(self, mode):
        self.write('config.json', json.dumps({'gpu_lease': {'mode': mode, 'name': 'prompt-builder', 'queue_file': os.path.join(self.d, 'GPU-QUEUE.txt'),
                                                           'flag_file': os.path.join(self.d, 'GPU-WINDOW-ACTIVE')}}))

    def write(self, n, s):
        with open(os.path.join(self.d, n), 'w', encoding='utf-8', newline='') as f:
            f.write(s)

    def read(self, n):
        with open(os.path.join(self.d, n), encoding='utf-8', newline='') as f:
            return f.read()

    def start(self, **env):
        return subprocess.Popen([sys.executable, '-I', os.path.join(ROOT, 'gpu_turn.py')], stdout=subprocess.DEVNULL,
                                env=dict(os.environ, PB_TEST_DIR=self.d, PB_STATE=self.state, PB_PYTHON=sys.executable,
                                         PB_CONFIG=os.path.join(self.d, 'config.json'), **env))

    def status(self):
        with open(os.path.join(self.state, 'worker.json'), encoding='utf-8') as f:
            return json.load(f)

    def test_waits_behind_others_then_takes_turn_and_cleans_up(self):
        p = self.start()
        time.sleep(2)
        self.assertEqual(self.read('GPU-QUEUE.txt'), 'other-tool\r\nprompt-builder\r\n')
        self.assertEqual(self.status()['position'], 2)
        self.assertFalse(os.path.exists(os.path.join(self.d, 'GPU-WINDOW-ACTIVE')))
        self.write('GPU-QUEUE.txt', 'prompt-builder\r\nnext-tool\r\n')
        self.assertEqual(p.wait(30), 0)
        seen = json.loads(self.read('seen.json'))
        self.assertIn('owner=prompt-builder ', seen['flag'])
        self.assertRegex(seen['flag'], r'pid=\d+ \(prompt-builder, ends by \S+Z\)')
        self.assertNotIn('prompt-builder', seen['queue'])
        self.assertEqual(self.read('GPU-QUEUE.txt'), 'next-tool\r\n')
        self.assertFalse(os.path.exists(os.path.join(self.d, 'GPU-WINDOW-ACTIVE')))

    def test_queue_name_from_command_line(self):
        # --queue-name は config の名前より優先し、旗・順番表にもその名前で書く
        self.write('GPU-QUEUE.txt', '')
        p = subprocess.Popen([sys.executable, '-I', os.path.join(ROOT, 'gpu_turn.py'), '--queue-name', 'pb-cli-name'], stdout=subprocess.DEVNULL,
                             env=dict(os.environ, PB_TEST_DIR=self.d, PB_STATE=self.state, PB_PYTHON=sys.executable,
                                      PB_CONFIG=os.path.join(self.d, 'config.json')))
        self.assertEqual(p.wait(30), 0)
        seen = json.loads(self.read('seen.json'))
        self.assertIn('owner=pb-cli-name ', seen['flag'])
        self.assertEqual(self.read('GPU-QUEUE.txt'), '')
        self.assertFalse(os.path.exists(os.path.join(self.d, 'GPU-WINDOW-ACTIVE')))

    def test_runner_output_reaches_turn_log(self):
        # サーバーと同じく gpu_turn の出力をファイルに向けた時、runner の出力もそのファイルに残る
        self.write('GPU-QUEUE.txt', '')
        log = os.path.join(self.d, 'turn.log')
        with open(log, 'w', encoding='utf-8') as out:
            p = subprocess.Popen([sys.executable, '-I', os.path.join(ROOT, 'gpu_turn.py')], stdout=out, stderr=subprocess.STDOUT,
                                 creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
                                 env=dict(os.environ, PB_TEST_DIR=self.d, PB_STATE=self.state, PB_PYTHON=sys.executable,
                                          PB_CONFIG=os.path.join(self.d, 'config.json')))
            self.assertEqual(p.wait(30), 0)
        with open(log, encoding='utf-8') as f:
            text = f.read()
        self.assertIn('fake-runner-output', text)
        self.assertIn('turn closed', text)

    def test_bad_queue_name_is_refused(self):
        r = subprocess.run([sys.executable, '-I', os.path.join(ROOT, 'gpu_turn.py'), '--queue-name', 'bad name'], capture_output=True,
                           env=dict(os.environ, PB_TEST_DIR=self.d, PB_STATE=self.state, PB_CONFIG=os.path.join(self.d, 'config.json')))
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.read('GPU-QUEUE.txt'), 'other-tool\r\n')

    def test_others_flag_is_never_touched_and_cancel_leaves_queue(self):
        self.write('GPU-QUEUE.txt', '')
        self.write('GPU-WINDOW-ACTIVE', 'owner=other-tool pid=1')
        p = self.start()
        time.sleep(2)
        os.remove(os.path.join(self.state, 'queued', 'j1.json'))
        p.wait(30)
        self.assertEqual(self.read('GPU-WINDOW-ACTIVE'), 'owner=other-tool pid=1')
        self.assertNotIn('prompt-builder', self.read('GPU-QUEUE.txt'))

    def test_sidecar_next_to_cpu_only_scorer(self):
        # 採点の窓（phase=score）が旗を持ち、VRAM が空いている：旗はそのまま、横の旗で 1 回分動き、自分の行は回す間も残る
        self.write('GPU-QUEUE.txt', 'scorer\r\n')
        self.write('GPU-WINDOW-ACTIVE', 'owner=scorer phase=score created=x pid=1 (scoring-window, ends by x)')
        p = self.start()
        self.assertEqual(p.wait(30), 0)
        seen = json.loads(self.read('seen.json'))
        self.assertIn('owner=prompt-builder phase=gen sidecar=1', seen['sidecar'])
        self.assertIn('prompt-builder', seen['queue'])
        self.assertTrue(seen['flag'].startswith('owner=scorer phase=score'))
        self.assertTrue(self.read('GPU-WINDOW-ACTIVE').startswith('owner=scorer phase=score'))
        self.assertFalse(os.path.exists(os.path.join(self.d, 'GPU-WINDOW-ACTIVE.sidecar')))
        self.assertEqual(self.read('GPU-QUEUE.txt'), 'scorer\r\n')

    def test_no_sidecar_next_to_gpu_holder_or_busy_vram(self):
        for flag, vram in (('owner=gpu-job phase=gen created=x pid=1', 500), ('owner=scorer phase=score created=x pid=1', 6000)):
            self.write('gate.json', json.dumps({'vram_used_mib': vram, 'gpu_temp_c': 40, 'free_commit_gib': 30}))
            self.write('GPU-QUEUE.txt', 'scorer\r\n')
            self.write('GPU-WINDOW-ACTIVE', flag)
            p = self.start()
            time.sleep(3)
            self.assertFalse(os.path.exists(os.path.join(self.d, 'seen.json')))
            self.assertFalse(os.path.exists(os.path.join(self.d, 'GPU-WINDOW-ACTIVE.sidecar')))
            self.assertFalse(self.status()['sidecar_ok'])
            p.kill(); p.wait(10)
            for n in ('worker.lock',):
                try: os.remove(os.path.join(self.state, n))
                except FileNotFoundError: pass

    def test_none_mode_runs_without_queue_or_flag_files(self):
        # 既定（譲り合わない）：順番表も旗も作らず、すぐ 1 回分動く
        os.remove(os.path.join(self.d, 'GPU-QUEUE.txt'))
        self.config('none')
        self.assertEqual(self.start().wait(30), 0)
        seen = json.loads(self.read('seen.json'))
        self.assertEqual((seen['flag'], seen['queue'], seen['sidecar']), (None, None, None))
        self.assertEqual(seen['args'][0], '--deadline')
        self.assertFalse(os.path.exists(os.path.join(self.d, 'GPU-QUEUE.txt')))
        self.assertFalse(os.path.exists(os.path.join(self.d, 'GPU-WINDOW-ACTIVE')))
        self.assertTrue(os.path.exists(os.path.join(self.state, 'done', 'j1.json')))

    def test_none_mode_still_waits_for_busy_vram(self):
        self.config('none')
        self.write('gate.json', json.dumps({'vram_used_mib': 6000, 'gpu_temp_c': 40, 'free_commit_gib': 30}))
        p = self.start()
        time.sleep(3)
        self.assertFalse(os.path.exists(os.path.join(self.d, 'seen.json')))
        self.assertIn('VRAM 使用中 6000 MiB', self.status()['reasons'])
        os.remove(os.path.join(self.state, 'queued', 'j1.json'))
        self.assertEqual(p.wait(30), 0)

    def test_status_is_read_only(self):
        r = subprocess.run([sys.executable, '-I', os.path.join(ROOT, 'gpu_turn.py'), '--status'], capture_output=True, text=True, encoding='utf-8',
                           env=dict(os.environ, PB_TEST_DIR=self.d, PB_STATE=self.state, PB_CONFIG=os.path.join(self.d, 'config.json')))
        st = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertEqual((st['lease'], st['pos'], st['queue'], st['would_start']), ('file', 2, ['other-tool'], False))
        self.assertEqual(self.read('GPU-QUEUE.txt'), 'other-tool\r\n')

    def test_dry_writes_nothing(self):
        p = self.start(PB_DRY='1')
        time.sleep(2)
        os.remove(os.path.join(self.state, 'queued', 'j1.json'))
        p.wait(30)
        self.assertEqual(self.read('GPU-QUEUE.txt'), 'other-tool\r\n')

    def test_gives_up_after_three_turns_without_progress(self):
        self.write('GPU-QUEUE.txt', '')
        self.write('stall', '')
        self.start().wait(60)
        with open(os.path.join(self.state, 'done', 'j1.json'), encoding='utf-8') as f:
            self.assertEqual(json.load(f)['status'], 'failed')
        self.assertFalse(os.path.exists(os.path.join(self.d, 'GPU-WINDOW-ACTIVE')))


class Runner(unittest.TestCase):
    def test_job_to_output_and_sidecar(self):
        d = tempfile.mkdtemp(prefix='pbrun-')
        self.addCleanup(shutil.rmtree, d, True)
        import common as C, runner as R
        for n in ('OUTPUTS', 'UPLOADS', 'QUEUED', 'RUNNING', 'DONE'):
            setattr(C, n, os.path.join(d, n.lower()))
        C.STATE, C.CANCEL_ALL, R.WORK, R.PIDFILE = d, os.path.join(d, 'stop'), os.path.join(d, 'comfy'), os.path.join(d, 'comfy.json')
        C.ensure_dirs()
        for n in ('input', 'output'):
            os.makedirs(os.path.join(R.WORK, n))
        C.write_json(os.path.join(C.QUEUED, 'j1.json'), {'id': 'j1', 'mode': 'anima', 'positive': 'p', 'negative': 'n', 'seed': 1,
                     'settings': {'width': 832, 'height': 1216, 'steps': 28, 'cfg': 5.5}})

        class FakeComfy:
            def __init__(self, profile, cpu=False):
                self.profile, self.p = profile, type('P', (), {'poll': lambda s: None})()

            def stop(self):
                pass

        def api(path, data=None):
            if path == '/prompt':
                with open(os.path.join(R.WORK, 'output', 'j1_00001_.png'), 'wb') as f:
                    f.write(b'png')
                return {'prompt_id': 'x'}
            return {'x': {'status': {'status_str': 'success'}}}

        R.Comfy, R.api, R.nvidia, R.log = FakeComfy, api, lambda: 50, lambda m: None
        R.run(time.time() + 600, 30.0)
        job = C.jobs_in(C.DONE)[0]
        self.assertEqual(job['status'], 'done', job)
        out = os.path.join(C.OUTPUTS, job['files'][0])
        self.assertTrue(os.path.isfile(out))
        side = C.read_json(os.path.splitext(out)[0] + '.json')
        self.assertEqual((side['model'], side['seed'], side['positive'], side['negative']), ('animagine-xl-4.0', 1, 'p', 'n'))


if __name__ == '__main__':
    unittest.main()
