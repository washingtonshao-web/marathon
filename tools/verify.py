"""Run release checks in isolated homes, without credentials or live AI calls."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / ".tmp"
OUT.mkdir(exist_ok=True)


def main():
    tests = [*sorted((ROOT / "tools").glob("test_*.py")),
             *sorted((ROOT / "skill").rglob("test_*.py"))]
    if sys.argv[1:]:
        want = set(sys.argv[1:])
        tests = [t for t in tests if t.stem in want]
        if {t.stem for t in tests} != want:
            raise SystemExit("unknown test selection")
    failed = []
    for test in tests:
        log = OUT / (test.stem + ".log")
        start = time.monotonic()
        with tempfile.TemporaryDirectory(dir=OUT) as td:
            env = {k: v for k, v in os.environ.items() if k.upper() in {
                'SYSTEMROOT', 'WINDIR', 'COMSPEC', 'PATH', 'PATHEXT', 'OS', 'LANG', 'LC_ALL', 'PROCESSOR_ARCHITECTURE',
                'NUMBER_OF_PROCESSORS', 'PROGRAMFILES', 'PROGRAMFILES(X86)', 'SYSTEMDRIVE'}}
            env.update(HOME=td, USERPROFILE=td, LOCALAPPDATA=td, APPDATA=td, TEMP=td, TMP=td, TMPDIR=td,
                       PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1", PYTHONIOENCODING="utf-8",
                       GIT_CONFIG_COUNT='0', GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0",
                       GIT_AUTHOR_NAME="Test", GIT_COMMITTER_NAME="Test",
                       GIT_AUTHOR_EMAIL="test@localhost", GIT_COMMITTER_EMAIL="test@localhost")
            with log.open('wb') as f:
                result = subprocess.run([sys.executable, str(test)], env=env, cwd=ROOT,
                                        stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        print(test.name, result.returncode, round(time.monotonic() - start, 1), 's', flush=True)
        if result.returncode:
            failed.append(test.name)
            print(log.read_text(encoding="utf-8", errors="replace")[-1200:], flush=True)
    if failed:
        raise SystemExit("Failed: " + ', '.join(failed))


if __name__ == "__main__":
    main()
