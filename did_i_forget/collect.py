#!/usr/bin/env python3
"""Read Claude Code's own files and describe every live session. Read-only, standard library only.

This file has no imports from the package on purpose: for other machines it is piped over ssh
(`ssh host python3 - '<json options>' < collect.py`), so nothing has to be installed there.

Sources:
  <config dir>/sessions/<pid>.json         written by Claude Code while a session is alive
  <config dir>/projects/*/<session>.jsonl  the transcript
"""
import glob
import json
import os
import re
import sys
import time
import unicodedata
from datetime import datetime

UUID = re.compile(r"^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$")
FIRST_READ = 6_000_000      # bytes read from the end of a transcript the first time we see it
DAY = 86400
BUCKET = 60                 # seconds
TAGS = re.compile(r"(?s)<(system-reminder|task-notification|command-[a-z]+|local-command-[a-z]+|bash-[a-z]+)\b.*?</\1>")


def find_accounts(home=None):
    """Every ~/.claude* directory that has a session registry. Two logins = two directories."""
    home = home or os.path.expanduser("~")
    dirs = [d for d in sorted(glob.glob(os.path.join(home, ".claude*"))) if os.path.isdir(os.path.join(d, "sessions"))]
    extra = os.environ.get("CLAUDE_CONFIG_DIR")
    if extra and os.path.isdir(os.path.join(extra, "sessions")) and os.path.realpath(extra) not in map(os.path.realpath, dirs):
        dirs.append(extra)
    return [{"name": os.path.basename(d).lstrip(".") or d, "dir": d} for d in dirs]


def clean(s, limit=None):
    """Drop control characters, so a transcript can never drive a terminal or hide text."""
    s = "".join(c for c in s if c in "\n\t" or unicodedata.category(c)[0] != "C")
    return s if limit is None or len(s) <= limit else s[: limit - 1].rstrip() + "…"


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except (OSError, OverflowError):
        return False


def stamp(o):
    try:
        return datetime.fromisoformat(str(o.get("timestamp")).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def blocks(o):
    c = (o.get("message") or {}).get("content")
    if isinstance(c, str):
        return [{"type": "text", "text": c}]
    return [b for b in c if isinstance(b, dict)] if isinstance(c, list) else []


# Japanese often asks without a question mark: 「作りましょうか。」
ASKS_JA = re.compile(r"(?:[^。．.!！]|\.(?=\S))*(?:です|ます|ません|でしょう|ましょう|よろしい|よい|いい|ええ)か(?=。|$)")


def question_in(text):
    """The last question near the end of a reply, or "". Code, quotes and tables do not count."""
    text = re.sub(r"(?s)```.*?(```|$)", "", text)
    text = re.sub(r"\]\([^)]*\)", "]", text)              # link targets
    text = re.sub(r"https?://\S+", "", text)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith((">", "|"))]
    for ln in reversed(lines[-5:]):
        found = re.findall(r"(?:[^。．.!！?？]|\.(?=\S))*[?？]", ln) or ASKS_JA.findall(ln)
        if found:
            q = re.sub(r"[*_`]|^\s*(#+|-|\d+[.)])\s+", "", found[-1]).strip()
            if len(q) > 2:
                return clean(q, 180)
    return ""


def tail_of(text, limit=1600):
    """The end of a reply, starting at the beginning of a line, without the Markdown marks."""
    text = text.strip()
    if len(text) > limit:
        cut = text.find("\n", len(text) - limit)
        text = "…\n" + text[cut + 1 if cut >= 0 else -limit:].lstrip()
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    return clean(re.sub(r"(?m)^#+ |`", "", text))


