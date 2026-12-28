# callboard

callboard lets one Claude Code session run other sessions: it opens them, prompts them, keeps their cache warm,
asks them to compact, and stops them when their work is signed done. It is a plugin for Claude Code plus a VS Code
extension that opens the panels. This file is a guide for the person who runs it. The decisions and their reasons
are in the ADRs (`docs/adr/`, start with [ADR 0012](../../docs/adr/0012-callboard-plugin.md)); limits, codes and the
exact texts are in the code, and `/callboard help` lists every command. Nothing loads this file into a session.

## Parts

| Path | What |
|---|---|
| `plugin/` | The Claude Code plugin. A pure core in `plugin/hooks/core/` (no I/O, no text), adapters in `plugin/hooks/engine/` that feed it and act on what it returns, the texts table `plugin/hooks/texts.ts` and the one UI module `plugin/hooks/ui.ts` |
| `extension/` | The VS Code extension that opens, reopens and closes lane panels. Its one command, `callboard run block`, is the host side of the Run button. What it does: [`extension/README.md`](extension/README.md) |
| `link-extension.py` | Links that extension into VS Code from this checkout, once per machine (Install) |
| `patch-claude.py` | Patches the installed Claude Code extension, each piece on its own: the folder patch, so a lane of any folder of a multi-folder window opens there, and the pieces [docs/setup.md](../../docs/setup.md#the-claude-code-extension-patch) lists (`/patch-vs-claude`). Header comment: usage and exit codes |
| `test.sh` | The test entry point (Tests) |

## The sessions

Every session is managed unless callboard is off for it (`/callboard off`). A session has an id, a folder, a name, a
parent and a capability: none, lead or manager.

- **Lane.** Not a kind: any session with a lead or the manager above it. A lead makes one (`lane_create`, `lane_open`).
  A new lane opens with the chat overview of ai-toolkit's `overview` plugin off (a lead a conductor makes keeps it);
  `/overview on`, typed in the lane, turns it on, and without that plugin nothing happens.
  A lane does its work, writes its report, and signs it done: the
  last line of `<folder>/.archive/<LANE>/REPORT.md` is `status: done <its session id>`, appended, never overwritten.
  Only then can its parent retire it. A lane starts with Remote Control off (every ask of a connected session sends your
  phone a push): only you turn it on, by typing `/callboard remote NAME on`. The lane applies a wish
  once each time it starts; a chip click you make afterwards stays until you set the wish again, or the lane
  restarts. It needs the remote piece of the Claude Code patch (docs/setup.md).
- **Lead.** `/callboard lead [PATH…]`, typed by you in the session that coordinates a repo's lanes. It may create
  lanes in its own folder and the folders you list, and holds the tools that open, prompt, park, retire and list
  its lanes and answer their asks. A lead can also request a go (below). After a typed `/clear` it is a new session with no
  lanes: the old ones belong to the manager, which can park, unpark or retire them, until you resume the old conversation. A
  handover keeps them.
- **Conductor.** `/callboard conductor [pick | PATH…]`, typed by you: a lead that also makes, starts and closes leads,
  one per repo, in the repos you choose (`lane_create` with role `lead`). With nothing saved for the folder, the VS Code
  window shows a tick list: its other folders, ticked, and the git repos beside the conductor's folder, unticked. Tick
  and press Enter; Escape changes nothing, and the list closes itself after 80 seconds. It shows at most 100 rows and
  takes at most 32 ticks, and needs the panels extension in the window that holds the folder (as its first folder,
  unless Claude Code carries the patch); with no such window the command says so after 30 seconds. Or type the paths (at
  most 16). Either way callboard saves the list for that folder (`v2/conductors.json`), a later `/callboard conductor`
  there asks nothing, and `/callboard conductor pick` shows the list again with the saved repos ticked. A lead opens
  only in a folder the window lists, so a saved repo outside the window waits until the window lists it; on your ask the conductor writes a workspace file
  that lists them and hands you the line that opens it (docs/setup.md). A lead it makes acts only in its own
  folder, cannot make leads, and asks the conductor for a go. The conductor and everything under it count 8 live
  children per parent, leads and lanes together. [ADR 0013](../../docs/adr/0013-conductor.md).
- **Lead preset.** A folder may hold `.claude/callboard-lead.json`, `{ "command", "name", "model", "effort" }`, for
  example `{ "command": "sentinel", "name": "SENTINEL", "model": "sonnet", "effort": "high" }`. A session started
  there lists `/<command>`. Typed by you, it does what `/callboard lead` does (the name must be free,
  the model one of `LANE_MODELS`, the effort one of `LANE_EFFORTS`), then on the next quiet moment renames the session
  (its row takes the name only once the rename has landed) and sets its model and effort, and sends the lead one
  notice that names any step that failed. Only your typed turn
  runs it. A file that does not parse, or names a built-in or callboard's own command (`callboard`, `rest`,
  `unattended`, `lead`, `conductor`), registers nothing. Any folder you start a session in can declare one, so read the file of a repo you
  do not know before you type its command.
