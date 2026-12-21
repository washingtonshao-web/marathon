"""Offline single-provider runs. Exercise the real ledger, detached worktree and report delivery."""
import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import codex_worker as cw
import compact_hook as compact


class WorkerProfiles(unittest.TestCase):
    def setUp(self):
        scratch = Path(__file__).resolve().parents[3] / ".tmp"
        scratch.mkdir(exist_ok=True)
        ctx = tempfile.TemporaryDirectory(dir=scratch)
        self.addCleanup(ctx.cleanup)
        self.home = Path(ctx.name)
        self.d = self.home / "project"
        self.d.mkdir()
        self.env = {"GIT_CONFIG_COUNT": "0", "HOME": str(self.home), "USERPROFILE": str(self.home), "CODEX_HOME": str(self.home / ".codex"),
                    "CODEX_WORKER_EXE": "stub-codex", "AGY_WORKER_EXE": "stub-gemini", "MARATHON_NO_LOAD_GATE": "1",
                    "MARATHON_NORMAL_PRIORITY": "1", "MARATHON_API_BASE_URL": "", "MARATHON_API_KEY": ""}
        for mock in (patch.dict(os.environ, self.env), patch.object(cw.m, "HOME", self.home / ".claude"),
                     patch.object(cw.m, "BACKENDS_FILE", self.home / "backends"), patch.object(cw, "AGY_SHADOW", self.home / "views"),
                     patch.object(cw, "codex_probe", return_value=""), patch.object(cw, "auto_pick", side_effect=AssertionError),
                     patch.object(cw, "run_codex", side_effect=self.fake)):
            mock.start()
            self.addCleanup(mock.stop)
        (self.home / ".gemini").mkdir()
        # Avoid creating a home view with links to the project and a recursive .tmp tree.
        env = patch.object(cw, "agy_env", return_value=self.env)
        env.start()
        self.addCleanup(env.stop)
        (self.home / ".gemini" / cw.AGY_TOKEN).write_text("{}", encoding="utf-8")
        self.calls = []
        self.report_model = self.report_sha = self.thread = None

    def prepare(self, profile):
        self.profile = profile
        cw.git(self.d, "init", "-q", "-b", "main")
        with patch.object(sys, "argv", ["marathon.py", "init", str(self.d), "--profile", profile, "--type", "site",
                                       "--title", "portable"]), contextlib.redirect_stdout(io.StringIO()):
            cw.m.main()
        (self.d / "brief.md").write_text("Check the candidate", encoding="utf-8")
        cw.git(self.d, "add", ".")
        cw.git(self.d, "-c", "user.name=Test", "-c", "user.email=test\x40example.invalid",
               "-c", f"core.hooksPath={self.home / 'no-hooks'}", "commit", "-qm", "candidate")
        self.sha = cw.git(self.d, "rev-parse", "HEAD")

    def fake(self, cmd, cwd, prompt, events, err, minutes, env=None, summary=None):
        self.calls.append(cmd)
        self.assertEqual(self.sha, cw.git(cwd, "rev-parse", "HEAD"))
        thread = self.thread or "thread-" + str(len(self.calls))
        response = ("DONE\nREVIEWER: placeholder\nARTIFACT: " + (self.report_sha or self.sha)
                    + "\nSCORES: quality=8\nVERDICT: FAIL critical=1 major=0\nUSE: no\n")
        if self.profile == "gemini-only":
            self.assertEqual(cmd[0], "stub-gemini")
            self.assertNotIn("--dangerously-skip-permissions", cmd)
            self.assertEqual(cmd[cmd.index("--mode") + 1], "plan")
            self.assertIn("write_file(*)", json.loads(cmd[cmd.index("--settings") + 1])["permissions"]["deny"])
            model = cmd[cmd.index("--model") + 1]
            data = [{"event": "result", "result": {"conversation_id": thread, "status": "SUCCESS", "response": response,
                                                     "model": self.report_model or model, "effort": "high"}}]
        else:
            self.assertEqual(cmd[0], "stub-codex")
            self.assertIn('sandbox_mode="read-only"', cmd)
            model = cmd[cmd.index("-m") + 1]
            data = [{"type": "thread.started", "thread_id": thread}, {"type": "turn.completed", "model": self.report_model or model}]
            summary.write_text(response, encoding="utf-8")
        events.write_text("\n".join(map(json.dumps, data)), encoding="utf-8")
        err.write_text("", encoding="utf-8")
        return 0, 0

    def gate(self, wid, label, *flags):
        report = f"audits/round-1/{label}.md"
        args = ["codex_worker.py", "run", str(self.d), "--class", "gate", "--id", wid, "--sha", self.sha,
                "--brief", str(self.d / "brief.md"), "--out", report, *flags]
        with patch.object(sys, "argv", args), contextlib.redirect_stdout(io.StringIO()):
            cw.main()
        return self.d / report

    def pair(self, profile, role, foreign):
        self.prepare(profile)
        with self.assertRaises(SystemExit):
            self.gate("wrong", role + "-a", "--model", foreign)
        with self.assertRaises(SystemExit):
            self.gate("wrong", "other")
        self.assertEqual(self.calls, [])
        for suffix in ("a", "b"):
            label = role + "-" + suffix
            report = self.gate(suffix, label)
            self.assertIn("REVIEWER: " + label, report.read_text(encoding="utf-8"))
        rows = cw.read_workers(self.d)
        self.assertEqual(["done", "done"], [r["status"] for r in rows])
        self.assertNotEqual(rows[0]["thread"], rows[1]["thread"])
        self.assertTrue(all("sha=" + self.sha in r["note"] for r in rows))
        with self.assertRaises(SystemExit):
            self.gate("a", role + "-b")
        self.assertEqual(len(self.calls), 2)

    def test_codex(self):
        self.pair("codex-only", "astra", "neon")

    def test_gemini(self):
        self.pair("gemini-only", "neon", "astra")

    def test_claude_is_native(self):
        self.prepare("claude-only")
        with self.assertRaisesRegex(SystemExit, "natively"):
            self.gate("a", "fable-a")
        self.assertEqual(self.calls, [])

    def test_bad_evidence(self):
        self.prepare("gemini-only")
        self.report_model = "different"
        self.assertFalse(self.gate("wrong", "neon-a").exists())
        self.report_model, self.report_sha = None, "different"
        self.assertFalse(self.gate("bad", "neon-a").exists())
        self.report_sha, self.thread = None, "reused"
        self.assertTrue(self.gate("one", "neon-a").exists())
        self.assertFalse(self.gate("two", "neon-b").exists())

    def test_minimal_permissions(self):
        for readonly, codex_mode, gemini_mode in ((False, "workspace-write", "accept-edits"), (True, "read-only", "plan")):
            args = cw.base_cmd("astra", "high", readonly, self.home / "summary.md")
            self.assertIn(f'sandbox_mode="{codex_mode}"', args)
            self.assertIn("service_tier=default", args)
            agy = cw.agy_cmd("neon", "high", 1, readonly)
            self.assertEqual(agy[agy.index("--mode") + 1], gemini_mode)
            self.assertNotIn("--dangerously-skip-permissions", agy)
        with self.assertRaises(SystemExit):
            cw.agy_home("outside")

    def test_overloaded_workers_wait(self):
        from types import SimpleNamespace
        checks = [(False, "cpu", {}), (False, "cpu", {}), (True, "ready", {})]
        limits = SimpleNamespace(check=lambda _: checks.pop(0))
        with patch.dict(os.environ, {"MARATHON_NO_LOAD_GATE": "0"}), patch.dict(sys.modules, {"load_limits": limits}), \
                patch.object(cw.time, "sleep") as sleep, contextlib.redirect_stdout(io.StringIO()):
            cw.wait_for_room("test", note_min=0)
        self.assertEqual(sleep.call_count, 2)
        self.assertFalse(checks)

    def test_user_words(self):
        prompts = self.d / "PROMPTS.md"
        prompts.write_text("Already logged\n", encoding="utf-8")
        transcript = self.home / "session.jsonl"
        def turn(content, **flags):
            return json.dumps(dict(type="user", timestamp="2026-01-02T00:00:00Z", message={"content": content}, **flags))
        transcript.write_text("\n".join([turn("Already logged"), turn("New request"), turn("hidden", isMeta=True),
                                         turn([{"type": "tool_result", "text": "tool output"}])]), encoding="utf-8")
        self.assertEqual(compact.save_owner_words(self.d, {}, transcript), 0)
        fm = {"started": "2026-01-01T00:00:00Z"}
        self.assertEqual(compact.save_owner_words(self.d, fm, transcript), 1)
        self.assertEqual(compact.save_owner_words(self.d, fm, transcript), 0)
        self.assertNotIn("hidden", prompts.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
