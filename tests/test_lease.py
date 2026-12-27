"""lease.py（ファイルで GPU を譲り合う道具）の単体テスト。"""
import os, shutil, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import lease as L


class Lease(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix='pblease-')
        self.addCleanup(shutil.rmtree, self.d, True)
        self.q, self.f = os.path.join(self.d, 'Q.txt'), os.path.join(self.d, 'FLAG')

    def test_queue_read_write_and_bom(self):
        self.assertIsNone(L.read_queue(self.q))
        with open(self.q, 'w', encoding='utf-8', newline='') as h:
            h.write('\ufeffa\r\n o;?b \n\n')
        self.assertEqual(L.read_queue(self.q), ['a', 'b'])
        L.write_queue(self.q, ['a', 'b', 'me'])
        with open(self.q, 'rb') as h:
            self.assertEqual(h.read(), b'a\r\nb\r\nme\r\n')
        self.assertTrue(L.remove_queue_line(self.q, 'me'))
        self.assertFalse(L.remove_queue_line(self.q, 'me'))
        self.assertEqual(L.read_queue(self.q), ['a', 'b'])

    def test_flag_is_exclusive_and_only_owner_removes(self):
        self.assertTrue(L.create_flag_exclusive(self.f, 'owner=me phase=gen pid=1'))
        self.assertFalse(L.create_flag_exclusive(self.f, 'owner=other phase=gen pid=2'))
        self.assertEqual(L.flag_owner(self.f), 'me')
        self.assertFalse(L.remove_own_flag(self.f, 'other'))
        self.assertTrue(os.path.exists(self.f))
        self.assertTrue(L.remove_own_flag(self.f, 'me'))
        self.assertFalse(os.path.exists(self.f))
        self.assertEqual([n for n in os.listdir(self.d) if n.endswith('.tmp')], [])

    def test_cpu_only_holder(self):
        g = {'flag': True, 'flag_text': 'owner=x phase=score pid=1', 'vram_used_mib': 300}
        self.assertTrue(L.cpu_only_holder(g))
        self.assertTrue(L.cpu_only_holder({**g, 'flag_text': 'owner=x gpu=none'}))
        self.assertFalse(L.cpu_only_holder({**g, 'flag_text': 'owner=x phase=gen'}))
        self.assertFalse(L.cpu_only_holder({**g, 'vram_used_mib': 6000}))
        self.assertFalse(L.cpu_only_holder({**g, 'flag': False}))
        self.assertEqual(L.holder_name(g['flag_text']), 'x')


if __name__ == '__main__':
    unittest.main()
