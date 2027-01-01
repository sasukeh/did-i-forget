import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from did_i_forget import cli, collect, core, server  # noqa: E402

A, B = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat().replace("+00:00", "Z")


def line(kind, text, at, **kw):
    return json.dumps(dict({"type": kind, "timestamp": iso(at), "uuid": str(at), "message": {"content": text}}, **kw)) + "\n"


class Home(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.now = time.time()
        for d in (".claude", ".claude-work"):
            os.makedirs(os.path.join(self.t.name, d, "sessions"))
            os.makedirs(os.path.join(self.t.name, d, "projects", "p"))

    def session(self, sid, body, where=".claude", pid=None, **kw):
        pid = pid or os.getpid()
        with open(os.path.join(self.t.name, where, "sessions", f"{sid}.json"), "w") as f:
            json.dump(dict({"pid": pid, "sessionId": sid, "cwd": "/w/app", "status": "idle", "promptedAt": 1}, **kw), f)
        path = os.path.join(self.t.name, where, "projects", "p", sid + ".jsonl")
        with open(path, "w") as f:
            f.write(body)
        return path

    def collector(self):
        return collect.Collector(collect.find_accounts(self.t.name))

    def one(self):
        got = self.collector().snapshot()["sessions"]
        self.assertEqual(len(got), 1)
        return got[0]


class Collect(Home):
    def test_two_logins_are_two_accounts(self):
        self.session(A, line("user", "hi", self.now))
        self.session(B, line("user", "hi", self.now), ".claude-work")
        self.assertEqual(sorted((s["account"], s["sid"]) for s in self.collector().snapshot()["sessions"]), [("claude", A), ("claude-work", B)])

    def test_dead_and_unused_sessions_are_left_out(self):
        p = subprocess.Popen([sys.executable, "-c", ""])
        p.wait()
        self.session(A, line("user", "hi", self.now), pid=p.pid)
        self.session(B, "", promptedAt=None)
        s = self.collector().snapshot()
        self.assertEqual((s["sessions"], s["spare"]), ([], {"claude": 1}))

    def test_finds_the_question_and_skips_code_links_and_quotes(self):
        q = collect.question_in
        self.assertEqual(q("Done.\n\nShall I merge v1.2 now?"), "Shall I merge v1.2 now?")
        self.assertEqual(q("済んだ。#72 を閉じてええか？\n\nよろしく。"), "#72 を閉じてええか？")
        self.assertEqual(q("まだ作られていません。\n\n下書きを私が作りましょうか。作るだけで、送るのは私ではありません。"), "下書きを私が作りましょうか")
        for no in ("間に合うかを調べました。", "速いか遅いかは、まだ分かりません。", "All good.", "```\nx ? y : z\n```", "See https://a.b/c?d=1", "[map](https://a.b/?q=1) is up.", "> really?\n\nFixed."):
            self.assertEqual(q(no), "", no)
        self.assertEqual(q("Why?\n" + "\n".join(f"line {i}." for i in range(8))), "")

    def test_reads_only_what_was_appended_and_waits_for_half_a_line(self):
        path = self.session(A, line("user", "go", self.now - 60))
        c = self.collector()
        self.assertEqual(c.snapshot()["sessions"][0]["who"], "user")
        new = line("assistant", [{"type": "text", "text": "Ready. Ship it?"}], self.now)
        with open(path, "a") as f:
            f.write(new[:40])
        self.assertEqual(c.snapshot()["sessions"][0]["who"], "user")
        with open(path, "a") as f:
            f.write(new[40:])
        self.assertEqual(c.snapshot()["sessions"][0]["question"], "Ship it?")

    def test_tokens_of_one_message_are_counted_once(self):
        m = [line("assistant", "", self.now, message={"id": "m", "content": [{"type": "text", "text": "x"}], "usage": {"output_tokens": n}}) for n in (10, 50, 50)]
        self.session(A, "".join(m))
        self.assertEqual(sum(v for _, v in self.one()["minutes"]), 50 + 3)

    def test_notifications_and_tool_results_are_not_your_words(self):
        self.session(A, line("assistant", [{"type": "text", "text": "Done."}], self.now - 9)
                     + line("user", "<task-notification>x</task-notification>", self.now - 5)
                     + line("user", [{"type": "tool_result", "content": "y"}], self.now))
        self.assertEqual(self.one()["who"], "claude")

    def test_control_characters_never_reach_a_terminal(self):
        self.session(A, line("assistant", [{"type": "text", "text": "\u001b]0;evil\u0007 ok?"}], self.now), name="a\u001b[2Jb", nameSource="user")
        s = self.one()
        self.assertNotIn("\u001b", s["title"] + s["tail"] + s["question"])

    def test_runs_as_a_single_piped_file(self):
        with open(collect.__file__, "rb") as f:
            r = subprocess.run([sys.executable, "-", '{"host":"far","accounts":[{"name":"x","dir":"%s"}]}' % os.path.join(self.t.name, ".claude")], stdin=f, capture_output=True)
        self.assertEqual(json.loads(r.stdout)["host"], "far", r.stderr)


class Judge(unittest.TestCase):
    def j(self, mark=None, **kw):
        return core.judge(dict({"status": "idle", "who": "claude", "at": 1000, "question": ""}, **kw), mark, kw.pop("now", 1100))[0]

    def test_whose_turn(self):
        self.assertEqual(self.j(), "done")
        self.assertEqual(self.j(question="ok?"), "question")
        self.assertEqual(self.j(status="busy", question="ok?"), "running")
        self.assertEqual(self.j(status="waiting"), "blocked")
        self.assertEqual(self.j(error=True), "error")
        self.assertEqual(self.j(interrupted=True), "stopped")
        self.assertEqual(self.j(status="shell"), "background")
        self.assertEqual(self.j(status="shell", question="ok?"), "question")
        self.assertEqual(self.j(who="user"), "running")
        self.assertEqual(core.judge({"status": "idle", "who": "user", "at": 0.1}, None, 5000)[0], "stopped")

    def test_a_mark_ends_when_time_is_up_or_something_new_is_said(self):
        self.assertEqual(self.j({"at": 1000, "until": None}, question="ok?"), "quiet")
        self.assertEqual(self.j({"at": 1000, "until": 1050}, question="ok?"), "question")
        self.assertEqual(self.j({"at": 900, "until": None}, question="ok?"), "question")

    def test_attach_goes_to_the_pane_and_quotes_names(self):
        import shlex
        s = {"tmux": "my work; rm -rf x:@12.%34"}
        want = ["tmux", "select-window", "-t", "@12", ";", "select-pane", "-t", "%34", ";", "attach", "-t", "=my work; rm -rf x"]
        self.assertEqual(shlex.split(core.attach_command(s)), want)
        far = shlex.split(core.attach_command(s, "me@box"))
        self.assertEqual((far[:3], shlex.split(far[3])), (["ssh", "-t", "me@box"], want))
        self.assertIn("attach -t '=plain'", core.attach_command({"tmux": "plain:@1.%2"}))
        for bad in ("", "x", "x:@1", "x:@1.%2;ls", "a\nb:@1.%2"):
            self.assertEqual(core.attach_command({"tmux": bad}), "", bad)

    def test_jump_says_why_it_cannot(self):
        b = core.Board(marks=core.Marks(tempfile.mkdtemp()))
        b.parts[""] = {"sessions": [{"host": "", "account": "a", "sid": A, "tmux": ""}]}
        self.assertEqual(b.jump("|a|" + A), "not in tmux")
        self.assertEqual(b.jump("nope"), "not in tmux")

    def test_tail_starts_at_a_line_and_has_no_marks(self):
        t = collect.tail_of("x" * 50 + "\n" + "**Bold** and `code`\n" * 100)
        self.assertTrue(t.startswith("…\nBold and code"), t[:40])

    def test_a_broken_host_is_shown_not_hidden(self):
        b = core.Board({"meters": []}, marks=core.Marks(tempfile.mkdtemp()))
        b.guard("far", lambda: 1 / 0, b.parts, "far")
        self.assertIn("ZeroDivisionError", b.state()["errors"]["far"])


class Web(unittest.TestCase):
    def setUp(self):
        self.board = core.Board(marks=core.Marks(tempfile.mkdtemp()), demo=True)
        self.s = server.make_server(self.board, 0)
        threading.Thread(target=self.s.serve_forever, daemon=True).start()
        self.addCleanup(self.s.server_close)
        self.addCleanup(self.s.shutdown)

    def ask(self, path, data=None, **h):
        r = urllib.request.Request(f"http://127.0.0.1:{self.s.server_port}{path}", data=data, headers=h)
        try:
            with urllib.request.urlopen(r) as f:
                return f.status, f.read()
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.read()

    def test_serves_only_its_own_page_to_its_own_page(self):
        for p in ("/", "/app.js", "/dial.js", "/style.css", "/api/state"):
            self.assertEqual(self.ask(p)[0], 200, p)
        for p in ("/../core.py", "/server.py", "/static/app.js", "/%2e%2e/core.py"):
            self.assertEqual(self.ask(p)[0], 404, p)
        self.assertEqual(self.ask("/api/state", Host="evil.example")[0], 403)

    def test_marks_need_the_header_and_then_work(self):
        st = json.loads(self.ask("/api/state")[1])
        s = next(x for x in st["sessions"] if x["state"] == "question")
        body = json.dumps({"key": s["key"], "at": s["at"], "until": None}).encode()
        self.assertEqual(self.ask("/api/mark", body)[0], 403)
        self.assertEqual(self.ask("/api/mark", b"[]", **{"X-Did-I-Forget": "1"})[0], 400)
        self.assertEqual(self.ask("/api/mark", body, **{"X-Did-I-Forget": "1"})[0], 200)
        self.assertIsNotNone(self.board.marks.get(s["key"]))

    def test_terminal_view_fits(self):
        for cols in (60, 100, 200):
            for ln in cli.screen(self.board.state(), cols, 99, color=False):
                self.assertLessEqual(cli.width(ln), cols, ln)


if __name__ == "__main__":
    unittest.main()
