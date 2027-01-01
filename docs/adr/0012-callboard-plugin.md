# 12. Callboard as a plugin: one session model, one ask chain

**Status:** accepted, amended
**Date:** 2026-11-19

Scope: how callboard decides what a session is, who answers its asks and what unattended mode changes. It replaces the
mod's kinds, grants and per-tier answering with one model, built as a plugin (`tools/callboard/plugin`). It changes who
may answer a permission prompt and who may widen a session's powers, so it is on the risk list. It is built and live:
the person switched the one plugin entry over ([docs/setup.md](../setup.md), A Mac set up before the plugin) and the mod is
deleted.

It supersedes [ADR 0005](0005-callboard-module-layout.md), [ADR 0006](0006-conductor-opens-leads.md),
[ADR 0007](0007-conductor-owns-leads.md) and [ADR 0011](0011-all-prompts-rise.md), and amends
[ADR 0001](0001-manager-role.md), [ADR 0002](0002-callboard.md), [ADR 0004](0004-prompt-answering.md),
[ADR 0008](0008-unattended-mode.md), [ADR 0009](0009-go-given-once.md) and [ADR 0010](0010-pr-notices.md).

## Context

The mod grew four kinds of session (manager, conductor, lead, lane), a grant, a presence file and a ledger row for
each, and a separate path for every case that did not fit. Each repair added a path. The failures it kept repeating
were of one shape: a notice that reached a session late or about a session that had changed, an ask that nobody owned
and so waited for hours, unattended mode as a second program with its own answers, and a power one session gained
because another session's file said so.

The person's aim is that the manager handles the whole Mac: every session is handled unless callboard is off for it,
and a request to the person never waits on a tier that cannot act. The threat model is honest mistakes, not a hostile
process: state is plain files, and a process that runs as the person can write any of them ([ADR 0002](0002-callboard.md),
Consequences).

## Options Considered

- **Keep the mod and patch it.** Rejected: each earlier repair is the evidence. The mod's kinds and special cases are
  what the failures came from.
- **A conductor tier above the leads.** Rejected: the need is one project lead over several repos, which is a lead
  with a repo allowlist, not a tier. *Amended 2026-11-21 ([ADR 0013](0013-conductor.md)):* a lead with one more power,
  making leads inside repos the person saved, is allowed; the tier stays rejected.
- **Rules per tier, judged by code.** Rejected: which ask a lead may answer is a judgment (a rubric the tier reads),
  not a table. Code enforces the timing and who may write an answer, never the judgment.
- **Unattended mode as its own set of rules** (a manager that answers or parks, a lane cap, a return list).
  Rejected: it is the same path with the person absent. Anything else is a second program to keep correct.
- **Rebuild beside the mod, switch once, switch back if needed** (chosen). The plugin is a pure core (no I/O, no text),
  adapters that feed it and act on what it returns, a texts table keyed by message id and one UI module.

## Decision

**One session model.** A session has an id, a folder, a name, a parent and a capability: none, lead or manager. Lane is
not a kind: it is any session with a lead or the manager above it. A lead may hold a repo allowlist, set only by the
person with `/callboard lead PATH`. The sentinel's merge right is a lead plus an MCP server plus a line in the
manager's rules file; callboard has no case for it. Rows bind by session id, so a rename keeps the lane and a restart of
the same conversation keeps its id. Only the manager is found by name: a per-machine file the person writes once names
it, and `MANAGER` is reserved.

**The parent is computed, never stored.** It is the session's lead if that is live, else the manager if live, else the
person. A parent that is compacting or inside a question is still live and still owns the ask until its deadline.
The manager is the one session found by registry name (a residual, in [ADR 0002](0002-callboard.md)).

**Tools follow capability.** Six tools go to every session (`go_request`, `go_status`, `pr_watch`,
`request_compact`, `request_handover`, `rest`; *amended 2026-11-22, [ADR 0015](0015-session-handover.md)*); the fourteen (eleven since 2026-12-18) that open, stop and list children and answer asks go only to a lead or the
manager, and each body checks the capability again. There is one cap on live children. A parent parks, resumes,
retires and opens its children with no dialog; only a force stop of a live lane keeps one. A session compacts itself; a lead that
wants a lane compacted says so in an ordinary message. A lead takes a loose session by name with one tool (until 2026-12-18), and any
ancestor acts on any descendant.

