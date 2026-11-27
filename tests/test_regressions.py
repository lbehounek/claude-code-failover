#!/usr/bin/env python3
"""Exercise public hook/handoff behavior using synthetic transcripts and local commands."""

import json
import os
from pathlib import Path
import shlex
import signal
import subprocess
import sys
import tempfile
import time
import unittest


ROOT = Path(__file__).resolve().parents[1]


class HandoffTests(unittest.TestCase):
    """Keep private scratch artifacts; no test calls a real agent or external service."""

    def setUp(self):
        """Create an isolated repository, Claude home and fallback state for each test."""
        self.work = Path(tempfile.mkdtemp(prefix="failover-regression-"))
        self.repo = self.work / "repo"
        self.repo.mkdir()
        self.env = dict(os.environ)
        for name in ("FAILOVER_ACTIVE", "FAILOVER_PAYLOAD", "FAILOVER_WAKE_FILE", "FAILOVER_TRACE"):
            self.env.pop(name, None)
        self.env.update({
            "CLAUDE_CONFIG_DIR": str(self.work / "claude"),
            "FAILOVER_HOME": str(self.work / "state"),
            "FAILOVER_CONFIG": str(self.work / "config.json"),
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_SYSTEM": os.devnull,
        })
        self.run_command(["git", "init", "-q"])
        self.run_command(["git", "config", "user.email", "test@example.com"])
        self.run_command(["git", "config", "user.name", "Test"])
        (self.repo / "tracked.txt").write_text("original\n")
        self.run_command(["git", "add", "."])
        self.run_command(["git", "commit", "-qm", "fixture"])
        self.configure("cat")

    def run_command(self, command, **kwargs):
        """Run a local fixture command and return its completed process with captured output."""
        return subprocess.run(command, cwd=self.repo, env=self.env, text=True, capture_output=True, check=True, **kwargs)

    def configure(self, command, **values):
        """Write one trusted synthetic command configuration; defaults never notify or selftest."""
        config = {"command": command, "auto": True, "wake": False, "notify": False, "selftest": False, "timeout": 5}
        config.update(values)
        Path(self.env["FAILOVER_CONFIG"]).write_text(json.dumps(config))

    def hook(self, event, sid="source", **values):
        """Emit a host-like payload and return the hook result, including transcript metadata."""
        transcript = Path(self.env["CLAUDE_CONFIG_DIR"]) / "projects" / "fixture" / (sid + ".jsonl")
        transcript.parent.mkdir(parents=True, exist_ok=True)
        if not transcript.exists():
            transcript.write_text(json.dumps({"type": "user", "sessionId": sid}) + "\n")
        payload = {"hook_event_name": event, "session_id": sid, "cwd": str(self.repo), "transcript_path": str(transcript)}
        payload.update(values)
        return subprocess.run([str(ROOT / "scripts/hook.sh")], input=json.dumps(payload), cwd=self.repo, env=self.env, text=True, capture_output=True, timeout=15)

    def handoff(self, text="Finish task", sid="source", **kwargs):
        """Invoke the real manual entry point with explicit identity and return its result."""
        return subprocess.run([str(ROOT / "scripts/handoff.sh"), "--session", sid], input=text, cwd=self.repo, env=self.env, text=True, capture_output=True, timeout=15, **kwargs)

    def automatic_result(self):
        """Wait for a detached synthetic handoff and return its run directory."""
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            runs = list((self.work / "state" / "runs").glob("*/result.md"))
            if runs:
                return runs[0].parent
            time.sleep(0.05)
        self.fail("automatic handoff did not finish")

    def test_full_long_request_and_context_reach_fallback(self):
        """Preserve a long request's final restriction and all three identity fields."""
        request = "Work on tracked.txt. " + "ž" * 150000 + " DO NOT contact example.com."
        self.hook("UserPromptSubmit", prompt=request)
        self.hook("StopFailure", error="rate_limit", last_assistant_message="Rate limit")
        run = self.automatic_result()
        brief = (run / "stdout.log").read_text()
        self.assertTrue(request in brief, "fallback did not receive the exact complete Unicode request")
        self.assertIn('"session_id": "source"', brief)
        self.assertIn(str(self.repo), brief)
        self.assertIn("source.jsonl", brief)
        self.assertIn("before compaction", brief)

    def test_identity_environment_matches_brief(self):
        """Pass session, transcript and cwd via environment without shell interpolation."""
        self.configure("python3 -c 'import os,json; print(json.dumps({k:os.environ[k] for k in (\"FAILOVER_SESSION_ID\",\"FAILOVER_TRANSCRIPT_PATH\",\"FAILOVER_CWD\")}))'")
        self.hook("UserPromptSubmit", prompt="Task")
        result = self.handoff()
        self.assertEqual(result.returncode, 0, result.stderr)
        run = next((self.work / "state" / "runs").iterdir())
        seen = json.loads((run / "stdout.log").read_text())
        self.assertEqual(seen["FAILOVER_SESSION_ID"], "source")
        self.assertEqual(seen["FAILOVER_CWD"], str(self.repo))
        self.assertTrue(seen["FAILOVER_TRANSCRIPT_PATH"].endswith("/source.jsonl"))

    def test_explicit_session_wins_over_shorter_newer_task(self):
        """Select exact identity even when a newer session has a matching task prefix."""
        self.hook("UserPromptSubmit", prompt="ACTUAL CONTEXT")
        self.hook("UserPromptSubmit", prompt="/failover:handoff Fix parser")
        self.hook("UserPromptSubmit", sid="other", prompt="OTHER PRIVATE CONTEXT")
        self.hook("UserPromptSubmit", sid="other", prompt="/failover:handoff Fix")
        result = self.handoff("Fix parser")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("ACTUAL CONTEXT", result.stdout)
        self.assertNotIn("OTHER PRIVATE CONTEXT", result.stdout)

    def test_unexpanded_or_invalid_identity_never_launches(self):
        """Reject placeholders and sanitization collisions before executing a command."""
        self.configure("touch agent-started")
        for sid in ("${CLAUDE_SESSION_ID}", "../source", "unknown", ""):
            with self.subTest(sid=sid):
                self.assertEqual(self.handoff(sid=sid).returncode, 64)
        self.assertFalse((self.repo / "agent-started").exists())

    def test_wrong_cwd_never_launches(self):
        """Prevent reuse of a valid ID for a different checkout."""
        self.configure("touch agent-started")
        self.hook("UserPromptSubmit", cwd=str(self.work), prompt="Task")
        self.assertEqual(self.handoff().returncode, 66)
        self.assertFalse((self.repo / "agent-started").exists())

    def test_missing_transcript_never_launches(self):
        """Stop automatic edits when the source JSONL has disappeared."""
        self.configure("touch agent-started")
        self.hook("UserPromptSubmit", prompt="Task")
        transcript = Path(self.env["CLAUDE_CONFIG_DIR"]) / "projects/fixture/source.jsonl"
        transcript.unlink()
        self.assertEqual(self.handoff().returncode, 66)
        self.assertFalse((self.repo / "agent-started").exists())

    def test_escaping_or_wrong_id_transcript_never_launches(self):
        """Reject out-of-root paths, symlink escapes and another session's filename."""
        self.configure("touch agent-started")
        outside = self.work / "source.jsonl"
        outside.write_text("{}\n")
        self.hook("UserPromptSubmit", prompt="Task", transcript_path=str(outside))
        self.assertEqual(self.handoff().returncode, 66)
        root = Path(self.env["CLAUDE_CONFIG_DIR"]) / "projects/fixture"
        (root / "escape.jsonl").symlink_to(outside)
        self.hook("UserPromptSubmit", prompt="Task", transcript_path=str(root / "escape.jsonl"))
        self.assertEqual(self.handoff().returncode, 66)
        (root / "other.jsonl").write_text("{}\n")
        self.hook("UserPromptSubmit", prompt="Task", transcript_path=str(root / "other.jsonl"))
        self.assertEqual(self.handoff().returncode, 66)
        self.assertFalse((self.repo / "agent-started").exists())

    def test_staged_new_deleted_and_reverted_paths_are_reported(self):
        """Report index changes and dirty-to-clean transitions, including unusual filenames."""
        (self.repo / "dirty.txt").write_text("initial\n")
        self.run_command(["git", "add", "dirty.txt"])
        self.run_command(["git", "commit", "-qm", "second fixture"])
        (self.repo / "dirty.txt").write_text("prior modification\n")
        weird = "new\nfile with spaces.txt"
        command = "printf changed > tracked.txt; printf new > " + shlex.quote(weird) + "; git add -- tracked.txt " + shlex.quote(weird) + "; git show HEAD:dirty.txt > dirty.txt"
        self.configure(command)
        self.hook("UserPromptSubmit", prompt="Task")
        result = self.handoff()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('- "tracked.txt"', result.stdout)
        self.assertIn('- "dirty.txt"', result.stdout)
        self.assertIn(json.dumps(weird), result.stdout)

    def test_staged_delete_is_reported(self):
        """Report a file removed from both index and working tree."""
        self.configure("git rm -q -- tracked.txt")
        self.hook("UserPromptSubmit", prompt="Task")
        result = self.handoff()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('- "tracked.txt"', result.stdout)

    def test_committed_changes_are_reported(self):
        """Report changed files even when a fallback finishes with a clean worktree."""
        self.configure("printf changed > tracked.txt; git add tracked.txt; git commit -qm changed")
        self.hook("UserPromptSubmit", prompt="Task")
        result = self.handoff()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('- "tracked.txt"', result.stdout)

    def test_symlink_snapshot_does_not_read_target(self):
        """Handle tracked links as links, including nonexistent external targets."""
        (self.repo / "link").symlink_to(self.work / "does-not-exist")
        self.configure("printf changed > tracked.txt")
        self.hook("UserPromptSubmit", prompt="Task")
        result = self.handoff()
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_snapshot_blocks_symlink_ancestor(self):
        """Prevent a replaced tracked directory from reading any outside file contents."""
        directory = self.repo / "src"
        directory.mkdir()
        (directory / "ordinary.txt").write_text("original")
        self.run_command(["git", "add", "src"])
        self.run_command(["git", "commit", "-qm", "nested fixture"])
        directory.rename(self.repo / "saved-src")
        outside = self.work / "outside"
        outside.mkdir()
        (outside / "ordinary.txt").write_text("outside private fixture")
        directory.symlink_to(outside, target_is_directory=True)
        result = self.run_command([sys.executable, str(ROOT / "scripts/git_state.py")])
        state = json.loads(result.stdout)
        self.assertEqual(state["files"]["src/ordinary.txt"]["worktree"], {"kind": "blocked-ancestor"})

    def test_automatic_missing_transcript_reports_failure(self):
        """Persist preflight failure and deliver it once without launching an agent."""
        self.configure("touch agent-started")
        self.hook("UserPromptSubmit", prompt="Task")
        # A real hook can still name a file that has been removed or not flushed.
        transcript = self.work / "claude/projects/fixture/missing/source.jsonl"
        result = self.hook("StopFailure", error="rate_limit", transcript_path=str(transcript))
        self.assertEqual(result.returncode, 0)
        events = self.work / "state/events.jsonl"
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if events.exists() and '"handoff_failed"' in events.read_text():
                break
            time.sleep(0.05)
        self.assertIn('"handoff_failed"', events.read_text())
        self.assertFalse((self.repo / "agent-started").exists())
        delivered = self.hook("UserPromptSubmit", prompt="continue")
        self.assertIn("Failover handoff failed", delivered.stdout)
        again = self.hook("UserPromptSubmit", prompt="continue")
        self.assertNotIn("Failover handoff failed", again.stdout)

    def test_invalid_hook_context_unblocks_fresh_waiter(self):
        """Finish a first StopFailure promptly even before any state directory exists."""
        self.configure("touch agent-started", wake=True, timeout=1)
        started = time.monotonic()
        result = self.hook("StopFailure", transcript_path="", error="rate_limit")
        self.assertEqual(result.returncode, 0)
        self.assertLess(time.monotonic() - started, 5)
        self.assertFalse((self.repo / "agent-started").exists())
        self.assertIn('"handoff_failed"', (self.work / "state/events.jsonl").read_text())

    def writer_command(self, wait_for_child):
        """Build a synthetic TERM-resistant child that would write after the handoff."""
        worker = self.work / "worker.py"
        worker.write_text("import signal,time,pathlib\nsignal.signal(signal.SIGTERM, signal.SIG_IGN)\npathlib.Path('worker-started').write_text('ready')\ntime.sleep(3)\npathlib.Path('late-write').write_text('unsafe')\n")
        return shlex.quote(sys.executable) + " " + shlex.quote(str(worker)) + " & " + ("wait" if wait_for_child else "sleep 0.2; exit 0")

    def test_timeout_stops_term_resistant_descendant(self):
        """Verify that no child can write after a timed-out handoff returns."""
        self.configure(self.writer_command(True), timeout=1)
        self.hook("UserPromptSubmit", prompt="Task")
        result = self.handoff()
        self.assertEqual(result.returncode, 124, result.stderr)
        self.assertTrue((self.repo / "worker-started").exists())
        time.sleep(3.2)
        self.assertFalse((self.repo / "late-write").exists())

    def test_normal_exit_cleans_background_descendant(self):
        """A successful shell exit must also stop its remaining background workers."""
        self.configure(self.writer_command(False))
        self.hook("UserPromptSubmit", prompt="Task")
        result = self.handoff()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.repo / "worker-started").exists())
        time.sleep(3.2)
        self.assertFalse((self.repo / "late-write").exists())

    def test_interrupted_handoff_cleans_descendant(self):
        """Wait for group cleanup after TERM to the public handoff entry point."""
        self.configure(self.writer_command(True))
        self.hook("UserPromptSubmit", prompt="Task")
        child = subprocess.Popen([str(ROOT / "scripts/handoff.sh"), "--session", "source"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=self.repo, env=self.env, text=True)
        child.stdin.write("Task")
        child.stdin.close()
        deadline = time.monotonic() + 5
        while not (self.repo / "worker-started").exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertTrue((self.repo / "worker-started").exists())
        child.send_signal(signal.SIGTERM)
        child.wait(timeout=10)
        child.stdout.close()
        child.stderr.close()
        self.assertEqual(child.returncode, 143)
        time.sleep(3.2)
        self.assertFalse((self.repo / "late-write").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