- **Command names.** `/callboard`, `/rest`, `/unattended`, `/lead`, `/conductor` and a preset's command are registered
  only when no other command (a built-in, your own, a skill's, another plugin's) already has the name, and callboard
  then leaves a run of that name to the command that holds it. The name is written to the session's callboard log
  (`command-taken`) and `/callboard status` lists it under "Held by another command"; for callboard's own
  commands the same word after `/callboard` (`/callboard lead`) works unless `/callboard` itself is the name held; a
  preset's command is renamed in its file.
- **Manager.** The one session that carries the name in `~/.claude/callboard/manager-name`, found by its registry name
  while it is live. It reaches every session on the Mac. Its role is in `docs/manager/README.md`.

The parent is computed, never stored: the session's lead if that is live (for a lead a conductor made, its conductor),
else the manager if live, else you.

Three kinds of stop, from least to most final: `lane_park` closes the tab and keeps the conversation (`lane_unpark`
reopens it with its history); `lane_retire` ends a signed-done session and removes the lane (final); `lane_terminate`
is the force stop: it always asks you and is refused while unattended mode is on, except for a lane no live session carries, which it removes with no dialog.

## A normal day

1. Start Claude Code in the repo (VS Code or a terminal), name the session with `/rename`, and type `/callboard lead`.
   A session you do not touch is still managed: its asks rise to its parent.
2. Ask the lead for work. It writes each lane a brief (`<folder>/.archive/<LANE>/BRIEF.md`), opens a panel, and
   starts the lane with it.
3. The lanes work. When a lane waits on a permission prompt, the dialog is yours for the first 30 seconds; then its
   parent sees the ask and must allow, deny, answer or escalate it by its rubric. With no choice it reaches the
   manager at 5 minutes of awake time (while unattended mode is on: 5 seconds and 30 seconds), and at 15 minutes an ask nobody answered is closed with a message that tells the
   session not to ask again until you have written in it. Your click always wins. By day an ask that reaches you is a dialog in the manager's
   session, closed again once the ask is decided elsewhere, or you tell the manager in words (ADR 0012). It says
   who wants what and shows the command or the input under it; a long one opens with its first lines and Show full.
4. A session that waits on a pull request registers it with `pr_watch` and is told when checks finish, reviews arrive
   or the PR is mergeable, merged or closed. A merge is still yours.