class Transcript:
    """Follows one .jsonl file. Each update() reads only what was appended."""

    def __init__(self, path):
        self.path, self.offset, self.started = path, 0, False
        self.minutes = {}           # minute -> output tokens
        self.seen = {}              # message id -> tokens already counted
        self.who = self.text = self.tool = self.model = self.title = self.first = ""
        self.at = self.user_at = None
        self.error = self.interrupted = False

    def update(self):
        try:
            size = os.path.getsize(self.path)
        except OSError:
            return
        if size < self.offset:      # rewritten
            self.__init__(self.path)
        if size == self.offset:
            return
        with open(self.path, "rb") as f:
            if not self.started and size > FIRST_READ:
                f.seek(size - FIRST_READ)
                f.readline()
            else:
                f.seek(self.offset)
            self.started = True
            data = f.read(size - f.tell())
        end = data.rfind(b"\n") + 1     # a half-written last line waits for the next update
        self.offset = size - (len(data) - end)
        for line in data[:end].splitlines():
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if isinstance(o, dict):
                self.take(o)
        old = int(time.time() // BUCKET) - DAY // BUCKET
        self.minutes = {m: v for m, v in self.minutes.items() if m >= old}
        if len(self.seen) > 4000:
            self.seen = dict(list(self.seen.items())[-1000:])

    def take(self, o):
        self.title = clean(str(o.get("customTitle") or o.get("aiTitle") or self.title), 80)
        kind, at = o.get("type"), stamp(o)
        if kind not in ("user", "assistant") or at is None or o.get("isMeta") or o.get("isCompactSummary"):
            return
        if kind == "assistant":
            m = o.get("message") or {}
            n = int((m.get("usage") or {}).get("output_tokens") or 0)
            key = m.get("id") or o.get("uuid")
            add = max(0, n - self.seen.get(key, 0))
            self.seen[key] = max(n, self.seen.get(key, 0))
            b = int(at // BUCKET)
            self.minutes[b] = self.minutes.get(b, 0) + add + 1
        if o.get("isSidechain"):
            return
        text = "\n".join(str(b.get("text", "")) for b in blocks(o) if b.get("type") == "text")
        if kind == "assistant":
            for b in blocks(o):
                if b.get("type") == "tool_use":
                    self.tool = clean(str(b.get("name", "")), 40)
            self.model = str((o.get("message") or {}).get("model") or self.model)
            if text.strip():
                self.who, self.text, self.at, self.tool = "claude", text, at, ""
                self.error, self.interrupted = bool(o.get("isApiErrorMessage")), False
        else:
            if "[Request interrupted" in text:
                self.interrupted, self.at = True, at
                return
            text = TAGS.sub("", text).strip()
            if text:
                self.who, self.at, self.user_at = "user", at, at
                self.error = self.interrupted = False
                self.first = self.first or clean(" ".join(text.split()), 80)


class Collector:
    def __init__(self, accounts=None, host="", now=time.time):
        self.accounts, self.host, self.now, self.files = accounts, host, now, {}

    def transcript(self, root, sid):
        hit = self.files.get(sid)
        if not hit:
            paths = glob.glob(os.path.join(glob.escape(root), "projects", "*", sid + ".jsonl"))
            if not paths:
                return None
            hit = self.files[sid] = Transcript(max(paths, key=os.path.getmtime))
        hit.update()
        return hit

    def snapshot(self):
        out, spare, seen = [], {}, set()
        home = os.path.realpath(os.path.expanduser("~/.claude"))
        accounts = self.accounts or find_accounts()
        for a in accounts:
            root = os.path.expanduser(a["dir"])
            for f in glob.glob(os.path.join(glob.escape(root), "sessions", "*.json")):
                try:
                    with open(f, encoding="utf-8") as fh:
                        d = json.load(fh)
                    pid, sid = int(d["pid"]), str(d["sessionId"])
                except (OSError, ValueError, KeyError, TypeError):
                    continue
                if not UUID.match(sid) or not alive(pid) or (a["name"], sid) in seen:
                    continue
                seen.add((a["name"], sid))
                t = self.transcript(root, sid)
                busy = d.get("status") == "busy"
                if not t or not (d.get("promptedAt") or busy or t.user_at and self.now() - t.user_at < DAY):
                    spare[a["name"]] = spare.get(a["name"], 0) + 1      # open, but nobody has used it
                    continue
                out.append(dict(self.describe(a["name"], d, t), config_dir="" if os.path.realpath(root) == home else root))
        live = {s["sid"] for s in out}
        self.files = {k: v for k, v in self.files.items() if k in live}
        return {"host": self.host, "at": self.now(), "accounts": [a["name"] for a in accounts], "sessions": out, "spare": spare}

    def describe(self, account, d, t):
        named = d.get("name") if d.get("nameSource") not in (None, "derived") else ""
        q = question_in(t.text) if t.who == "claude" else ""
        bridge = str(d.get("bridgeSessionId") or "")
        cwd = str(d.get("cwd") or "")
        return {
            "host": self.host, "account": account, "sid": str(d["sessionId"]), "pid": int(d["pid"]),
            "title": clean(str(named or t.title or t.first or d.get("name") or d["sessionId"][:8]), 80),
            "cwd": clean(cwd), "project": clean(os.path.basename(cwd.rstrip("/")) or cwd),
            "status": str(d.get("status") or ""), "who": t.who, "at": t.at, "question": q,
            "tail": tail_of(t.text) if t.who == "claude" else "",
            "error": t.error, "interrupted": t.interrupted, "tool": t.tool, "model": t.model,
            "tmux": clean(str(d.get("tmux") or "")), "headless": str(d.get("entrypoint") or "").startswith("sdk"),
            "remote": "https://claude.ai/code/" + bridge if re.match(r"^session_[A-Za-z0-9]+$", bridge) else "",
            "minutes": sorted([m, v] for m, v in t.minutes.items()),
        }


if __name__ == "__main__":
    opts = json.loads(sys.argv[1]) if len(sys.argv) > 1 else {}
    json.dump(Collector(opts.get("accounts"), opts.get("host", "")).snapshot(), sys.stdout, ensure_ascii=False)
