#!/usr/bin/env python3
"""Install the Marathon skill and its de-ai companion; shared by the native launchers."""
from __future__ import annotations
import argparse
import datetime as dt
import json
import os
from pathlib import Path
import shutil
import sys
import uuid


def remove_hook(home, roots):
    settings = home / '.claude/settings.json'
    if not settings.exists(): return
    before = settings.read_text(encoding='utf-8-sig')
    data = json.loads(before)
    ours = {(root / 'skills/marathon/scripts' / name).resolve().as_posix()
            for root in roots for name in ('stop_hook.py', 'compact_hook.py')}
    def owned(command):
        command = command.replace(chr(92), '/').strip().replace('~/', home.as_posix() + '/')
        return any(command.endswith('"' + path + '"') or command.endswith(" '" + path + "'")
                   or command.endswith(' ' + path) for path in ours)
    changed = False
    for event in ('Stop', 'PreCompact', 'SessionStart'):
        entries = data.get('hooks', {}).get(event, [])
        kept = []
        for entry in entries:
            hooks = entry.get('hooks', [])
            remaining = [h for h in hooks if not owned(h.get('command', ''))]
            if remaining or not hooks: kept.append(dict(entry, hooks=remaining) if hooks else entry)
        if kept != entries:
            changed = True
            if kept: data['hooks'][event] = kept
            else: data['hooks'].pop(event, None)
    if not changed: return
    temporary = settings.with_name('.marathon-settings-' + uuid.uuid4().hex + '.tmp')
    try:
        temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
        if settings.read_text(encoding='utf-8-sig') != before:
            raise SystemExit('settings.json changed during uninstall; rerun uninstall to remove its Marathon hooks.')
        temporary.replace(settings)
    finally:
        temporary.unlink(missing_ok=True)


# Marathon and the de-ai skill its reviews use (去AI味: on-demand rewrite of machine-sounding prose).
SKILLS = ('marathon', 'de-ai')
PACKAGE = Path(__file__).resolve().parents[1] / 'skill'


def install_one(root, name, uninstall, replace_de_ai=False):
    parent = root / 'skills'
    target = parent / name
    marker = target / '.marathon-bundle'
    if name == 'de-ai' and target.exists() and not marker.is_file() and (uninstall or not replace_de_ai):
        print('Keeping existing companion ' + str(target))
        return
    if name == 'marathon' and target.exists() and not marker.is_file():
        if uninstall or (target / 'scripts/gpu.py').exists() or (target / 'scripts/agy_route.py').exists():
            print('Keeping unmanaged skill ' + str(target))
            return
    if target.is_symlink() or (target.exists() and not target.is_dir()):
        raise SystemExit('Refusing non-directory or linked target: ' + str(target))
    backup_root = root / 'marathon-backups'
    backups = sorted(backup_root.glob(name + '-*')) if backup_root.exists() else []
    if any(p.is_symlink() or not p.is_dir() for p in backups):
        raise SystemExit('Refusing linked or non-directory backup')
    if uninstall:
        if target.exists(): shutil.rmtree(target)
        if backups:
            parent.mkdir(parents=True, exist_ok=True)
            backups[-1].rename(target)
            print('Restored ' + str(target))
        else: print('Removed ' + str(target))
        return
    if not (PACKAGE / name / 'SKILL.md').is_file(): raise SystemExit('Missing skill/' + name + '/SKILL.md; unzip the whole package first.')
    parent.mkdir(parents=True, exist_ok=True)
    backup_root.mkdir(parents=True, exist_ok=True)
    staging = backup_root / ('.marathon-install-' + uuid.uuid4().hex[:12])
    backup = None
    try:
        shutil.copytree(PACKAGE / name, staging, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        (staging / '.marathon-bundle').write_text('Marathon ' + VERSION, encoding='utf-8')
        if target.exists():
            stamp = dt.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
            backup = backup_root / (name + '-' + stamp)
            target.rename(backup)
            print('Backed up ' + str(backup))
        staging.rename(target)
    except BaseException:
        if backup and backup.exists() and not target.exists(): backup.rename(target)
        raise
    finally:
        if staging.exists(): shutil.rmtree(staging)
    print('Installed ' + str(target))


VERSION = (PACKAGE.parent / 'VERSION').read_text(encoding='utf-8').strip()
NEEDS = {'codex-only': ('codex',), 'claude-only': ('claude',), 'gemini-only': ('agy',),
         'codex': ('codex', 'claude')}


def check(profile):
    found = {exe: bool(shutil.which(exe)) for exe in ('git', 'codex', 'claude', 'agy')}
    preferred = profile or next((p for p in ('codex', 'codex-only', 'claude-only', 'gemini-only')
                                 if all(found[x] for x in NEEDS[p])), None)
    print('Marathon', VERSION, '| Python', sys.version.split()[0])
    for exe, present in found.items():
        print(exe, 'found' if present else 'not found')
    print('Suggested profile:', preferred or 'install a supported CLI first')
    print('Only executable discovery. Sign-in, models and quota have not been tested.')
    if preferred:
        print('Ask your agent to use profile=' + preferred + ' for this project.')
    return bool(found['git'] and preferred and all(found[x] for x in NEEDS[preferred]))


def main():
    if sys.version_info < (3, 10):
        raise SystemExit('Python 3.10 or newer is required: https://www.python.org/downloads/')
    ap = argparse.ArgumentParser(description=__doc__)
    action = ap.add_mutually_exclusive_group()
    action.add_argument('--uninstall', action='store_true')
    action.add_argument('--check', action='store_true', help='check local prerequisites without writing')
    ap.add_argument('--profile', choices=NEEDS, help='select CLI targets for installation or checks')
    ap.add_argument('--replace-de-ai', action='store_true', help='back up and replace an existing companion')
    a = ap.parse_args()
    if a.check:
        raise SystemExit(0 if check(a.profile) else 1)
    home = Path(os.environ.get('HOME') or os.environ.get('USERPROFILE') or Path.home()).expanduser().resolve()
    paths = {'claude': home / '.claude',
             'codex': Path(os.environ.get('CODEX_HOME') or home / '.codex').expanduser().resolve(),
             'agy': home / '.gemini/config'}
    if a.profile:
        roots = [paths[exe] for exe in NEEDS[a.profile]]
    else:
        roots = [d for exe, d in paths.items() if d.is_dir()
                 or (exe == 'agy' and d.parent.is_dir())
                 or (exe == 'codex' and os.environ.get('CODEX_HOME'))]
        if not a.uninstall:
            roots.extend(d for exe, d in paths.items() if shutil.which(exe))
            roots = roots or [paths['claude']]
    if a.uninstall:
        managed = [root for root in roots if (root / 'skills/marathon/.marathon-bundle').is_file()]
        if managed:
            remove_hook(home, managed)
    for root in dict.fromkeys(roots):
        if any((root / 'skills/marathon/scripts' / script).exists() for script in ('gpu.py', 'agy_route.py')):
            print('Keeping local edition: ' + str(root))
            continue
        for name in SKILLS:
            install_one(root, name, a.uninstall, a.replace_de_ai)
    if not a.uninstall:
        check(a.profile)
        print('In your selected CLI, say: use marathon to build ...')


if __name__ == '__main__':
    main()