5. A big session is asked to compact before it loses its notes, and compacts itself (`request_compact`). A lead that
   wants a lane compacted says so in an ordinary message. A session whose work will outlast another compaction can hand
   itself over to a clear one in the same panel (`request_handover`, or the person's typed `/callboard handover`): it
   keeps its name, role, parent, children, goes and PR watches, and the old conversation is renamed `NAME~N`.
6. A lane finishes, signs its report, and its lead retires it. The lead is told of a signature in a check-in. A lane
   you may need again is parked instead. A session you are done with ends itself and is archived in the sidebar when you
   type `/callboard archive` in its panel (refused while it has sessions under it).
7. Before a long stretch, give a lead one go for the whole body of work (`/callboard go TEXT`, one to three lines) so
   its lanes do not ask again for each step; a lead no conductor made, or a conductor, can ask for one with `go_request`, which opens your dialog in its panel and, with a manager live, in the manager's chat too (the first answer closes the other; a No in either stands); a lane or a lead a conductor made cannot, and asks its lead or conductor. A go
   lasts 24 hours (less when the session asks for less) or until `/callboard go off`, covers the session and the sessions under it, and never covers a merge,
   a force push, a push to main or production, a delete outside the work, or the rest of the list `go_status`
   prints (ADR 0009). It counts only while the protected-paths guard is in place.
8. Before you leave the Mac for hours, type `/callboard unattended 8h` (30 minutes to 14 hours, or a time such as
   `17:30`). Nothing else changes except timing: an ask reaches its parent after 5 seconds instead of 30 and the
   manager after 30 seconds awake instead of 5 minutes, no callboard dialog opens at you, `go_request` is refused, a force stop is refused, a subagent's
   dialog is denied with "run it yourself", and the manager closes at once, with a note that you are away, every
   ask it may not or cannot decide. Anything nobody answers is closed at 15 minutes. `/callboard unattended off`, typed
   by you, ends it ([ADR 0008](../../docs/adr/0008-unattended-mode.md), amended by ADR 0012).

A lead you leave idle is told, in one check-in turn, what happened to its lanes: an ask that is its to decide, a lane
that signed done, is gone, has waited on a prompt for 5 minutes or has been idle.

## Commands

`/callboard help` prints the full table and is the authority.

- **Look:** `status`, `lanes`, `help`.
- **Roles and switches:** `lead [PATH…]`, `conductor [pick | reset | PATH…]`, `lead off`, `off`, `on`. `/lead` and `/conductor` type
  the first two without the `/callboard` word; `conductor reset` forgets the repos saved for the folder.
- **A lane's Remote Control:** `remote NAME on|off` sets the wish of the lane NAME (it starts off); the lane applies it once each time it starts, within seconds.
- **Settings:** `config [keepalive on|off | managed on|off | rolepill on|off | plugintitle hide|show | ping 30-55 | stop 1-8 | idle 150-800 | working 150-900 | reset]`,
  `rest` (or `/rest`), `go TEXT`, `go off [ID]`, `unattended Nm|Nh|HH:MM|off`.

Anything that widens what a session may do (a lead role, a go, a setting) needs your own typed turn: a model cannot run
a `/callboard` command at all, and the plugin refuses a form that changes what a session may do unless it came from
your own prompt or phone. `rest` and the prints (`status`, `lanes`, `help`, `config` and `unattended` with no argument) run from anywhere.

`/callboard config` shows the settings, each with the key it is typed by and its choices or range. The defaults: keepalive on, managed mode off, the role pill on, the plugin title shown, a
ping after 50 minutes, a stop after 2 hours, and the compaction nudge levels (300k and 400k tokens). `config reset` restores the
defaults. `plugintitle hide` takes effect only through the Claude Code patch
([docs/setup.md](../../docs/setup.md#the-claude-code-extension-patch)): run `/patch-vs-claude`, then reload each window.

### Managed mode (a test build)

On a Mac where an organization's settings are installed, or under a Team login, Claude Code's built-in guard skips a
person's plugin hooks on `classic.*` and `prompt.compose`. Callboard then loses its briefing, its compaction
bookkeeping and its mid-turn notes. `/callboard config managed on` (your own typed turn) moves those three onto hooks
the guard leaves alone; the code is in `plugin/hooks/managed/`. With it off, nothing changes. A session started where
organization settings are found, with the switch off, shows one toast naming the switch, and `/setup-callboard` checks
it too.

- **Briefing:** it rides on the next prompt as context you do not see, after a session starts, a role or parent
  change, `/lead` or `/conductor`, a resume and every compaction. A change between those points reaches the session
  with its next prompt. The plugin's own turns (a lane's cue, the note after a compaction or a handover, a notice)
  carry it after their text when it is due; the keepalive ping goes bare.
- **Compaction:** a compaction a session asked for is booked when the compact command's own promise settles; Claude
  Code's own autocompact is booked when the context falls to half or less from at least 40k tokens. Both reports of
  one compaction book it once. An autocompact in the middle of a turn sends the briefing into that turn at once. A
  `/compact` you type on a smaller context, or one that keeps more than half, is not seen, so the briefing is not
  sent again after it. A rewind that halves the context is taken for a compaction: the briefing is sent again
  and the size nudges are counted anew.
- **Mid-turn notes:** check-ins, size nudges and PR notes go into a running turn as the plugin's own message,
  one every 2 seconds at most; between turns they go as before.
- **Not yet:** the ask relay. Asks still use `classic.PermissionRequest`, so under the guard a lane's permission
  prompt stays in the lane's own panel.

Two behaviours rest on engine facts still to be checked on a guarded Mac: that a `wait: false` prompt enters the
running turn (else the notes and the briefing arrive at the next turn), and that the compact command's promise
settles after the compaction (else the context fall books it).

Reserved names: `MANAGER` and the manager's own name.

## Install

Callboard has no installer ([ADR 0003](../../docs/adr/0003-symlinked-install.md)). The plugin and the panels
extension load straight from your live checkout of this repo, which stays on `main` and moves only by a
fast-forward after a merge. Agents never edit that checkout; they work in clones under `/tmp`. Nothing needs sudo or
a fetch. `<checkout>` below is the clone's absolute path. The full order of steps is `docs/setup.md`.

Callboard reads the session list at `~/.claude/sessions` and supports sessions run under `~/.claude` (other
config folders: ADR 0002, the `CLAUDE_CONFIG_DIR` amendment).

### Default load (every session)

One line in the `env` block of `~/.claude/settings.json`, which Claude Code applies to every session it starts:
VS Code opened from the Dock, any terminal `claude`, peers and background workers.

```json
"CLAUDE_CODE_PLUGIN_DIRS": "<checkout>/tools/callboard/plugin"
```

Add it yourself. If `env.CLAUDE_CODE_PLUGIN_DIRS` holds another value, keep it and decide by hand. Otherwise this
keeps a backup, sets the key and leaves every other setting as it was; fill in `<checkout>` first, and the diff
should show only that line (and a comma on the line before it, when the key is new):

```
cp ~/.claude/settings.json ~/.claude/settings.json.bak-callboard && /usr/bin/python3 -I -c "import json,os;p=os.path.expanduser('~/.claude/settings.json');d=json.load(open(p));d.setdefault('env',{})['CLAUDE_CODE_PLUGIN_DIRS']='<checkout>/tools/callboard/plugin';open(p+'.tmp','w',encoding='utf-8').write(json.dumps(d,indent=2,ensure_ascii=False)+'\n');os.chmod(p+'.tmp',os.stat(p).st_mode&0o777);os.replace(p+'.tmp',p)" && diff ~/.claude/settings.json.bak-callboard ~/.claude/settings.json
```

Sessions pick it up when they next start. Settings `ask` rules do not gate the plugin's tools, so add none: their own
checks are the gate. A process running as you can repoint the variable by editing the settings file, and a launcher's
clean start (`env -i`, `--force-disable-user-env`) would not close that either.

### The panels extension

`link-extension.py` makes `~/.vscode/extensions/notitial.callboard-panels-<version>` a link to
`<checkout>/tools/callboard/extension` and registers it in VS Code's `extensions.json`. Without `--apply` it only
shows what it would do. Quit VS Code (Cmd+Q) first and run it from a plain Terminal:

```bash
/usr/bin/python3 -I <checkout>/tools/callboard/link-extension.py --apply
```

It refuses anything it would have to guess about (a real folder or a foreign link under a
`notitial.callboard-panels-*` name, a malformed `extensions.json`) and names the file; a refusal changes nothing.
`--remove --apply` undoes it. Details: `docs/setup.md` and `--help`.

The script does not look for the extension's earlier id `local.callboard-panels-*`. Such a copy would answer
every lane open as well and open every lane twice, so check for one yourself and remove it:

```bash
ls ~/.vscode/extensions | grep -i local.callboard-panels
```

The version is fixed, so an update is a fast-forward of the checkout plus a window reload (Command Palette,
Developer: Reload Window). Output > Callboard Panels shows the build it loaded. A change to
`extension/package.json` needs a version bump: quit VS Code, fast-forward the checkout, run the script again, reopen VS Code.

A window answers a lane open only when the lane's folder is its first workspace folder, so open further windows from
inside VS Code (File, New Window). With the patch of the Claude Code extension (`patch-claude.py`,
docs/setup.md) one multi-folder window answers for every one of its folders.

### Manager setup: keep agents off the store (by hand)

One `permissions.deny` line in your global `~/.claude/settings.json` keeps an agent's Edit and Write tools off
callboard's state folder (`~/.claude/callboard/`, which holds this machine's callboard settings in `v2/config.json`, the
session table and the go records). `docs/setup.md` has the line. It stops the file tools, not a shell write. The same
folder is also kept from agents by ai-toolkit's protected-paths hook and its marker file (`docs/setup.md`, Keep agents
off the live checkout), which stops the file tools and a shell line that names the path; the line holds when the hook
does not run.

