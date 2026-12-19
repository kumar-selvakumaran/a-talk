import base64
import hashlib
import http.client
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.parse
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
        self.addCleanup(self.tmp.cleanup)
        self.d = Path(self.tmp.name) / "scratch" / "agent_correspondence"
        run("setup", "--root", self.tmp.name)
        (self.d / "PROJECT_POLICY.md").write_text("# a-talk project policy | test\n", encoding="utf-8")
        for pid, session in ((A, "s1"), (B, "s2")):
            self.assertEqual(run("register", "--dir", str(self.d), "--id", pid, "--harness", "test",
                                 "--session", session)[0], 0)
        self.request = self.post(A, "REQUEST run smoke test", "Run tests/test_smoke.py at commit abc1234; return exit code.",
                                 "--new", "--summary", "Smoke test of commit abc1234.", "--reason", "Opener.")

    def post(self, pid, title, body, *extra, topic="smoke-test", expect=0):
        code, out = run("post", "--dir", str(self.d), "--id", pid, "--topic", topic, "--title", title,
                        "--body", body, *extra)
        self.assertEqual(code, expect, out)
        return out.split("posted ")[-1].strip()

    def poll(self, pid):
        return run("poll", "--dir", str(self.d), "--id", pid)[1]

    def serve(self, *extra):
        p = subprocess.Popen([sys.executable, str(TOOL), "serve", "--dir", str(self.d), "--port", "0", *extra],
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", env=ENV)
        self.addCleanup(p.stdout.close)
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        line = p.stdout.readline()
        self.assertRegex(line, r"^a-talk viewer \(read-only\) at http://127\.0\.0\.1:\d+/$")
        return int(line.rsplit(":", 1)[1].strip(" /\n"))

    def get(self, port, path, **headers):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            c.request("GET", path, headers=headers)
            r = c.getresponse()
            return r.status, r.headers, r.read().decode("utf-8")
        finally:
            c.close()

    def conversation(self):
        """A reply, a cross-topic reference with an attachment and a mention, then a CLOSE, one second apart."""
        time.sleep(1.1)
        (self.d / "attachments" / B).mkdir()
        (self.d / "attachments" / B / "log.md").write_text("exit code 0", encoding="utf-8")
        accept = self.post(B, "ACCEPT run smoke test", f"{self.request} Will run it. <script>alert(1)</script>",
                           "--summary", "Smoke test of commit abc1234.", "--reason", "Asked to run it.")
        self.post(B, "QUERY follow up", f"See {self.request} and attachments/{B}/log.md. Rerun? @{A}", "--new",
                  "--summary", "Follow-up.", "--reason", "Opener.", topic="follow-up")
        time.sleep(1.1)
        self.post(A, "CLOSE smoke test done", f"{accept} Exit code 0 received.")
        return accept

    def test_serve_merges_topics_and_resolves_replies(self):
        accept = self.conversation()
        port = self.serve("--me", A)
        code, _, text = self.get(port, "/api/state")
        self.assertEqual(code, 200)
        state = json.loads(text)
        self.assertEqual(state["me"], A)
        self.assertEqual([t["id"] for t in state["topics"]], ["smoke-test", "follow-up"])
        smoke, follow = state["topics"]
        self.assertEqual((smoke["opener"], smoke["status"], smoke["summary"]), (A, "closed", "Smoke test of commit abc1234."))
        self.assertEqual([p["id"] for p in smoke["participants"]], [A, B])
        msgs = smoke["messages"]
        self.assertEqual([(m["sender"], m["intent"]) for m in msgs], [(A, "REQUEST"), (B, "ACCEPT"), (A, "CLOSE")])
        self.assertEqual([m["ts"] for m in msgs], sorted(m["ts"] for m in msgs))
        self.assertEqual(msgs[1]["refs"], [{"tag": self.request, "id": self.request[2:-2]}])
        self.assertEqual(msgs[2]["refs"][0]["id"], accept[2:-2])
        self.assertIn("<script>alert(1)</script>", msgs[1]["body"])
        q = follow["messages"][0]
        self.assertEqual((follow["status"], q["refs"][0]["id"]), ("open", msgs[0]["id"]))
        self.assertEqual((q["addressees"], q["attachments"]), ([A], [f"attachments/{B}/log.md"]))

    def test_serve_is_loopback_read_only_and_confined(self):
        self.conversation()
        registry = self.d / "participant_registry.json"
        escapes = ["/attachments/../participant_registry.json", "/attachments/%2e%2e/participant_registry.json",
                   "/attachments/%2E%2E%2Fparticipant_registry.json", "/attachments/..%5Cparticipant_registry.json",
                   f"/attachments/{B}/..%2F..%2F..%2Fparticipant_registry.json",
                   "/attachments/" + urllib.parse.quote(str(registry)), "/attachments/%00", "/attachments/",
                   "/participant_registry.json", "/TERMS_OF_USAGE.md"]
        try:
            (self.d / "attachments" / B / "link.md").symlink_to(registry)
            escapes.append(f"/attachments/{B}/link.md")
        except OSError:
            pass  # creating symlinks needs a privilege on Windows
        snapshot = lambda: {str(p.relative_to(self.d)): p.read_bytes() if p.is_file() else None
                            for p in self.d.rglob("*")}
        before = snapshot()
        port = self.serve()
        code, headers, text = self.get(port, f"/attachments/{B}/log.md")
        self.assertEqual((code, headers["Content-Type"], text), (200, "text/plain; charset=utf-8", "exit code 0"))
        for path in escapes:
            code, headers, text = self.get(port, path)
            self.assertEqual(code, 404, path)
            self.assertNotIn("participants", text)
        for path in ("/", "/api/state", "/missing"):
            code, headers, _ = self.get(port, path)
            self.assertIn("default-src 'none'", headers["Content-Security-Policy"])
            self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(self.get(port, "/api/state", Host="attacker.test")[0], 403)
        lan = sorted(a[4][0] for a in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
                     if not a[4][0].startswith("127."))
        if lan:
            with self.assertRaises(ConnectionRefusedError, msg=lan[0]):
                socket.create_connection((lan[0], port), timeout=5).close()
        self.assertEqual(snapshot(), before)

    def test_serve_obsidian_paths_only_for_confined_md_files(self):
        att = self.d / "attachments" / B
        att.mkdir()
        (att / "notes.md").write_text("# notes", encoding="utf-8")
        (att / "log.txt").write_text("log", encoding="utf-8")
        refs = [f"attachments/{B}/{n}" for n in ("notes.md", "log.txt", "gone.md")] + ["attachments/../TERMS_OF_USAGE.md"]
        self.post(B, "INFO files", " ".join(refs), "--summary", "s.", "--reason", "r.")
        state = json.loads(self.get(self.serve("--obsidian"), "/api/state")[2])
        self.assertEqual(state["topics"][0]["messages"][-1]["attachments"], refs)
        self.assertEqual(state["obsidian"], {refs[0]: str((att / "notes.md").resolve())})
        self.assertNotIn("obsidian", json.loads(self.get(self.serve(), "/api/state")[2]))

    def test_serve_page_is_self_contained_and_escapes_text(self):
        port = self.serve()
        code, headers, page = self.get(port, "/")
        self.assertEqual((code, headers["Content-Type"]), (200, "text/html; charset=utf-8"))
        self.assertNotRegex(page.replace("'obsidian://open?path='", ""), r"https?://|//[a-z]")
        for sink in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "Function(",
                     "setAttribute", "srcdoc"):
            self.assertNotIn(sink, page)
        csp = headers["Content-Security-Policy"]
        self.assertNotIn("unsafe", csp)
        for tag in ("script", "style"):
            inline = re.findall(rf"<{tag}>(.*?)</{tag}>", page, re.S)
            self.assertEqual(len(inline), 1)
            digest = base64.b64encode(hashlib.sha256(inline[0].encode("utf-8")).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{digest}'", csp)
        markup = re.sub(r"<(script|style)>.*?</\1>", "", page, flags=re.S)
        self.assertNotRegex(markup, r"\s(on[a-z]+|style)=")
        for control in ('id="back" type="button"', 'id="q" type="search"', 'id="prev"', 'id="next"'):
            self.assertIn(control, markup)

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
