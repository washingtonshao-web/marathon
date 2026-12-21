"""Exercise the actual release ZIP with an empty home. Reviews are local fixtures."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]


class CleanInstall(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        (ROOT / ".tmp").mkdir(exist_ok=True)
        subprocess.run([sys.executable, str(ROOT / 'tools/make_zip.py')], check=True)
        cls.zip = ROOT / "dist/marathon-skill.zip"

    def test_release(self):
        for profile, folder, reviewers in (
            ('codex-only', '.codex', ('astra-a', 'astra-b')),
            ('claude-only', '.claude', ('fable-a', 'fable-b')),
            ('gemini-only', '.gemini/config', ('neon-a', 'neon-b')),
            ('codex', '.codex', ('fable', 'astra')),
        ):
            with self.subTest(profile=profile), tempfile.TemporaryDirectory(dir=ROOT / '.tmp') as td:
                home = Path(td) / 'new home'
                home.mkdir()
                env = {k: v for k, v in os.environ.items() if k.upper() in {
                    'SYSTEMROOT','WINDIR','COMSPEC','PATH','PATHEXT','LANG','TEMP','TMP','SYSTEMDRIVE'}}
                env.update(HOME=str(home), USERPROFILE=str(home), PYTHONUTF8='1', PYTHONDONTWRITEBYTECODE='1',
                           GIT_CONFIG_NOSYSTEM='1', GIT_CEILING_DIRECTORIES=td,
                           GIT_AUTHOR_NAME='Fixture', GIT_COMMITTER_NAME='Fixture',
                           GIT_AUTHOR_EMAIL='test@localhost', GIT_COMMITTER_EMAIL='test@localhost')
                def run(*args, fail=False):
                    r = subprocess.run(args, env=env, cwd=home, capture_output=True,
                                       encoding='utf-8', errors='replace', stdin=subprocess.DEVNULL, timeout=30)
                    self.assertEqual(r.returncode != 0, fail, (args, r.stdout, r.stderr))
                    return r.stdout
                with zipfile.ZipFile(self.zip) as z:
                    z.extractall(home)
                pkg = home / 'marathon'
                inst = [sys.executable, pkg / 'install/install.py', '--profile', profile]
                skills = home / folder / 'skills'
                companion = skills / 'de-ai/SKILL.md'
                companion.parent.mkdir(parents=True)
                companion.write_text('Keep my copy', encoding='utf-8')
                run(*inst)
                self.assertEqual(companion.read_text(), 'Keep my copy')
                cli = [sys.executable, skills / 'marathon/scripts/marathon.py']
                d = home / 'test project'
                run(*cli, 'init', d, '--title', 'Offline example', '--type', 'site', '--profile', profile)
                models = run(*cli, 'config', d, '--models')
                if profile.endswith('-only'):
                    for other in {'agy','codex','claude'} - {profile.split('-')[0].replace('gemini','agy')}:
                        self.assertNotIn(' ' + other + ' ', models)
                    for root in {'.claude','.gemini/config','.codex'} - {folder}:
                        self.assertFalse((home / root / 'skills/marathon').exists())
                (d / 'CHARTER.md').write_text('RUBRIC: accuracy=60, clarity=40\n| G1 | works | ✅ |\n', encoding='utf-8')
                (d / 'index.html').write_text('<h1>Ready</h1>', encoding='utf-8')
                git = ['git', '-C', d]
                run(*git, 'add', '.')
                run(*git, 'commit', '-m', 'Example')
                sha = run(*git, 'rev-parse', 'HEAD').strip()
                run(*cli, 'evidence', d, '--round', '1')
                reports = []
                for label in reviewers:
                    path = d / 'audits/round-1' / (label + '.md')
                    path.write_text(f'Fixture\nREVIEWER: {label}\nARTIFACT: {sha}\nSCORES: accuracy=9, clarity=9\nVERDICT: PASS critical=0 major=0\nUSE: yes\n', encoding='utf-8')
                    reports.extend(['--from', path])
                score = [*cli, 'score', d, '--round', '1', '--final']
                run(*score, *reports[:2], fail=True)
                result = run(*score, *reports)
                self.assertIn('90', result)
                run(*cli, 'set', d, '--status', 'done', '--reason', 'verified locally')
                self.assertIn('done', run(*cli, 'status', d))
                revamp = home / 'revamp'
                run(*cli, 'init', revamp, '--type','site','--revamp','go','--go-quote','release when approved','--title','Update')
                self.assertIn('replace the original once DELIVER (report-only) holds', (revamp/'CHARTER.md').read_text(encoding='utf-8'))
                run(*inst, '--uninstall')
                self.assertFalse((skills / 'marathon').exists())
                self.assertEqual(companion.read_text(), 'Keep my copy')
                print(profile, 'install / init / commit / evidence / score / done / uninstall OK')


if __name__ == '__main__':
    unittest.main(verbosity=2)
