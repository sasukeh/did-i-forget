# did-i-forget

**A live wall for your Claude Code sessions: what is running, and what is waiting for you.**

[日本語](README.ja.md)

![The board: eight sessions as tracks, three of them with yellow bars showing how long they have waited](docs/board.png)

Run a few Claude Code sessions at once and one of them will ask you something while you are looking at another.
Leave this page on a spare screen and you can see it from across the room.

- **Each session is a track.** The wave is how much it wrote, minute by minute. It moves while the session works.
- **When it is your turn, the wave stops and a yellow bar grows.** Its length is how long you have left it. The question is written next to it.
- **The river at the bottom** is every session added together.
- **Several logins side by side.** Each `CLAUDE_CONFIG_DIR` gets its own colour.
- **Several machines.** Others are read over ssh. Nothing is installed on them.
- **Sessions without a terminal count too**, such as the ones you start from your phone with Remote Control.

It only reads the files Claude Code already writes. It does not add hooks, start sessions, or send anything anywhere.

## Run it

Python 3.9 or newer on macOS or Linux. No other dependencies.

```bash
git clone https://github.com/sasukeh/did-i-forget
cd did-i-forget
python3 -m did_i_forget --open          # the page, on http://127.0.0.1:4848
python3 -m did_i_forget watch           # the same thing in a terminal
python3 -m did_i_forget status          # print once; exits 1 if something is waiting
python3 -m did_i_forget --demo --open   # invented sessions, to look around
```

Click a track to read the last message, open the session, copy the command that resumes it, mark it as dealt with, or be reminded later.
A mark disappears as soon as the session says something new.

## Whose turn is it?

| Shown as | When |
|---|---|
| Needs your permission | Claude Code reports that the session is waiting for you |
| Stopped on an error | The last thing in the session is an API error or a usage limit |
| The question itself | The last reply ends with a question |
| Stopped midway | You interrupted it, or it has not answered for 10 minutes |
| Working | It is writing or using a tool |
| In the background | It has replied, but a command it started is still going |

The question is found by looking for a question mark near the end of the last reply. It will miss some and it will sometimes show one that did not need an answer.

## Settings

Optional. `~/.config/did-i-forget/config.json`:

```json
{
  "accounts": [
    { "name": "home", "dir": "~/.claude", "color": "#7cc7e8" },
    { "name": "work", "dir": "~/.claude-work", "color": "#f2a0c0" }
  ],
  "hosts": [
    { "name": "attic-server", "ssh": "me@attic-server" }
  ],
  "meters": [
    { "name": "usage", "command": "my-usage-script", "every": 300 }
  ],
  "sources": [
    { "name": "todo", "command": "my-todo-script", "every": 300 }
  ]
}
```

- Without `accounts`, every `~/.claude*` directory with a `sessions` folder is used. A host can have its own `accounts`.
- `hosts` need key-based ssh and Python 3.9 on the other side.
- `meters` prints `[{"account": "work", "label": "week", "percent": 42}]`.
- `sources` prints other things you might forget: `[{"title": "Call the bank", "due": "2027-01-15", "url": "https://…"}]`.
- `port` changes the port. `allowed_hosts` lists extra host names if you put the page behind your own proxy.

## Privacy

The page shows the last lines of your conversations. It listens on `127.0.0.1` only and has no login.
If you put it behind a proxy, anyone who can reach the proxy can read them.

## Good to know

Claude Code does not document `sessions/<pid>.json` or the transcript format, so an update can break this. Tested with Claude Code 2.1.358.

If you want to start and manage sessions instead of watching them, look at [agent-deck](https://github.com/asheshgoplani/agent-deck) or [herdr](https://github.com/herdrdev/herdr).
[ccpulse](https://github.com/rajfirke/ccpulse) is another read-only monitor, with costs and search.

## Licence

MIT. Not affiliated with Anthropic.
