import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest


class RunStabilityTest(unittest.TestCase):
    def test_running_script_survives_file_edit(self):
        source = Path(__file__).resolve().parents[1] / 'run'
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            launcher = root / 'run'
            launcher.write_bytes(source.read_bytes())
            python = root / '.venv/bin/python'
            python.parent.mkdir(parents=True)
            python.write_text('#!/bin/bash\ntouch started\nsleep 1\nexit 0\n')
            python.chmod(0o755)
            proc = subprocess.Popen(['bash', str(launcher), 'control'], cwd=root,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                    env={**os.environ, 'CAPSULE_DEVICE': 'noise'})
            try:
                deadline = time.monotonic() + 5
                while not (root / 'started').exists() and time.monotonic() < deadline:
                    time.sleep(.02)
                self.assertTrue((root / 'started').exists())
                with launcher.open('a') as f:
                    f.write('\necho "unfinished\n')
                out, err = proc.communicate(timeout=5)
                self.assertEqual(proc.returncode, 0, out + err)
                self.assertNotIn('unexpected EOF', err)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()


if __name__ == '__main__':
    unittest.main()
