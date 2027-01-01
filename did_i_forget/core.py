"""Decides whose turn it is, and remembers what you have already dealt with."""
import json
import os
import random
import re
import shlex
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from . import collect

HOME = os.path.expanduser("~")
CONFIG = os.environ.get("DID_I_FORGET_CONFIG") or os.path.join(
    os.environ.get("XDG_CONFIG_HOME") or os.path.join(HOME, ".config"), "did-i-forget", "config.json")
STATE = os.environ.get("DID_I_FORGET_STATE") or os.path.join(
    os.environ.get("XDG_STATE_HOME") or os.path.join(HOME, ".local", "state"), "did-i-forget")

# What each state means. The first four are your turn, most urgent first.
#   blocked   Claude Code itself says it is waiting for you (a permission prompt, a dialog)
#   error     the last thing in the session is an API error or a usage limit
#   question  the last reply ends with a question
#   stopped   you interrupted it, or it never answered
#   done      it finished and you have not cleared it yet
#   running   it is working
#   background  the reply is finished, but a command it started is still going
#   quiet     finished, and you cleared or snoozed it
YOURS = ("blocked", "error", "question", "stopped")
ORDER = YOURS + ("running", "background", "done", "quiet")
STUCK = 600     # seconds without an answer before an idle session counts as stopped


def load_config(path=None):
    try:
        with open(path or CONFIG, encoding="utf-8") as f:
            c = json.load(f)
    except FileNotFoundError:
        c = {}
    if not isinstance(c, dict):
        raise SystemExit(f"{path or CONFIG}: expected a JSON object")
    return c


def judge(s, mark, now):
    """(state, since) for one session. mark is what you did with it: {"at": …, "until": …} or None."""
    at = s.get("at") or now
    status = s.get("status")
    if status == "busy":
        return "running", at
    if status not in ("idle", "shell", "", None):
        kind = "blocked"
    elif s.get("error"):
        kind = "error"
    elif s.get("interrupted"):
        kind = "stopped"
    elif s.get("who") == "user":
        kind = "stopped" if now - at > STUCK else "running"
    elif s.get("question"):
        kind = "question"
    else:
        kind = "done"
    if kind != "running" and mark and mark.get("at") == s.get("at") and now < (mark.get("until") or float("inf")):
        return "quiet", at
    if kind == "done" and status == "shell":
        return "background", at
    return kind, at


class Marks:
    """Cleared and snoozed sessions. A mark dies as soon as the session says something new."""

    def __init__(self, folder=None):
        self.path, self.lock = os.path.join(folder or STATE, "marks.json"), threading.Lock()
        try:
            with open(self.path, encoding="utf-8") as f:
                self.data = json.load(f)
        except (OSError, ValueError):
            self.data = {}

    def get(self, key):
        return self.data.get(key)

    def put(self, key, at, until=None):
        with self.lock:
            if at is None:
                self.data.pop(key, None)
            else:
                self.data[key] = {"at": at, "until": until, "set": time.time()}
            old = time.time() - 30 * 86400
            self.data = {k: v for k, v in self.data.items() if v.get("set", 0) > old}
            os.makedirs(os.path.dirname(self.path), mode=0o700, exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f)
            os.replace(tmp, self.path)


def key_of(s):
    return "|".join((s.get("host") or "", s["account"], s["sid"]))


def place(s):
    """(tmux session, window id, pane id) of a session that runs in tmux, or None."""
    m = re.match(r"^([^\x00-\x1f]{1,120}):(@\d+)\.(%\d+)$", s.get("tmux") or "")
    return m.groups() if m else None


def attach_command(s, reach=None):
    """Go to the terminal the session is already in. Never `claude --resume`: that would start a second copy of it."""
    at = place(s)
    if not at:
        return ""
    name = "'=" + at[0].replace("'", "'\"'\"'") + "'"      # always quoted: zsh reads a bare =word as a command
    cmd = f"tmux select-window -t {at[1]} \\; select-pane -t {at[2]} \\; attach -t {name}"
    return f"ssh -t {shlex.quote(reach)} {shlex.quote(cmd)}" if reach else cmd


