---
description: "Update callboard: fast-forward the live checkout, show what came in, re-apply the Claude Code patch if needed, then run /setup-callboard. With nothing to pull it only does the patch. Typing it is your go for the pull and the patch."
disable-model-invocation: true
---

# /update-callboard

Callboard loads from the live checkout ([ADR 0003](../../../docs/adr/0003-symlinked-install.md)), so an update is a
fast-forward, the patch of the Claude Code extension when it is out of date, and `/setup-callboard`. This skill does
all three and shows what changed in between. With nothing to pull it does only the patch, since Claude Code updates on
its own and each of its updates starts unpatched. It changes nothing when a check fails. The person's typed `/update-callboard`
is the go for the pull and for the patch: it asks nothing in between, and shows what comes in before it pulls.

Git calls go through the git MCP tools with `path` set to this checkout (the folder three levels above this skill).
The pull is `git_pull` with `fastForwardOnly: true` and no branch or remote, the one form
`hooks/protected-paths-guard.sh` lets through. It is the only change this skill makes to the checkout, and an
exception to `/setup-callboard`'s rule never to pull there.

## Steps

1. **Note the old version.** `git_tag` list, then the highest plain version tag (`vX.Y.Z`) that `HEAD` contains: for
   each candidate from the highest down, `git_log` with `branch: "HEAD..<tag>"` and `maxCount: 1` must be empty (a
   fetch can bring newer tags that `HEAD` does not have yet). None qualifies: no old tag. Then `git_log` with
   `maxCount: 1`: the old `HEAD` sha.
2. **Check.** `git_remote` with `mode: "get-url"` and `name: "origin"` must give `https://github.com/notitial/ai-callboard.git`, else stop. `git_status`:
   the first line must be `## main...origin/main`, with ` [behind N]` allowed after it (the branch is `main` and
   tracks `origin/main`, which is what the pull follows; an earlier fetch leaves it behind, but never `[ahead`), with
   no change or untracked file under it. `git_fetch` with `tags: true`, then `git_log`
   of `origin/main..HEAD` (the `branch` parameter takes the range): it must be empty, since a local commit means a
   fast-forward is impossible. `git_log` of `HEAD..origin/main` is what the pull brings: if it is empty too, say
   "ai-callboard is already up to date.", skip steps 3 to 5 and 7, do step 6 and close with a nothing-pulled closing
   below. Any other failure ends the skill with the refusal below.
3. **Show what comes in, then pull.** `git_log` of `HEAD..origin/main` with `oneline: true` and `maxCount: 20`, then
   `git_diff` with `stat: true`, `source: "HEAD"`, `target: "origin/main"`. Say which commit `origin/main` is (the full
   sha) and that the full diff is one command away
   (`git -C <checkout> --no-pager -c core.hooksPath=/dev/null -c core.fsmonitor=false log -p --no-textconv --no-ext-diff HEAD..origin/main`,
   the hardened form from docs/setup.md, By hand, with `HEAD..origin/main` as the range).
   A change under `tools/callboard/` or `rules/` reaches every session, so say whether the stat has such a path, then
   go straight on: the typed `/update-callboard` is the go, and the by-hand route stays for a commit to read in full first.
4. **Pull:** `git_pull` as above. If it fails, the refusal below. Then `git_log` with `maxCount: 1`: the new `HEAD`
   must be the sha named in step 3. If it is not (the pull fetched again and found a newer commit), stop here: do not
   run `/setup-callboard` or the patch, which would follow the pulled skill text and scripts. List the extra commits (`git_log` of
   `<sha from step 3>..HEAD`, `oneline: true`) and end with the unseen closing below (`<new>` found as in step 5).
5. **Show what changed.** The new version: the highest plain version tag `HEAD` contains, found as in step 1. Then
   `git_diff` with `nameOnly: true`, `source: "<old sha>"`, `target: "HEAD"`: note whether any path starts with
   `tools/callboard/` or `rules/`. Print one line now, `Pulled ai-callboard <old> -> <new>.`, because `/setup-callboard`
   can end with a VS Code quit for the person, which ends this session before anything after it.
