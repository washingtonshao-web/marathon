"""The release ZIP keeps a project going by itself: both hooks are in it and work without any other program (2026-12-28)."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import hooks_check  # noqa: E402


class BuiltInHooks(unittest.TestCase):
    def test_release_zip(self):
        subprocess.run([sys.executable, str(ROOT / 'tools/make_zip.py')], check=True, stdin=subprocess.DEVNULL)
        with tempfile.TemporaryDirectory() as td:
            with zipfile.ZipFile(ROOT / 'dist/marathon-skill.zip') as z:
                z.extractall(td)
            self.assertIn('both hooks', hooks_check.check(Path(td) / 'marathon'))
            scripts = Path(td) / 'marathon/skill/marathon/scripts'
            (scripts / 'compact_hook.py').unlink()
            with self.assertRaises(ValueError):
                hooks_check.check(Path(td) / 'marathon')


if __name__ == '__main__':
    unittest.main(verbosity=2)