### Install check

The first test in `docs/setup.md` is the install check: in a restarted session, type `/callboard config ping 45`
yourself and see it apply; a model cannot run `/callboard` commands at all. Put the ping value back afterwards.

## How cost is kept down

A session's prompt cache lives an hour from its last call. An idle session pays about 1.25 times its context to
write that cache again, where a short turn inside the hour costs about 0.1 times. So the plugin pings an idle session
just before its cache expires (about 50 minutes), stops 2 hours after the last real work (two pings, with the
defaults), and sends nothing while the Mac sleeps. A big session is asked to compact instead of being pinged again.
A lane signed done is never pinged.

Type `/rest` in a session you will not touch for hours: it stops the pings for that idle gap and the cache expires.
Its next real turn restores them. An agent can set the same rest for its own session with the `rest` tool: when you or
any other session asks it to go idle and nothing of its own is running, or when it expects you to be away for hours.
It asks nothing, because it only narrows, and a subagent's call is refused. A rest stops pings only: a PR notice still
wakes a lane that rests while it waits on CI, and that turn does not end the rest: the next real turn does.
`/callboard config keepalive off` stops pings for every session on this Mac.

A compaction asked for by a nudge (past 300k tokens by default) is always the session's own act: it writes where it
is to its report or STATE file, calls `request_compact`, and carries on from its continuation. A message that comes
in meanwhile does not cancel it: it then runs after that message's turn. Unsent text in the prompt box holds it back;
15 minutes after the last turn it is dropped. Interrupting the turn that asked, or one it waits for, cancels it. The session is told whenever its
compaction did not run. A handover is the session's own
choice too (the 300k and idle nudges offer it when the work will outlast another compaction): it writes its state to a file under its `.archive/`, calls `request_handover`, and the clear
session reads that file first; one handover in 30 minutes, none while a background agent runs, and a new prompt cancels one that waits. The nudge levels and
the ping times are settings.

