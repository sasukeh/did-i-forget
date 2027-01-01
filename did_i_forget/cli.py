"""Command line: the web page, a live terminal view, or one JSON snapshot."""
import argparse
import json
import os
import select
import shutil
import sys
import time
import unicodedata
import webbrowser

from . import __version__
from .core import ORDER, YOURS, Board, load_config

BARS = " ▁▂▃▄▅▆▇█"
WORD = {"blocked": "needs you", "error": "error", "question": "asked you", "stopped": "stopped",
        "running": "running", "background": "background", "done": "finished", "quiet": "cleared"}


def width(s):
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 0 if unicodedata.combining(c) else 1 for c in s)


def fit(s, n):
    out, w = "", 0
    for c in " ".join(s.split()):
        cw = width(c)
        if w + cw > n:
            break
        out, w = out + c, w + cw
    return out + " " * (n - w)


def ago(sec):
    m = max(0, int(sec // 60))
    return f"{m}m" if m < 60 else f"{m // 60}h{m % 60:02d}" if m < 1440 else f"{m // 1440}d{m % 1440 // 60}h"


def spark(minutes, now, cells, span):
    step, end = span * 60 / cells, now
    v = [0.0] * cells
    for m, n in minutes:
        i = cells - 1 - int((end - m * 60) // step)
        if 0 <= i < cells:
            v[i] += n
    top = max(v) or 1
    return "".join(BARS[0 if x <= 0 else max(1, min(8, round((x / top) ** .5 * 8)))] for x in v)


def screen(st, cols, rows, color=True):
    def c(code, s):
        return f"\033[{code}m{s}\033[0m" if color else s
    ss, now = st["sessions"], st["now"]
    yours = [s for s in ss if s["state"] in YOURS]
    run = sum(s["state"] == "running" for s in ss)
    head = f" {len(yours)} waiting for you " if yours else " Nothing is waiting for you "
    out = [c("1;30;43" if yours else "1;30;42", head) + f"  {run} running   {time.strftime('%H:%M')}", ""]
    hue = {a["name"]: 36 + i * -1 if i < 3 else 37 for i, a in enumerate(st["accounts"])}
    title = max(18, min(44, cols // 3))
    wave = max(8, cols - title - 33)
    last = None
    for s in ss:
        if s["state"] == "quiet":
            continue
        group = "yours" if s["state"] in YOURS else s["state"]
        if last and group != last:
            out.append("")
        last = group
        mark = "1;33" if group == "yours" else "1" if group == "running" else "2"
        out.append(c(mark, fit(s["title"], title)) + " " + c(str(hue.get(s["account"], 37)), fit(s["account"], 9)) + " "
                   + c(mark, fit(WORD[s["state"]], 11)) + c(mark, f"{ago(now - s['since']):>6} ") + " " + spark(s["minutes"], now, wave, 180))
        if s["state"] in YOURS and s["question"]:
            out.append("  " + c("33", fit(s["question"], cols - 4).rstrip()))
    for k, v in st["errors"].items():
        out.append(c("31", fit(f"cannot read {k}: {v}", cols - 1)))
    return out[:max(1, rows - 1)]


def watch(board):
    import termios
    import tty
    fd, old = sys.stdin.fileno(), None
    if sys.stdin.isatty():
        old = termios.tcgetattr(fd)
        tty.setcbreak(fd)
    sys.stdout.write("\033[?1049h\033[?25l")
    try:
        while True:
            cols, rows = shutil.get_terminal_size((100, 30))
            sys.stdout.write("\033[H" + "\033[K\r\n".join(screen(board.state(), cols, rows)) + "\033[K\033[J")
            sys.stdout.flush()
            if old and select.select([fd], [], [], 2)[0]:
                if os.read(fd, 16)[:1] in (b"q", b"\x1b", b"\x04"):
                    return 0
            elif not old:
                time.sleep(2)
    except KeyboardInterrupt:
        return 0
    finally:
        if old:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)
        sys.stdout.write("\033[?25h\033[?1049l")


def main(argv=None):
    p = argparse.ArgumentParser(prog="did-i-forget", description="See every Claude Code session you have running, and which ones are waiting for you.")
    p.add_argument("command", nargs="?", default="web", choices=["web", "watch", "status", "json"],
                   help="web: the live page (default) · watch: the live terminal view · status: print once · json: one snapshot")
    p.add_argument("--port", type=int, help="port for the page (default 4848)")
    p.add_argument("--open", action="store_true", help="open the page in your browser")
    p.add_argument("--demo", action="store_true", help="show invented sessions")
    p.add_argument("--config", help="path to config.json")
    p.add_argument("--version", action="version", version=__version__)
    a = p.parse_args(argv)
    config = load_config(a.config)
    board = Board(config, demo=a.demo).start()
    if a.command == "json":
        print(json.dumps(board.state(), ensure_ascii=False, indent=1))
    elif a.command == "status":
        cols, _ = shutil.get_terminal_size((100, 30))
        print("\n".join(screen(board.state(), cols, 10_000, sys.stdout.isatty())))
        return 1 if any(s["state"] in YOURS for s in board.state()["sessions"]) else 0
    elif a.command == "watch":
        return watch(board)
    else:
        from .server import make_server
        port = a.port or config.get("port", 4848)
        srv = make_server(board, port, hosts=config.get("allowed_hosts") or ())
        url = f"http://127.0.0.1:{port}/"
        print(f"did-i-forget is on {url}  (Ctrl+C to stop)", flush=True)
        if a.open:
            webbrowser.open(url)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


assert set(WORD) == set(ORDER)
