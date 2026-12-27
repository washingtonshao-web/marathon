"""Both hooks are built in: refuse a Marathon that does not keep itself going (2026-12-28).

People install only Marathon. It may not count on any other program to wake a lead that stops: it would simply end at the first
finished turn. This runs an edition for real in an empty home, where such a program (Falcon Toolkit) seems to be present, and
wants both hooks installed, working and removed again. The same file is in the public repository (tools/, run on the ZIP before
every release) and in the private one (run on every candidate and before the download page changes). Keep the two identical.

    python hooks_check.py FOLDER     a checkout, a candidate, or an unpacked marathon-skill.zip
"""
from pathlib import Path
import json, os, shlex, shutil, subprocess, sys, tempfile, time

SID = 'hook-check-session'
KEEP = {'SYSTEMROOT', 'WINDIR', 'COMSPEC', 'PATH', 'PATHEXT', 'LANG', 'TEMP', 'TMP', 'SYSTEMDRIVE'}
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def check(repo, init=()):
    skill = Path(repo) / 'skill' / 'marathon'
    def need(ok, what):
        if not ok:
            raise ValueError('Marathon must bring both hooks itself: ' + what)
    for name in ('marathon.py', 'stop_hook.py', 'compact_hook.py'):
        need((skill / 'scripts' / name).is_file(), name + ' is missing')
    need(not (skill / 'scripts' / 'keeper.py').exists(), 'keeper.py hands leads to another program and may not be shipped')
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        home = Path(td) / 'home'
        shutil.copytree(skill, home / '.claude/skills/marathon', ignore=shutil.ignore_patterns('__pycache__'))
        state = home / '.claude/marathon'
        state.mkdir()
        (state / 'falcon-keeper.json').write_text(json.dumps({'protocol': 1, 'version': '99.0.0', 'utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}))
        env = {k: v for k, v in os.environ.items() if k.upper() in KEEP}
        env.update(HOME=str(home), USERPROFILE=str(home), PYTHONUTF8='1', PYTHONDONTWRITEBYTECODE='1', GIT_CONFIG_NOSYSTEM='1',
                   GIT_AUTHOR_NAME='Fixture', GIT_COMMITTER_NAME='Fixture', GIT_AUTHOR_EMAIL='test@localhost',
                   GIT_COMMITTER_EMAIL='test@localhost', CLAUDE_CODE_SESSION_ID=SID, CLAUDE_CODE_ENTRYPOINT='claude-desktop')
        def run(args, data=''):
            r = subprocess.run([str(x) for x in args], env=env, cwd=home, input=data.encode(), capture_output=True, timeout=60, creationflags=NO_WINDOW)
            need(r.returncode == 0, (r.stdout + r.stderr).decode('utf-8', 'replace')[-600:])
            return r.stdout.decode('utf-8', 'replace')
        def hooks():
            p = home / '.claude/settings.json'
            found = json.loads(p.read_text(encoding='utf-8')).get('hooks', {}) if p.exists() else {}
            return {e: [(h['command'], x.get('matcher') or '', h.get('type'), bool(h.get('async'))) for x in rows for h in x['hooks']]
                    for e, rows in found.items()}
        cli = [sys.executable, home / '.claude/skills/marathon/scripts/marathon.py']
        project = home / 'project'
        run([*cli, 'init', project, '--title', 'Hook check', '--type', 'site', *init])
        run([*cli, 'set', project, 'next=the hook check step'])
        run([*cli, 'set', project, '--status', 'running', '--reason', 'hook check'])
        now = hooks()
        need(sorted(now) == ['PreCompact', 'SessionStart', 'Stop'], 'a running project installs ' + (', '.join(sorted(now)) or 'no hook'))
        for event, script, matchers in (('Stop', 'stop_hook.py', ('', '*')), ('PreCompact', 'compact_hook.py', ('', '*')),
                                        ('SessionStart', 'compact_hook.py', ('', '*', 'compact'))):
            command, matcher, kind, background = now[event][0]
            need(len(now[event]) == 1 and script in command and matcher in matchers and kind == 'command' and not background,
                 f'{event} is wired wrongly: {now[event]}')
        def fire(event, sid=SID, **extra):
            return run(shlex.split(now[event][0][0]), json.dumps(dict(extra, session_id=sid, hook_event_name=event)))
        need(json.loads(fire('Stop') or '{}').get('decision') == 'block', 'the Stop hook lets a running lead stop')
        need(str(project) in fire('PreCompact', trigger='auto'), 'the compaction hook gives the summary no rules')
        said = json.loads(fire('SessionStart', source='compact') or '{}').get('hookSpecificOutput', {})
        need('STATE.md' in said.get('additionalContext', ''), 'a compacted lead is not sent back to its files')
        need(not fire('Stop', sid='another-session').strip(), 'the Stop hook touches other sessions')
        run([*cli, 'set', project, '--status', 'paused', '--reason', 'checked'])
        need(not hooks(), 'the hooks stay after the last project')
    return 'both hooks installed, working and removed, without any other program'


if __name__ == '__main__':
    print(check(sys.argv[1]))
