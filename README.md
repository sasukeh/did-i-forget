# did-i-forget

**A live wall for your Claude Code sessions: what is running, and what is waiting for you.**

[日本語](README.ja.md)

![The dial: a clock face made of eight sessions, three of them with amber arcs](docs/board.png)

Run a few Claude Code sessions at once and one of them will ask you something while you are looking at another.
Leave this page on a spare screen and you can see it from across the room.

- **It is a real clock, and your sessions are its face.** Each session is a ring. The last twelve hours go once round, so the hand is always now.
- **The light is what each session wrote,** minute by minute. When one finishes writing something, sparks fly off the hand, more for more.
- **When it is your turn, an amber arc grows** from the moment it stopped. Leave it for twelve hours and the ring closes.
- **The number in the middle** is how many are waiting for you.
- **Several logins side by side.** Each `CLAUDE_CONFIG_DIR` gets its own colour.
- **Several machines.** Others are read over ssh. Nothing is installed on them.
- **Sessions without a terminal count too**, such as the ones you start from your phone with Remote Control.

There is a second view for reading rather than looking, with the same sessions as tracks and the time each has waited as a bar:

![The tracks view](docs/tracks.png)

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

Click a ring or a name to read the last message, go to the terminal it is in, open it in the Claude app, mark it as dealt with, or be reminded later.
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

The question is found by looking for a question mark, or a Japanese question ending such as ましょうか, near the end of the last reply. It will miss some and it will sometimes show one that did not need an answer.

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
- **Going to the terminal** works for sessions in tmux. "Open in iTerm2" opens a new window there (iTerm2 asks first). "Show in my terminal" switches the tmux client you used last. If you open the page from another computer, set `"reach": "me@this-machine"` so the link knows how to ssh back. A host can have its own `reach`.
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