## Where things live

Under `~/.claude/callboard/` (nothing in a repo is trusted):

| Path | Holds |
|---|---|
| `manager-name`, `manager-rules.md` | The two per-machine files you write: the manager's session name, and your standing rules for the manager (`docs/setup.md`) |
| `v2/` | The plugin's state: its session table (`v2/sessions.json`), the repos saved for each conductor folder (`v2/conductors.json`), and the requests for the panels extension (`v2/open/`). At its start each session deletes old files in three folders: usage figures (`v2/usage/`) and PR watch lists (`v2/prs/`) not written for two days, and session logs (`v2/log/`) not written for 90 days |
| `OFF` | When this file exists, no tier's answers count; remove it to allow them again |

The plugin's settings are in `~/.claude/callboard/v2/config.json`. Lane briefs and reports stay in the repo
under `.archive/<LANE>/`.

## When something is refused

A tool's refusal reads `<tool> refused: <reason>` and says whether to retry; retry only when it does, and otherwise
tell the person the reason. Look at `/callboard status` and `/callboard lanes` in the session first.

- **A lane did not answer a cue.** The cue waits 20 seconds. The lane may still act on it: do not repeat the call; check
  `lane_list`.
- **The window refused an open.** The refusal names its code and the next step: call again now
  (`registry-incomplete`, `stale`), call again in about 2 minutes (a new panel's `timeout`, `ambiguous` or
  `unnamed-panel`: a panel from an earlier open may still come up there), or tell the person.
