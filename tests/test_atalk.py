import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parent.parent / "tools" / "atalk.py"
A = "coder_experiment-implementation_steady_hopper"
B = "researcher_experiment-design_quiet_noether"
C = "researcher_literature-review_brisk_curie"


ENV = {k: v for k, v in os.environ.items() if k not in ("PYTHONUTF8", "PYTHONIOENCODING")}


def run(*args):
    p = subprocess.run([sys.executable, str(TOOL), *args], capture_output=True, encoding="utf-8", env=ENV)
    return p.returncode, p.stdout + p.stderr


class AtalkTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name) / "scratch" / "agent_correspondence"
        run("setup", "--root", self.tmp.name)
        (self.d / "PROJECT_POLICY.md").write_text("# a-talk project policy | test\n", encoding="utf-8")
        for pid, session in ((A, "s1"), (B, "s2")):
            self.assertEqual(run("register", "--dir", str(self.d), "--id", pid, "--harness", "test",
                                 "--session", session)[0], 0)
        self.request = self.post(A, "REQUEST run smoke test", "Run tests/test_smoke.py at commit abc1234; return exit code.",
                                 "--new", "--summary", "Smoke test of commit abc1234.", "--reason", "Opener.")

    def tearDown(self):
        self.tmp.cleanup()

    def post(self, pid, title, body, *extra, topic="smoke-test", expect=0):
        code, out = run("post", "--dir", str(self.d), "--id", pid, "--topic", topic, "--title", title,
                        "--body", body, *extra)
        self.assertEqual(code, expect, out)
        return out.split("posted ")[-1].strip()

    def poll(self, pid):
        return run("poll", "--dir", str(self.d), "--id", pid)[1]

    def test_request_accept_flow_passes_check(self):
        run("listen", "--dir", str(self.d), "--id", B, "--other", A)
        self.assertIn("MSG [[" + A + "__smoke-test#REQUEST run smoke test", self.poll(B))
        self.assertNotIn("MSG", self.poll(B))
        self.post(B, "ACCEPT run smoke test", f"{self.request} Will run tests/test_smoke.py at abc1234.",
                  "--summary", "Smoke test of commit abc1234.", "--reason", "Asked to run it.")
        self.post(A, "CLOSE smoke test done", "Exit code 0 received.")
        self.assertEqual(run("check", "--dir", str(self.d)), (0, "OK\n"))

    def test_rejects_long_body_and_untagged_accept(self):
        self.post(A, "INFO long", " ".join(["word"] * 31), expect=1)
        self.post(B, "ACCEPT smoke test", "Will run it.", "--summary", "s.", "--reason", "r.", expect=1)
        self.post(B, "ACCEPT smoke test", "[[" + A + "__smoke-test#REQUEST missing 20000101T000000Z]] ok",
                  "--summary", "s.", "--reason", "r.", expect=1)

    def test_viewer_folder_ignored_but_stray_file_flagged(self):
        (self.d / ".obsidian").mkdir()
        (self.d / ".obsidian" / "app.json").write_text("{}", encoding="utf-8")
        self.assertEqual(run("check", "--dir", str(self.d)), (0, "OK\n"))
        self.assertNotIn("VIOLATION", self.poll(B))
        (self.d / ".notes.md").write_text("x", encoding="utf-8")
        self.assertIn("unexpected entry .notes.md", run("check", "--dir", str(self.d))[1])

    def test_non_ascii_output_is_utf8(self):
        run("listen", "--dir", str(self.d), "--id", B, "--other", A)
        self.post(A, "INFO arrow", "Stage A \u2192 B, 1\u20132 GiB.")
        out = self.poll(B)
        self.assertIn("Stage A \u2192 B, 1\u20132 GiB.", out)
        self.assertIn("POLL_DONE", out)

    def test_unapproved_participant_is_gated(self):
        out = self.poll(B)
        self.assertIn(f"NEW_PARTICIPANT {A}", out)
        self.assertNotIn("MSG", out)

    def test_detects_edit_and_unregistered_writer(self):
        run("listen", "--dir", str(self.d), "--id", B, "--other", A)
        self.poll(B)
        f = self.d / f"{A}__smoke-test.md"
        f.write_text(f.read_text(encoding="utf-8").replace("abc1234;", "def5678;"), encoding="utf-8")
        self.assertIn("was edited", self.poll(B))
        (self.d / f"{C}__smoke-test.md").write_text("# x\n", encoding="utf-8")
        self.assertIn(f"writer {C} is not registered", run("check", "--dir", str(self.d))[1])

    def test_only_opener_closes_and_closed_topic_is_final(self):
        self.post(B, "CLOSE smoke test", "Done.", "--summary", "s.", "--reason", "r.", expect=1)
        self.post(A, "CLOSE smoke test", "Cancelled.")
        self.post(A, "INFO late", "After close.", expect=1)

    def test_one_identity_per_session_and_terms_change(self):
        self.assertNotEqual(run("register", "--dir", str(self.d), "--id", C, "--harness", "test", "--session", "s1")[0], 0)
        terms = self.d / "TERMS_OF_USAGE.md"
        terms.write_text(terms.read_text(encoding="utf-8") + "\nchange\n", encoding="utf-8")
        self.post(A, "INFO blocked", "Terms changed.", expect=1)
        self.assertIn("TERMS_CHANGED", self.poll(A))
        run("reconfirm", "--dir", str(self.d), "--id", A)
        self.post(A, "INFO resumed", "Terms reconfirmed.")
        self.assertEqual(json.loads((self.d / "participant_registry.json").read_text())["participants"][0]["status"],
                         "active")


class PublicRepoTest(unittest.TestCase):
    PRIVATE = re.compile(r"[A-Za-z]:[/\\]Users[/\\]|/(?:home|Users)/[a-z]|[\w.+-]+@[\w-]+\.[a-z]{2,}"
                         r"|gh[p]_|github_pa[t]_|sk-[A-Za-z0-9]{20}|AKI[A][0-9A-Z]{16}|PRIVATE[ ]KEY")

    def test_tracked_files_hold_no_private_data(self):
        root = TOOL.parent.parent
        files = subprocess.run(["git", "ls-files"], cwd=root, capture_output=True, text=True, check=True).stdout.split()
        hits = [f"{f}:{n}" for f in files
                for n, line in enumerate((root / f).read_text(encoding="utf-8").splitlines(), 1)
                if self.PRIVATE.search(line)]
        self.assertEqual(hits, [])


if __name__ == "__main__":
    unittest.main()