6. **Apply the patch,** before setup, so a session that ends on setup's VS Code quit has already patched. Do steps 1 to 3
   of `/patch-vs-claude` ([its text](../patch-vs-claude/SKILL.md): the Skill tool cannot call that skill, so run its
   script as it describes and do not copy its logic here): its check, then `--update` for `outdated` or `--apply` for
   `unpatched-patchable`; `patched` with no `warning:` line needs nothing, and no Claude Code extension folder means skip.
   Say what changed, as its step 3 lists it (the version, the files, their backups and the marker, each `warning:`
   line), and that each VS Code window needs Developer: Reload Window. A refusal changed nothing: say its message.
   `anchors-missing`, `leftovers`, a `warning:` line that remains, a refusal or a result you cannot explain: repair
   nothing and undo nothing; the closing lists `run /patch-vs-claude`, whose own steps diagnose, ask and repair (after a
   pull, `/setup-callboard` shows the patch row open too).
7. **Run `/setup-callboard`** with the Skill tool, only after a pull. It checks the machine in one pass, shows its status table, and ends
   its turn only where the person must act, with no question between its checks.
8. **Close.** Your last message is only the closing below, nothing after it. With nothing pulled, pick it by
   how step 6 ended. Otherwise pick it by how `/setup-callboard` ended: the stopped one whenever it stopped early or
   failed, the others only when it finished.

## The closing

The last message is one to three lines and no more. Nothing follows it, not a summary and not an offer.

With nothing pulled, there are three closings. When step 6 found the patch whole and changed nothing (with no Claude Code
extension folder, the second half reads `and there is no Claude Code extension to patch`):

```
ai-callboard <old> is already up to date, and Claude Code <its version> is already patched.
```

When step 6 put the patch in whole:

```
ai-callboard <old> is already up to date. Patched Claude Code <its version>.
Last step: reload each VS Code window.
```

When step 6 left something to `/patch-vs-claude`, with `, then reload each VS Code window` before the last full stop when
it also changed the patch:

```
ai-callboard <old> is already up to date, but the Claude Code patch is not whole: <what the script said, in a few words>.
Last step: run /patch-vs-claude.
```

After a pull, read `/setup-callboard`'s status table and the commands it listed after it. A row that is not ok (the patch row reads
`patched` once step 6 put it in whole), or a command it showed the person that they have not run (a settings entry,
`/patch-vs-claude`, the usage watcher's `--apply`, a link, a `touch`, the VS Code quit), is something left. So is a
reload: step 5 found a path under `tools/callboard/` or `rules/`, or step 6 changed the patch.

If `/setup-callboard` finished and nothing is left for the person:

```
Updated ai-callboard <old> -> <new>. Setup done.
```

If something is left, list it in the second line, only what applies and in this order: each open item `/setup-callboard`
showed, named in a few words (for example `run /patch-vs-claude`, `run the usage watcher --apply shown above`, `copy
the settings entry shown above`), then `reload each VS Code window and restart your sessions` (when step 5 found a path
under `tools/callboard/` or `rules/`, or step 6 changed the patch; a patch applied in step 6 is never listed itself):

```
Updated ai-callboard <old> -> <new>.
Last step: <the actions, joined with "then">.
```

If `/setup-callboard` stopped before it finished (the origin, branch or checkout path check failed), the checkout has already moved, so say that and not "done":

```
Pulled ai-callboard <old> -> <new>, but /setup-callboard did not finish: <reason>.
Fix that, then run /setup-callboard.
```

If step 4 found commits that were not shown (nothing else runs after it):

```
Pulled ai-callboard <old> -> <new>, but <N> commits came in that you did not see: <their titles>.
Read them, then run /setup-callboard.
```

A version with no tag is its short sha (the first 7 characters), also when `HEAD` is ahead of its last tag: write
`<tag> (<sha>)` then. A refusal (step 2 or 4) is one line saying what blocked it and one line saying
what to do, for example `Not updated: the checkout has uncommitted changes.` and `Commit or stash them, then run
/update-callboard again.` A refusal and the stopped closing never end on a success line.