- **No window answered an open.** Check that the extension is linked and VS Code was started after the link, and
  that a window has the lane's folder as its first folder (or the patch is in).
- **A stopped lane's tab stays.** Check the extension is linked and VS Code was started after the link.
- **`/callboard` does nothing.** The plugin loaded only if a session started after the Default load line was set.
- **No tier answers an ask.** A tier's answers count only while the protected-paths hook is wired in your settings,
  `~/.claude/callboard/.protected-checkout` exists and `~/.claude/callboard/OFF` is absent (`docs/setup.md`).

## What callboard does not guard against

It guards against an honest mistake, not against code running as you: any such process can write the state files, a go
or an answer file, and a registry file. The protected-paths guard keeps agents' file tools off the state folder, and a hook
that fails leaves the dialog with you with no deadline (ADR 0012, Consequences). Beyond that, specific to what you see:

- Messages between sessions carry no proof of who sent them.
- A PR notice's counts include the lane's own comments (ADR 0010).
- What a tier handles and what it passes up is guidance in its rubric, not a check in the plugin. A tier that
  misreads it, or is talked round by a lane's input, can allow what a guard or hook was written to put in front of
  you (ADR 0012, Open questions).
- The `/callboard` typeahead is tested against the test kit only: how a terminal, a VS Code panel or a phone draws
  the rows is not checked against a live engine.

## Tests

```bash
bash tools/callboard/test.sh
```

It runs the plugin's core and engine specs, the extension tests, `claude plugin validate` and `claude plugin test`
on the plugin, and the `link-extension.py` and `patch-claude.py` tests. CI runs all of it. The plugin's tests sit
beside its code (`plugin/hooks/**/*.spec.ts`) and in `plugin/test/`.

The script takes a machine-wide turn first (`tools/test-turn.sh`) and runs its steps at a lower priority, so two
local runs never overlap: while another run of it or of `tools/test-all.sh` holds the turn, it says so and waits.
A turn whose holder is gone is taken over at once. If the turn is older than 25 minutes and its holder is not
known to be gone, the script stops with exit 3. Check that no test run is still going, then clear it and run the
script again:

```bash
rm -r /tmp/ai-callboard-fulltest.lock
```

Paths that act on cues, restores and compaction run only against mocks. Before a change reaches the live checkout,
try it in a lab VS Code (its own `--user-data-dir`, launched with `env -i`): start, resume and compact end
to end, a real manager and several lanes at once.

## Where the detail is

| Topic | ADR |
|---|---|
| The plugin: one session model, one ask chain, unattended mode | [0012](../../docs/adr/0012-callboard-plugin.md) |
| The earlier design: cues, lanes, park, check-ins, keepalive (history) | [0002](../../docs/adr/0002-callboard.md) |
| Why it loads from a live checkout | [0003](../../docs/adr/0003-symlinked-install.md) |
| The go | [0009](../../docs/adr/0009-go-given-once.md) |
| PR notices | [0010](../../docs/adr/0010-pr-notices.md) |
