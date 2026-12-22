"""An EXE must work in the project folder, not in its temporary unpack folder (12-22).   py -3.12 -B test_bw_real_file.py"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))


class RealFile(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix='realfile_', dir=os.environ.get('BW_TEST_TMP') or None)
        self.mei, self.tools = os.path.join(self.t, 'tmp', '_MEI1'), os.path.join(self.t, 'project', 'tools')
        for d in (self.mei, self.tools, os.path.join(self.mei, 'pack'), os.path.join(self.tools, 'pack')):
            os.makedirs(d, exist_ok=True)
        shutil.copy2(os.path.join(HERE, 'bw_paths.py'), self.mei)
        body = 'import os\nWHO = %r\nROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))\n'
        for d, who in ((self.mei, 'packed'), (self.tools, 'disk')):
            for n in ('maker_core.py', 'pack/__init__.py', 'pack/part.py'):
                with open(os.path.join(d, n), 'w') as f:
                    f.write(body % who)
        with open(os.path.join(self.mei, 'only_packed.py'), 'w') as f:
            f.write(body % 'packed')

    def run_frozen(self, code):
        with open(os.path.join(self.t, 'config.json'), 'w') as f:             # the project comes from the settings file, as in a real EXE
            json.dump({'workbench': os.path.dirname(self.tools)}, f)
        head = ('import sys\nsys.frozen = True\nsys._MEIPASS = %r\nsys.path.insert(0, %r)\nimport bw_paths\nbw_paths._use_real_files()\nimport os\n' % (self.mei, self.mei))
        r = subprocess.run([sys.executable, '-B', '-c', head + textwrap.dedent(code)], capture_output=True, text=True, timeout=60,
                           env=dict(os.environ, BW_TOOLS_SETTINGS=os.path.join(self.t, 'config.json'), BW_WORKBENCH=''))
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.split()

    def test_module_knows_the_project_and_stays_the_packed_one(self):
        out = self.run_frozen('''
            sys.path.insert(0, %r)        # what most tools do with their own folder
            import maker_core, pack.part, only_packed
            print(maker_core.WHO, os.path.basename(maker_core.ROOT), pack.part.WHO, os.path.basename(pack.part.ROOT), os.path.basename(only_packed.ROOT))''' % self.tools)
        self.assertEqual(out, ['packed', 'project', 'packed', 'tools', 'tmp'])

    def test_real_file(self):
        out = self.run_frozen('''
            m = sys._MEIPASS
            for p in (os.path.join(m, 'maker_core.py'), os.path.join(m, 'only_packed.py'), os.path.join(os.path.dirname(m), 'x.py'), 'C:/else/maker_core.py'):
                print(bw_paths.real_file(p).replace(os.sep, '/').split('/')[-2])''')
        self.assertEqual(out, ['tools', '_MEI1', 'tmp', 'else'])

    def test_main_program_is_called_py_in_an_exe(self):
        for d in (self.tools, self.mei):
            with open(os.path.join(d, 'window.pyw'), 'w') as f:
                f.write('import os, sys, maker_core\nWHO = %r\nprint(WHO, maker_core.WHO, __name__, os.path.basename(__file__), os.path.basename(os.path.dirname(os.path.abspath(__file__))), *sys.argv[1:])'
                        % ('disk' if d == self.tools else 'packed'))
        out = self.run_frozen('print(bw_paths.real_file(os.path.join(sys._MEIPASS, "window.py")).replace(os.sep, "/").split("/")[-2:])')
        self.assertEqual(out, ["['tools',", "'window.pyw']"])
        for start in ('sys._MEIPASS', repr(self.tools)):                    # a tool that starts its own file again: the packed code, the real folder
            out = self.run_frozen('bw_paths._run_child([os.path.join(%s, "window.pyw"), "--cli"])' % start)
            self.assertEqual(out, ['packed', 'packed', '__main__', 'window.pyw', 'tools', '--cli'])

    def test_helper_scripts(self):
        run = 'bw_paths._run_child([%s])'
        with open(os.path.join(self.tools, 'only_disk.py'), 'w') as f:
            f.write('import maker_core; print("disk script", maker_core.WHO)')
        with open(os.path.join(self.mei, 'only_mei.py'), 'w') as f:
            f.write('import os; print(os.path.basename(os.path.dirname(__file__))); raise SystemExit(3)')
        self.assertEqual(self.run_frozen(run % repr(os.path.join(self.tools, 'only_disk.py'))), ['disk', 'script', 'packed'])
        with self.assertRaises(AssertionError):                              # the exit code of the helper is kept
            self.run_frozen(run % repr(os.path.join(self.mei, 'only_mei.py')))

    def test_every_import_still_works_and_ends(self):
        self.assertEqual(self.run_frozen('import runpy, json, sqlite3, tkinter, ctypes, maker_core; print("ok")'), ['ok'])

    def test_no_project_changes_nothing(self):
        shutil.move(self.tools, self.tools + '_gone')
        self.assertEqual(self.run_frozen('import maker_core; print(maker_core.WHO, os.path.basename(maker_core.ROOT))'), ['packed', 'tmp'])

    def test_plain_python_changes_nothing(self):
        r = subprocess.run([sys.executable, '-B', '-c', 'import sys; sys.path.insert(0, %r); import bw_paths; print(bw_paths.real_file("a/b.py"))' % HERE], capture_output=True, text=True)
        self.assertEqual(r.stdout.strip(), 'a/b.py')

    def test_every_window_starts_with_it(self):
        miss = []
        for n in os.listdir(HERE):
            if n.endswith('.pyw') and n not in ('kronos_merge.pyw', 'bw_one_click.pyw'):
                with open(os.path.join(HERE, n), encoding='utf-8-sig') as f:
                    if 'real_file(__file__)' not in f.read():
                        miss.append(n)
        self.assertEqual(miss, [])


if __name__ == '__main__':
    unittest.main()
