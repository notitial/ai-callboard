# Managed-mode probe: how to run it

A throwaway mod that answers probes P1-P7 of the managed-mode plan. It is not callboard and is never merged. Run it in
one Claude Code session on the laptop where the built-in guard (`cc-plugin-sec-default`) runs. It changes nothing in
the live checkout or in any settings file; every file it makes is under `/tmp/mgprobe` or `/tmp/mgprobe-src`.

Every call it touches carries the marker `MGPROBE-<id>` in its input; other calls pass untouched. Commands only write
scratch files under `/tmp/mgprobe`, and the one network call is a WebFetch of `https://example.com`.

## 1. Fetch and load

```sh
git clone --branch probe/managed-mode --single-branch https://github.com/notitial/ai-callboard.git /tmp/mgprobe-src
mkdir -p /tmp/mgprobe/other
echo alpha > /tmp/mgprobe/MGPROBE-p4-edit-unread.txt
echo alpha > /tmp/mgprobe/MGPROBE-p4-edit-read.txt
echo hello > /tmp/mgprobe/MGPROBE-p3-read.txt
```

```sh
cd /tmp/mgprobe && claude --permission-mode default --plugin-dir /tmp/mgprobe-src/tools/managed-probe/plugin
```

- Plain default permission mode matters (P3 compares the verdict with the dialog), so do not switch modes in the session.
- If this laptop's `settings.json` sets `CLAUDE_CODE_PLUGIN_DIRS`, callboard loads beside the probe. That is fine, but
  say so when you report.
- The results file `/tmp/mgprobe/results.json` is rewritten on each launch: copy it before you start a second session.

## 2. Steps in the session

Type `/probe` to list them. Each `/probe <step>` prints exactly what to paste to the model and what to note. Notes
go into the results file with `/probe note <text>`. Run them in this order, in one session:

| Step | Probe | What you do |
|---|---|---|
| `/probe ctl` | guard control | paste the one command it prints. `/probe report` must then say "Guard active"; if it says "GUARD ABSENT, RESULTS INVALID", stop and tell us |
| `/probe p1` | P1 | a Bash call that would ask is held 2 minutes by the mod; no dialog may open meanwhile |
| `/probe p1b` | P1b | the same, and you press Escape once after about 30 s |
| `/probe p2` | P2, P2c | six calls the mod answers in place (`{ result }`, `{ deny }`, at `tool.call` and `tool.run`, and for a question); note what the model reports |
| `/probe p3` | P3 | three calls; after each, note whether a dialog opened |
| `/probe p4` | P4, P4b, P4c | the mod calls Bash and Edit as the session's own; answer Yes to each dialog, note the command text and the exact words of every choice. Never click a "don't ask again" choice |
| `/probe p4e` | P4b | Edit of a file the model has read: does a diff dialog open |
| `/probe p5` | P5 | a note is submitted while two `sleep` commands run; the model says when it got it |
| `/probe p6` | P6 | after a few exchanges, the mod compacts the conversation; then you run `/compact` once by hand |
| `/probe report` | all | prints the guard verdict, whether the mod list names `sec-default`, and the entries by kind |

Then paste back the whole file:

```sh
cat /tmp/mgprobe/results.json
```

It holds tool names, verdicts, timings and your notes. It holds no prompts and no paths beyond `/tmp/mgprobe`.

## 3. P7: a catch-all hook, in a second session

Run the same three requests in two sessions, one after the other: first with the catch-all mod, then without any probe
mod. Note any difference with your own words in your reply.

```sh
cd /tmp/mgprobe && claude --permission-mode default --plugin-dir /tmp/mgprobe-src/tools/managed-probe/plugin-p7
```

Ask the model, in this order:

1. Run this Bash command as one call: `for i in 1 2 3 4 5; do echo line $i; sleep 2; done`. Do the lines appear one by one while it runs, or all at the end?
2. Fetch https://example.com with WebFetch and say its page title. Does it return normally?
3. Call one read-only tool of one of my MCP servers (pick any, name it) and say what came back.

Then end the session, run

```sh
cat /tmp/mgprobe/p7.json
```

and paste it. Then start `cd /tmp/mgprobe && claude --permission-mode default` with no probe mod and repeat the three
requests. Say what differs: live output, a WebFetch that moves to the background, an MCP tool that behaves differently.

## 4. What each result decides

| Probe | A pass means |
|---|---|
| P1 | `p1-held` shows about 120000 ms, no `state` entry with `waiting` during the hold, `p1-start.check.decision` is `ask` |
| P1b | `p1-held.signalAborted` is true after Escape and the call ended as interrupted (the relay can close an ask on Escape) |
| P2 | each marked call shows the in-place answer to the model; `tool.call` and `tool.run` alike; the question answered in `p2-ask` is read back |
| P3 | `p3-verdict.decision` is `ask` exactly for the calls where you noted a dialog |
| P4 | `p4-cd` text is the `cd` folder, `p4-cwd` is the session folder; the dialog showed the command as sent; the choices you noted say if "don't ask again" is offered; `p4-edit-unread` is refused or not |
| P4b | `p4-forced` and `p4-edit-*`: a dialog opened although the default verdict was `allow` (see `check` entries `own: true`, and `elapsedMs`) |
| P5 | `p5-note-entered` and the model's account: the note landed in the running turn after `p5-a`, before the final answer |
| P6 | `p6-settled` comes after the compaction (a `measure` entry with `drop: true` before it); `/compact` by hand shows a `drop` too |
| P7 | the difference you note between the two sessions |