class Board:
    """Polls every machine in the background and serves one merged picture."""

    def __init__(self, config=None, marks=None, demo=False):
        self.config, self.marks, self.demo = config or {}, marks or Marks(), demo
        self.accounts = self.config.get("accounts") or None
        self.local = collect.Collector(self.accounts)
        self.parts, self.errors, self.extra, self.stop = {}, {}, {}, threading.Event()

    # ---- reading

    def read_host(self, h):
        opts = json.dumps({"host": h["name"], "accounts": h.get("accounts")})
        with open(collect.__file__, "rb") as f:
            r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "--", h["ssh"],
                                "python3 - " + shlex.quote(opts)], stdin=f, capture_output=True, timeout=45)
        if r.returncode:
            raise RuntimeError((r.stderr.decode("utf-8", "replace").strip().splitlines() or ["ssh failed"])[-1][:200])
        return json.loads(r.stdout)

    def run_json(self, command):
        r = subprocess.run(command, shell=isinstance(command, str), capture_output=True, timeout=60)
        if r.returncode:
            raise RuntimeError((r.stderr.decode("utf-8", "replace").strip().splitlines() or ["command failed"])[-1][:200])
        d = json.loads(r.stdout)
        if not isinstance(d, list):
            raise RuntimeError("expected a JSON list")
        return [x for x in d if isinstance(x, dict)]

    def guard(self, name, fn, store, key):
        try:
            store[key] = fn()
            self.errors.pop(name, None)
        except Exception as e:                      # shown on the board: silence would look like "nothing to do"
            self.errors[name] = f"{type(e).__name__}: {e}"[:240]

    def start(self):
        if self.demo:
            return self
        self.guard("this machine", self.local.snapshot, self.parts, "")
        jobs = [(lambda: self.guard("this machine", self.local.snapshot, self.parts, ""), 3)]
        for h in self.config.get("hosts") or []:
            jobs.append((lambda h=h: self.guard(h["name"], lambda: self.read_host(h), self.parts, h["name"]), 20))
        for kind in ("meters", "sources"):
            for s in self.config.get(kind) or []:
                k = (kind, s["name"])
                jobs.append((lambda s=s, k=k: self.guard(s["name"], lambda: self.run_json(s["command"]), self.extra, k), s.get("every", 300)))
        for fn, every in jobs:
            threading.Thread(target=self.loop, args=(fn, every), daemon=True).start()
        return self

    def loop(self, fn, every):
        while not self.stop.is_set():
            fn()
            self.stop.wait(every)

    def jump(self, key):
        """Show a session in the tmux client you used last. Returns "" or why it could not."""
        s = next((x for p in self.parts.values() for x in p["sessions"] if key_of(x) == key), None)
        at = place(s) if s else None
        if not at:
            return "not in tmux"
        host = next((h for h in self.config.get("hosts") or [] if h["name"] == s["host"]), None)
        if s["host"] and not host:
            return "unknown host"

        def tmux(*a):
            cmd = ["tmux", *a]
            if host:
                cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "--", host["ssh"], shlex.join(cmd)]
            return subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20)
        seen = [ln.split(" ", 1) for ln in tmux("list-clients", "-F", "#{client_activity} #{client_tty}").stdout.splitlines()]
        seen = [(int(t), tty) for t, tty in seen if t.isdigit() and tty.startswith("/dev/")]
        if not seen:
            return "no terminal is attached to tmux"
        r = tmux("switch-client", "-c", max(seen)[1], "-t", at[2])
        return r.stderr.strip()[:200] if r.returncode else ""

    # ---- the picture

    def state(self):
        now = time.time()
        parts = demo_parts(now) if self.demo else dict(self.parts)
        names = {a["name"]: a for a in self.accounts or []}
        reach = {h["name"]: h.get("reach") or h["ssh"] for h in self.config.get("hosts") or []}
        reach[""] = self.config.get("reach")      # how other machines reach this one, for pages opened elsewhere
        out, accounts, spare = [], [], 0
        for part in parts.values():
            accounts += [a for a in part["accounts"] if a not in accounts]
            spare += sum(part["spare"].values())
            for s in part["sessions"]:
                state, since = judge(s, self.marks.get(key_of(s)), now)
                out.append(dict(s, key=key_of(s), state=state, since=since, attach=attach_command(s, reach.get(s["host"])), attach_here="" if s["host"] else attach_command(s)))
        out.sort(key=lambda s: (ORDER.index(s["state"]), s["since"] if s["state"] in YOURS else -s["since"]))
        return {
            "now": now, "sessions": out, "spare": spare, "errors": dict(self.errors),
            "accounts": [{"name": a, "color": names.get(a, {}).get("color", "")} for a in accounts],
            "hosts": [p["host"] for p in parts.values() if p["host"]],
            "meters": [m for (k, _), v in list(self.extra.items()) if k == "meters" for m in v],
            "items": [dict(i, source=n) for (k, n), v in list(self.extra.items()) if k == "sources" for i in v],
        }


def demo_parts(now):
    """Invented sessions, for screenshots and for trying the board without Claude Code."""
    rng, minute = random.Random(7), int(now // 60)
    rows = [  # account, title, project, status, minutes since the last word, question, how busy, host
        ("work", "Move billing to the new queue", "billing", "idle", 96, "Can I drop the old table once the backfill is done?", .8, ""),
        ("home", "Weekly meal plan", "kitchen", "idle", 31, "Soup or curry on Thursday?", .35, ""),
        ("work", "Flaky login test", "webapp", "waiting", 4, "", .7, ""),
        ("work", "Rewrite the importer", "importer", "busy", 0, "", 1, ""),
        ("home", "Photo library clean-up", "photos", "busy", 0, "", .6, "attic-server"),
        ("work", "Upgrade to Postgres 18", "infra", "busy", 0, "", .9, "attic-server"),
        ("home", "Garden watering script", "garden", "idle", 52, "", .4, ""),
        ("work", "Release notes for 4.2", "webapp", "idle", 140, "", .5, ""),
    ]
    sessions = []
    for i, (acc, title, proj, status, ago, q, heat, host) in enumerate(rows):
        m, on = [], True
        for k in range(720, int(ago), -1):
            if rng.random() < .03:
                on = not on
            if on and rng.random() < heat:
                m.append([minute - k, int(rng.lognormvariate(5.6, 1.0) * heat)])
        if status == "busy":
            r2 = random.Random(minute * 31 + i)
            m += [[minute - k, int(r2.lognormvariate(5.9, .8) * heat)] for k in range(6)]
        sid = "%08x-0000-4000-8000-%012x" % (i + 1, i + 1)
        sessions.append({
            "host": host, "account": acc, "sid": sid, "pid": 1, "title": title, "cwd": "/home/you/" + proj, "project": proj,
            "status": status, "who": "claude", "at": now - ago * 60, "question": q,
            "tail": q or ("May I run the migration against the test database?" if status == "waiting" else "Finished. All tests pass."), "error": False, "interrupted": False, "model": "claude",
            "tool": ["Bash", "Edit", "Read", "Grep"][int(now / 7 + i) % 4] if status == "busy" else "",
            "tmux": "main:@%d.%%%d" % (i, i), "config_dir": "", "headless": False, "remote": "", "minutes": m})
    return {"": {"host": "", "at": now, "accounts": ["work", "home"], "sessions": sessions, "spare": {"work": 3}}}