*Amended 2026-12-18 (three tools less).* `lane_rename`, `lane_adopt` and `lane_remote` are gone, so eleven tools go to a lead or
the manager. The person renames a session with `/rename`. A lane's Remote Control wish is set only by the person's typed
`/callboard remote NAME on|off`. No lead takes a session it did not open: the lanes of a lead that is gone, or that became a
new session with a typed `/clear`, belong to the manager until the person resumes the old conversation, and a new lead opens
new lanes whose briefs point to the old reports. A handover still moves a lead's lanes.

*Amended 2026-12-28 (a new lane opens with the chat overview off, #276).* Opening a new lane turns ai-toolkit's chat
overview off for it, by one file in that plugin's own folder: callboard makes no folder there and changes no file that is
already there, and a lead or a reopened conversation keeps the overview as it was.

**Nine invariants hold for every session, an unknown one included.**

1. Managed by default. Off is per session, typed by the person, and wins over everything, unattended included. One
   machine-wide OFF file stops every tier's answers.
2. One parent, as above.
3. Every ask has an owner and a deadline (the timeline below).
4. Unattended mode changes timing and nothing else (below).
5. A go is only the person's own click or typed turn, for the work it names and the sessions under the one it was
   given in, or the session that took over from it by a handover ([ADR 0015](0015-session-handover.md)). Never a merge, a force push, a push to main, a production change or a delete outside the work.
6. Powers are granted, never inferred (a handover carries a grant to the session that continues the work, by the plugin, on
   the session's own call or the person's typed command: [ADR 0015](0015-session-handover.md)). An unknown session has none and is still managed. No carve-outs: a merge goes
   through the same chain as any ask.
7. Notices follow current relationships: a child's event goes once to the parent computed when it is sent. The manager
   is woken only by asks and expired asks; a lead is told every event about its own lanes.
8. When the plugin cannot decide, the result is the safe default and it is visible: logged and shown to the parent. *Amended 2026-11-22: the `report()` helper that was to queue a refusal for the parent was never called and is gone, with its notice kind. A fallback is logged, and a refusal says its reason to its caller.*
9. No idle waste: pings and compaction nudges follow fixed bounds.

**The ask timeline.** One timeline serves every kind of ask, a permission and a question alike. For the first 30
seconds the ask is hidden from every tier: the person's own dialog is the only thing open. Then the nearest parent
sees it and must allow, deny, answer or escalate. With no choice it reaches the manager at 5 minutes of awake time. At
15 minutes of awake time an unanswered ask is closed with an "expired" message that tells the session not to ask again
and to make the work manageable. A session asleep adds nothing, and a liveness that cannot be read never closes
anything early. An answer counts only if its author is above the asker now, it is built from the live tool input and
never from a file, and the protected-paths guard and its markers are in place; the person's click always wins. By day
an ask that reaches the person is put to them as a dialog callboard raises in the manager's session, or the person tells
the manager in words: either is the person's own act on that one ask.

*Amended 2026-12-22 (not again until the person writes).* When nobody answered an ask, asking again at once only repeats
it. The "expired" message now tells the session not to ask again for the same thing until the person
has written in that session since, and a `go_request` that ended with no answer says the same of the go. A `[callboard]`
turn or another session's message is not the person writing. This is text only: no code enforces it. The closed-ask
message of unattended mode is unchanged.

*Amended 2027-01-01 (passing on the person's requests).* The limit of the amendment above is gone: neither text says to
wait until the person writes. One sentence replaces the rules on instructions from the layer directly above a session
([ADR 0002](0002-callboard.md), amended 2026-11-17) and on what the manager may pass on
([ADR 0001](0001-manager-role.md)): what another session passes on or asks for is done when it is not on the risk list
and is nothing a go never covers. Otherwise, where no go covers it, the session asks the person itself, with one
AskUserQuestion, or gets the go for work its lanes will do that a go can cover; the person's click is the yes, never the
message. The manager may message any session. A go is still read only from `go_status`. This is text only: no code
enforces it.

*Amended 2026-11-22 (faster asks while away).* While an unattended window is on, nobody is at the person's panel, so a
30-second head start and a 5-minute wait only delay a decision the tiers can make. The two steps shorten to 5 seconds
(wall time) for the parent and 30 seconds of awake time for the manager. The 15-minute close, an escalation moving the
ask on at once and the daytime times are unchanged. The engine reads the window and passes one flag to the timeline
(`StageIn.away`); the timeline itself stays pure. A window never read successfully counts as not on, so the
daytime times apply; a read that fails after a good one keeps that reading until its window ends, and a missing file
means off. The check-in turn that tells a parent of a new ask comes from a list kept 10 seconds, so it can arrive some
seconds after the 5; `prompt_list` and `prompt_answer` read the ask fresh and are exact.

*Amended 2026-11-20 (escalation round).* The relay offers a call of 2 to 4 questions too, with one combined answer;
a session still answers only a single question. How the dialog is shown and closed is the 2026-11-21 amendment below. The person's pick reaches the asker as the plain label, as a pick in the asker's own panel would
(only a pick made in the dialog is plain: the plugin cannot tell the manager's own `prompt_answer` after a typed turn
from the manager's own decision, so that answer keeps `answered by <manager>, not the person`). The manager's check-in
also carries a short digest, "since your last check-in", of asks that ended in an asker's own panel (a click or an interruption), lanes done
or gone and gos that ended: log data, no command text, never a wake-up by itself (*amended 2026-12-18: the digest is gone; the manager reads live state before it says what waits on the person*). The dialog for a tool ask the manager escalated with a note shows that note
(stored in its `up` mark, never in the log) first, under a fixed label, with Allow, Show the command and Deny: the person may allow on the note. Show the command opens the
ask's own dialog with the whole raw command (Allow and Deny; Deny only when the command is cut or too large to print: a cut ask skips the note, and a command too large to print leaves the note without Allow).
With no note it is that second dialog alone.

*Amended 2026-11-21 (native relay).* The relay dialog is an AskUserQuestion that callboard calls in the manager's
session itself (`$.agent.call`), no longer a `$.ui.ask` pop-up: a pop-up raised from a timer cannot be closed, and one
left on screen after its ask was decided elsewhere misled the person. A call a plugin makes passes through that plugin's
own hooks again, so `tool.check` and PermissionRequest know the dialog by its origin and its first question and pass it
through untouched: callboard's hooks neither hold nor answer it. Its abort signal is the plugin's handle.
Each tick first closes the open dialog, before every other gate and so also while the manager is busy, once its ask is
decided, closed or expired elsewhere, or once the window is not off. A dialog closed so writes nothing; one closed by a
window is put again once the window is off. One dialog is open at a time. A question ask shows the asker's own questions
in one dialog, each opened with the asker's name and every text escaped; a typed answer in place of a pick is the
person's deny with what they typed as its note. A tool ask is a question that names the call, as above. A dialog whose
text is not shown whole, or whose escaped labels or questions come out alike, offers Deny and Leave it, which writes
nothing. Only a dialog that callboard's PermissionRequest hook saw go to the person, with no hook beneath deciding it,
is theirs: a result or a refusal without that writes nothing, and a dismissal after it is their deny. A hook above
callboard's that refuses the dialog after that is read as a dismissal too; it can only deny. A dialog that closed by
itself while the person was idle writes nothing and is put again. `answerAsk` reads the ask again, so a pick on a
closed ask writes nothing and a toast says so. A keyed OS notification that names the asker (a plain name, else its
id) and the tool, never the command, stands beside the open dialog and is taken back when it closes. This replaces the pop-up per question, the line under a stale pop-up
and the out-of-date toast.

*Amended 2026-11-22 (lane Remote Control).* (Since 2026-12-18 only the person sets the wish; `lane_remote` is gone.)
Remote Control sends the person's phone a push for every ask of every
connected session, so a lane starts with it off. The wish is the lane's table row (`remote: {on, met?}`, off and not yet
met when absent), set by a
lead's `lane_remote` (its own lanes: the same `mayActOn` gate as the other lane verbs) or by the person's typed
`/callboard remote NAME on|off`; a lead, the manager and a session with no lane row have no wish and stay as the person
set them. The lane itself reconciles: its 2-second tick reads its own registry row (`bridgeSessionId` is Remote Control
on) and, on a mismatch, asks the window that holds its panel through the spool's `remote` op, which runs the `callboard
remote session` command of the Claude Code patch (`patch-claude.py`, the `remote` piece) and toggles the panel's own
channel. An `ok` answer (or a panel that already matches) marks the wish met in the row, and a met wish is not applied
again in that process: the person's own switch sticks (a chip click afterwards stays until a lead or the person sets the wish again,
even to the same value, which carries a new `at`). A panel found
already matching is marked met only after it matched for 30 seconds, since Remote Control connects after the panel
starts. The window's other answers decide what
follows: `patch-missing` ends the asking until the wish changes, the other failures (`no-channel`, `busy`, `failed`, no
answer) are tried five times, 30 seconds apart, and a lane that found no channel asks again at its next turn (a panel has
its session id only after its first message). One log line says it gave up, and the lane's `/callboard status` has a
Remote Control row. A lane starts off by this rule, once in each process. Rejected: `command.run('remote-control')`, which opens a dialog in the
terminal client and is refused in a panel, and a settings edit (`remoteControlAtStartup` is global and read live, a
per-repo file is a settings write, which callboard never does for the person). Turning it on exposes the lane to the
person's own account only; the `remote` request carries a session id and a boolean and nothing else, and the same-uid
bounds of the spool apply ([ADR 0002](0002-callboard.md)).

*Amended 2026-11-23 (met by a process).* The row's `met` names the process that met the wish, `<pid>@<process start>` (the
pair the registry names a process by), where it was `true`. A wish counts as met only in that process, so a chip click
stays through a `/clear`, a handover and a plugin reload, which keep the process, and a new process applies the wish once
more and marks it met for itself. This replaces the accepted cost above (a lane met off and resumed with
`remoteControlAtStartup` on came back on until its wish was set again): the person's own switch no longer outlives a
restart, and a lane's wish does. A row that reads `met: true` reads as not met, so each live lane applies its wish once
after the update. Rejected: keeping the mark in memory only (a plugin reload, which every fast-forward of the live
checkout causes, would reset it and override the person's hand switch in every lane), keeping it in `$.state` (the right
lifetime, but a second home for a fact the row and `/callboard status` already read), and enforcing the wish on every tick
(a chip click would not stay).

*Amended 2026-11-22 (plain dialog text).* The tool shows no markdown, and the person may read the dialog on a phone, so
every relay dialog is plain text with no code quotes or fences. Names are a plain session name, else the session id.
The command is the ask's JSON, whose strings carry every line break as an escape, so no line of it reads as the
dialog's own. The manager's note sits whole on one line after a short label that names the manager ("NAME's
summary:"), so none of it reads as the plugin's or the person's. The note itself is a short plain sentence on the
command's concrete effect (what it reads, writes, sends or changes, and where), then one on its risk, with nothing on
why it was escalated. The escapes and the look-alike check stay.

*Amended 2026-11-22 (native Bash dialog).* A Bash ask is put as the engine's own permission dialog for that command,
called in the manager's session, when the ask is shown whole, its input holds no key beyond the command, its
description, a timeout and the background flag, and the command holds no character that could hide text, no blank
line, no more than 20 lines and no redaction. It is sent
the command as the ask shows it and the description "Relayed from NAME", never the asker's own description, which
that dialog would show as its own line; the manager's note is on the dialog's reason line, which the terminal dialog
does not draw. Every other ask keeps the
question form. Callboard's `tool.check` turns that call into an ask, which the engine puts to the person, and
`tool.judge` keeps auto mode's classifier off it. The person's Yes reaches the command's `tool.run`, which the engine
fires after whoever settled an ask, and callboard's hook there stops it, matched on Bash and that description so no
other run of Bash loses its background or live output: nothing runs in the manager's session, and the Yes is their
allow. Their No (or Esc) is their deny, and what they typed under "what to do instead" is its note; any other deny
after the dialog reached them writes nothing. A Yes on a command they changed first writes nothing, says so, and is
not put again: the ask goes on along its own timeline. A refusal before the dialog reached them puts the question
form in its place. The dialog is used only after a self-test, once per process at the manager's first idle tick: the
command `true`, sent the same way but allowed with no dialog, must be stopped at its run. That shows the hook is wired
in this process; the path through a dialog is the engine's documented order. A relayed command whose run was not
stopped anyway turns the dialog off until callboard restarts, says so, and puts the question form. The description is
the relay's alone: any other Bash whose description starts "Relayed from" is refused in every session, at its check
and at its run, so no dialog in the manager's session that runs a command can pass for the relay's. What tells the
relay's dialog from a look-alike the check does not know is the engine's own mark in its title, "from the callboard
plugin", which a model's call cannot set; the reason line ("Your click decides this ask only." and the manager's note,
the sentence since dropped by the 2026-12-10 amendment below) is not drawn by the terminal dialog. A description counts as the relay's when it reads as "Relayed from" after normalising, keeping
letters and digits only and folding the common look-alikes (Cyrillic, Greek and a few more letters, the digits 0 and 1,
`i` and `|`); a description in another script is no match, and the marks right-to-left text carries are dropped first.
One that holds that sentence (which also ends the question form), or a character that shows as blank or turns the text round, is refused as
well, with a text of its own. A Bash of this plugin's goes down the permission chain with its permission suggestions
emptied. Checked live on 2026-11-22 (Claude Code 2.1.330, the terminal, a scratch home, the plugin from this branch):
the relayed dialog reads "Bash command · from the callboard plugin", "Relayed from NAME", the command and "Do you want
to proceed?" with only "1. Yes" and "2. No". The manager's own Bash dialog in the same session offers "Yes", "Yes, and
always allow access to <dir> from this project", "Yes, and switch to auto mode" and "No". A Yes ran the lane's command and
a No refused it, and no rule or setting was written. The VS Code panel draws its dialog from the same permission
suggestions; it was not run. A run the hook holds comes back to the caller as the engine's error result carrying the held
text, not as `{ deny }`, so a run counts as stopped only for a `{ deny }`, or for exactly that text when proxyRun heard the run; any other error result
(a command that ran and failed, or another hook's refusal) reads as a run that was not stopped. These two are the exceptions to ADR 0004's observing `tool.check`; neither lifts a deny. The
relay needs Claude Code 2.1.330 or later.

*Amended 2026-11-22 (typed answers).* In a question's relay dialog, what the person types in place of a pick is their
answer to that question, no longer a deny with their words as the note: it reaches the asker as that question's answer,
the typed words as they are, for one question or several, and each question of a call may
be a pick or typed words. Typed words are the person's alone: a session's `prompt_answer` takes an option only, and the
engine refuses typed words from any author but the person. They are cut to 2000 bytes when written. An answer that
leaves a question out, or adds a response, is still the person's deny with what they typed as its note; a dialog that
closed with no answer is still no answer. This supersedes the clause in the 2026-11-21 amendment above that a typed
answer is the person's deny.

*Amended 2026-12-10 (the asker's description).* The relayed Bash dialog reads like the asker's own: its description is
"Relayed from NAME: " followed by the asker's own description, so the person sees what the command is for, on the
phone too, where the reason line is not drawn. This supersedes the 2026-11-22 amendment's "never the asker's own
description". The reserved prefix still leads, so the refusal of any other "Relayed from" description, the run hook's
match and the open dialog's exact match all hold as before. The asker's words are checked again at relay time: one
line, escaped, at most 120 characters (cut with "…"). They are dropped, leaving "Relayed from NAME" alone, when they
earn a description refusal (the reserved prefix, a hiding character, the question form's closing sentence), when they
hold a character other than printable ASCII and a fixed list of typographic marks that spell no name (en and em dash,
curly quotes, ellipsis, right arrow), or when, after the same folding, they hold "manager", "summary" or the manager's
plain name. The character list keeps non-Latin look-alikes, combining marks and wide glyphs off the line; the cost is
that a description in another script shows as the bare prefix. The word and name drop is a best-effort filter that
catches plain mentions of the manager. It is not a guarantee: no list on free text is complete, and an ASCII look-alike
("rnanager") or a paraphrase passes it. What attributes the words to the asker, and not to the manager, is the
"Relayed from NAME:" prefix before them and the engine's plugin mark in the dialog's title. The self-test's description becomes "Relayed from callboard
self-test", which no relayed description can equal. The reason line drops "Your click decides this ask only." and
carries the manager's note alone, labelled as its own; with no note the dialog has no reason line. The sentence stays
at the end of the question form, and a description holding it is still refused. The engine's mark in the title, "from
the callboard plugin", stays what tells the relay's dialog from a look-alike, as above. Not yet checked live: how the
engine draws an ask with no reason line, in VS Code and on the phone; how much of a long description line the phone
shows; and whether VS Code renders the description as markdown.

*Amended 2026-12-18 (shorter dialogs, the person's picks from drafts).* The question form is one line and the input:
"NAME wants to X:" and, under it, what the click decides. X is the asker's own description for a Bash ask, checked as
below ("run a command" when none is left), and for any other tool a line made from its
input ("read FILE", "search PATH for PATTERN", "use TOOL"). Under it stands a Bash command as it is written, when the
input holds no key but `command` and `description` and the command has no two blank lines in a row, which could push a
line out of sight; any other key, and any other tool, shows the whole input, so nothing
that Allow covers is out of sight but a description the checks dropped or cut. Hiding characters, a carriage return
included, are drawn as escapes, and every line break of a command is marked with "↵" at the end of its line: the VS Code
panel's default look draws a line break as a space, so without the mark a second line could read as part of a comment.
A long input (past 8 lines or 600 characters) opens with its first lines, Show full and Deny; Show full puts the whole
of it, with Allow and Deny. One past what a single dialog is trusted to show (4 KB, until now Deny only) goes on in parts, Next and Deny on
each and Allow on the last alone, each put only while the ask is still open. So Allow is never offered before the whole input was shown,
with the one exception there already was: the manager's note, whose dialog offers Allow when the input fits one dialog,
and whose button is now Show full. An ask that was cut when it was taken stays Deny only, in one dialog that ends in
"…" and gives no reason; a removed secret that left the ask whole keeps Allow, with its mark in view.
The sentences "Your click decides this ask only." and "Not shown whole, so you can only deny it." are gone. The first
closed the question form, and a description that held it was refused so that none could pass for that end. The input is
now the dialog's last text and no line of callboard's follows it, so no closing line is left to imitate and that refusal
is gone too. A command's own lines can still be worded like callboard's, a manager's summary for one; what tells them
apart is the mark at the end of every line above, which no text of callboard's holds. A part cut inside a line is marked
with "…" on both sides of the cut. Accepted: lines that are nearly blank (a `#` each) and long runs of spaces can still
spread a command out; the preview of a long one, where no note comes first, states its number of lines or characters.
Where the amendments above name Show the command, either sentence or that refusal, this one holds.

*Amended 2026-12-18 (one relay form).* The native Bash dialog is gone, on the person's decision: every relayed Bash
command is put in the question form above. This supersedes the 2026-11-22 (native Bash dialog) amendment and the 2026-12-10 one
whole. With the dialog go its self-test, the `tool.run` hook that stopped a relayed command's run, the
`tool.judge` hook, and both cases in which `tool.check` gave a verdict of its own: nothing is ever run, or asked as a
command, in the manager's session, and callboard's `tool.check` only observes.
The reserved prefix "Relayed from" goes too, with the refusal of a Bash description that held it, a look-alike of it or
a character that shows as blank or turns the text round. That refusal worked in every session, and it stood there only so
that no other dialog could pass for the relay's native one. The consequence, accepted: callboard no longer refuses any Bash
description, and one with a hiding character shows in the asker's own panel as Claude Code draws it.
In the question form the description cannot pass for callboard's own line. The line opens with the asker's name, which
callboard takes from its own records. The words after it are the description only when every character is printable
ASCII or one of a fixed list of typographic marks (en and em dash, curly quotes, ellipsis, right arrow), which leaves
out line breaks, hiding characters and letters that look like others; they are cut to 80 characters. A description
that mentions "manager", "summary" or the manager's plain name is dropped as well, a best-effort filter as before. The
command stands under that line, escaped, so a description that is merely untrue is there to be checked against it. The
note's dialog shows no command and may be allowed, so it says "run a command" and holds none of the asker's words. For
other tools a path, pattern or query on the line may hold any words, on one line after the asker's name.

*Amended 2026-12-22 (one dialog for the person).* The go dialog and the force-stop dialog are the relay's kind of dialog:
an AskUserQuestion that callboard calls in the asking session itself (`engine/dialog.ts`), no longer a `$.ui.ask`
pop-up, which callboard could not close and which stayed on screen after its limit, where a click recorded nothing.
A session has one open question for the person at a time (`mem.proxy`: a relay dialog, a go or a force stop), and the
ask hook knows each by the plugin's origin and its first question, so nothing but the person answers it. A go or a force
stop closes at its limit (15 minutes for a go, 90 seconds for a force stop) by the tick, which also closes it when a window
turns on; nothing is left to click. A question the engine closes by itself while the person is away is put again until that
limit, as the relay does. A dismissal or the person's own words in place of Yes is a decline, as in the relay; a
dialog that went to no one, or that callboard closed, ends with no answer and writes no go. A call that finds a question
open is refused with `dialog-open`, which names the open go or force stop and the time it closes. While a question is
open the session is not idle for callboard's own turns (a cue, a nudge, a check-in, a handover wait for it). The question is
raised at once, also while the asking session's turn runs and inside the running `lane_terminate` call, as probed on
2026-12-22 with an `$.agent.call` that outlived both.

*Amended 2026-12-22 (the go request waits for its answer).* In one trial each, a question was still shown on the
person's phone, after the app was restarted, while the tool call that asked it was running, and was gone once a turn had
ended under it. So `go_request` awaits its dialog, as the force stop does, and returns what became of it; the
`go.clicked` turn and its notice are gone. A plugin tool's own call has no time budget in the engine; a 15-minute wait
was probed on 2026-12-22, and so was that callboard's ask hook sees a question its own tool call asks. The cost,
accepted: the asking lead or conductor does nothing else until the answer or the 15 minutes, its lanes' asks rise past it
as they do when a session is busy, and messages wait. The manager's relayed question has no call to hold it and keeps
the gap. Not chosen: asking again after each turn that ends under an open question (more code, and each re-ask may
notify the phone); the model asking with its own AskUserQuestion, read by callboard (the agent writes the question, and
a tier could answer it); and no go dialog at all.

*Amended 2026-12-23 (relayed questions asked again, the go in the manager's chat).* The gap above is closed for the
manager: a turn of the manager's that ends under a relayed question closes it, and the next idle tick puts it again,
first in line, until it is answered or the ask closes; a click on the closed one writes nothing. The OS notification is
now one per ask or go request, taken back when that closes rather than with the dialog. The manager's chat also shows
another session's go request ([ADR 0009](0009-go-given-once.md)).

*Amended 2026-12-20 (the manager's note is the sentence).* The note's dialog is one natural sentence: "NAME wants to"
and then the manager's note, for every tool. The label ("NAME's summary:") is gone, and so is the line above it made
from the input. By the person's choice the dialog no longer says who wrote the sentence. It is still only the manager's
own note, never a lead's and never the asker's words: the asker's name, from callboard's records, is all that comes from
its side, and the note stays escaped and on one line. The manager writes it to fit, from the command itself and
never from the asker's description: a lower-case verb first, the concrete effect and where, then at most one short
sentence on the risk, with no name or label. The buttons, the view of the whole command and the dialog of an ask with
no note stay as they were. Accepted: the line above a command in view has the same form, and its words for a Bash ask
are the asker's own description, so there the command below is what to check. The filter on that description no longer
drops "summary", a word it held for the label alone. It still drops one that mentions "manager" or the manager's plain
name: a best-effort guard against a claim on callboard's own line that the manager approved or checked the command. A
claim that names no manager passes it. Where the text above names the label or the words
"run a command" in the note's dialog, or gives the filter's words, this amendment holds.

**Callboard never judges who may answer.** An ask a session cannot decide (a plan-mode exit, a malformed question, a
guard's own ask) is an ordinary ask that rises like any other; the rubric of the tier that reads it decides. What is
not an ask is what the person starts themselves, such as creating a lead or a lane and giving a go. Those are their own acts,
not requests to a tier: a tier never answers them, and none of them works while they are away.

**Unattended mode, final shape.** The behaviour is the one of a day with the person at their desk, apart from the shorter
ask times of the amendment above. Three more reads of the one flag remain. The first is in the two places that open the person's dialog, the dialog helper and the relay: while it is
on, none opens (the relay raises none and closes an open one, and `go_request` is refused at once, since its dialog would not run). The second is a subagent's dialog: it is not an
ask, so nothing times it out, and left alone it would sit on the person's screen for as long as they are away. While the
flag is on it is denied with "run it yourself", as it is when a lead is above the session, and the main session's own
ask rises to the manager and closes at 15 minutes like any other. The third is the manager's own dialog: nobody is
above it to rise to, and its turn answers every ask below it, so a 15-minute wait would stall them all. While the flag
is on it is denied at once with a message that the person is away; a flag that cannot be read closes nothing, and a
lane's ask is never closed early. Everything else is the manager's
instructions: because every blocking ask rises to the manager and the person is away, the manager closes an ask it may
not or cannot decide by replying to it at once (a deny, or an answer, with a note that the person is away and the session
must not ask them), and it never asks them. The 15-minute close stays the backstop for an ask nobody answers. There is no
separate cap, no answer-or-park mode, no return list (the ask log records every closed ask) and no tool to end the mode:
turning it off is the person's typed command.

## Consequences

- One path replaces four, and a record of a gone or changed session routes nothing. The plugin is a fraction of the
  mod's size; the mod's tests, spool and audit script are deleted.
- An unknown session is managed from its first turn. The cost is that a brand-new session that should be a lead needs
  the person's `/callboard lead` once.
- The person reaches everything through the manager. That needs the manager's account to be the one they can reach
  remotely, and the manager to be live: with none live a session's parent is the person, whose dialog is the same one
  they had before.
- The honest-mistakes model gives up today's proofs (ledger rows, nonces, presence pids). A same-uid process can write a
  go file or an answer file; the protected-paths guard keeps agents' file tools off the state folder, and a hook that
  fails leaves the dialog with the person with no deadline. The README's list of what callboard does not guard against
  says so.
- A restart of the same conversation keeps its session id, so no lead takeover exists (a session's own handover to a clear one, [ADR 0015](0015-session-handover.md), is the one exception), and [ADR 0002](0002-callboard.md)'s
  line on a lead restarting under a new session id is marked out of date there.
- Nothing crosses the switch: the plugin starts with new state, and going back to the mod finds its own state as it was.

## Open questions

**A dialog that is not an ask.** The engine's permission check reports a verdict for each dialog. With the person-only
case gone, a dialog whose verdict is not "ask" (a plan-mode exit, and possibly a prompt the engine forces) is an ordinary
ask that a lead or the manager may allow, and the manager's rubric decides it; the mod kept such prompts for the person.
Which dialogs carry a verdict other than "ask" is not confirmed from the repo. If one of them should stay the person's,
the remedy is a refusal of `allow` for that verdict, not a second path. Decide it after the switch has run on real
sessions.

**A guard's ask.** Can an eligible lead decide an ask the guard raised? The core records what raised an ask (a rule, a hook, a setting, a
plugin, an organisation ceiling, or the GitHub guard) and shows it to the tier, but it does not use it to decide who may
answer, because callboard must not judge. So today a lead can allow a pull-request call that ai-toolkit's GitHub guard
asked the person about. The alternative is that an ask raised by a guard rises only to the manager, which is a carve-out
and a second path. It stays open: the manager's rubric and rules file are the control.
