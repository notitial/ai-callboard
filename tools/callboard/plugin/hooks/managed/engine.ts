// Managed mode, the adapter over core.ts: callboard without the hooks an organization's guard skips. The briefing rides on the next prompt as its context (for
// `prompt.compose`), a compaction is booked from the compact command's own promise and from a fall in the context (for `classic.PostCompact`), and the mid-turn texts go
// into the running turn with `wait: false` (for `classic.PostToolUse`). With the switch off (`/callboard config managed on|off`, his typed step; off by default) every hook
// here passes on and the tick step does nothing, and the classic hooks run as before; with it on, they step aside.
// Trust rules held here: nothing here allows, approves or answers anything; every text it sends is one of the plugin's own, framed as such; a compaction is booked once.
import type { Sid, View } from '../core/model.ts'
import { T } from '../texts.ts'
import { briefBody } from '../engine/commands.ts'
import { log, toast } from '../engine/io.ts'
import { getUp, mem, patchUp, staleView } from '../engine/mem.ts'
import { prClaim } from '../engine/pr.ts'
import { cfgNow, getView } from '../engine/store.ts'
import { checkIn, owed } from '../engine/tick.ts'
import { say } from '../engine/tools-any.ts'
import { compacted, midNudge } from '../engine/upkeep.ts'
import { briefDue, compactDrop, sameCompaction } from './core.ts'

// Where an organization's settings live on a Mac; either one means its guard may run.
export const GUARD_FILES = ['/Library/Application Support/ClaudeCode/managed-settings.json', '/Library/Application Support/ClaudeCode/managed-mcp.json']

async function managedOn($: any): Promise<boolean> {
  return (await cfgNow($)).managed
}
const frame = (body: string): string => T['note.frame']({ body })
// The session is in a turn: its own registry row, read now.
async function busy($: any, me: Sid): Promise<boolean> {
  const v = await getView($, true)
  return v.rows !== 'unknown' && v.rows.get(me)?.status === 'busy'
}
// A text into the running turn, after the tool calls under way. It counts as the tick's one submit; it starts no turn of its own, so it is not kept among the own texts.
async function sendMid($: any, text: string): Promise<void> {
  mem.submits++
  staleView()
  await $.prompt.submit({ text, wait: false })
}

// ---- the briefing ----
// The briefing when one is due (core.ts, briefDue), recorded as sent now, with the step that puts the record back when the text carrying it does not enter.
type Claim = { frame: string; undo: () => void }
async function claimBrief($: any, command: boolean): Promise<Claim | undefined> {
  if (!(await managedOn($))) return undefined
  const before = mem.managed.brief
  const body = await briefBody($, (await $.session.id()) as Sid, await getView($))
  if (body === undefined || !briefDue(before, body, (await getUp($)).counters.lastCompactMs, command)) return undefined
  mem.managed.brief = { body, at: await $.clock.now() }
  return { frame: frame(body), undo: () => void (mem.managed.brief = before) }
}
// prompt.submit: the briefing goes as the prompt's context when it is due.
export async function briefSubmit($: any, e: any, next: any) {
  const b = await claimBrief($, e?.command !== undefined).catch(() => undefined)
  if (b === undefined) return next(e)
  try {
    const r = await next({ ...e, context: [...(Array.isArray(e.context) ? e.context : []), b.frame] })
    if (r?.drop !== undefined) b.undo()
    return r
  } catch (x) {
    b.undo()
    throw x
  }
}
// A turn of the plugin's own (a lane's cue, the note after a compaction or a handover, a notice) passes no prompt.submit hook of this plugin, so io.ts's submitOwn puts the
// briefing after its text when one is due: nothing follows the note's end line. The keepalive ping goes bare, as its rule answers only its exact text.
export async function briefOwn($: any, text: string): Promise<Claim | undefined> {
  if (text === say({ msg: 'keepalive', p: {} })) return undefined
  return claimBrief($, false).catch(() => undefined)
}

// ---- the compaction ----
// Books a compaction once (core.ts, sameCompaction), checked in the same write. own: the session's own compact request was running.
async function book($: any, now: number): Promise<{ booked: boolean; own: boolean }> {
  let r = { booked: false, own: false }
  await patchUp($, (u) => ((r = { booked: !sameCompaction(u.counters.lastCompactMs, now), own: u.req?.phase === 'compacting' }), r.booked ? compacted(u, now) : u))
  return r
}
// The compact command's own promise settled: the compaction it started is booked, unless a fall in the context booked it first.
export async function ownCompacted($: any): Promise<void> {
  try {
    if (await managedOn($)) await book($, await $.clock.now())
  } catch {}
}
// session.measure: a fall in the context is a compaction (Claude Code's own autocompact, or one whose promise has not settled). It is booked once. An autocompact in a turn
// sends the briefing at once, into that turn; between turns it goes on the next prompt, and the session's own compaction carries it on its resume note.
export async function measureDrop($: any, e: any, next: any) {
  try {
    const fill = e?.context?.tokens
    if (typeof fill === 'number' && (await managedOn($))) {
      const prev = mem.managed.fill
      mem.managed.fill = fill
      if (compactDrop(prev, fill)) await dropCompacted($)
    }
  } catch {}
  return next(e)
}
async function dropCompacted($: any): Promise<void> {
  const me = (await $.session.id()) as Sid
  const b = await book($, await $.clock.now())
  if (!b.booked) return
  await log($, me, 'compacted', 'drop')
  if (b.own || !(await busy($, me))) return
  const c = await claimBrief($, false)
  if (c !== undefined) await sendMid($, c.frame).catch(() => c.undo())
}

// ---- the mid-turn texts ----
// A tick step: while the session is in a turn, at most one owed text goes into it, in the order the PostToolUse hook adds them: the size nudge, the check-in (its keys spent
// once it entered), a PR note (given back if it did not). Between turns the tick's own steps send them, as without the switch.
export async function midTick($: any, me: Sid, v: View, now: number): Promise<void> {
  if (!(await managedOn($)) || !(await busy($, me))) return
  if ((await midNudge($, {}, (t) => sendMid($, t))) !== undefined) return
  const list = await owed($, me, v, now)
  if (list.length > 0) {
    const c = checkIn(list)
    await sendMid($, c.text)
    for (const k of c.keys) mem.spent.add(k)
    return
  }
  const pr = prClaim()
  if (pr !== undefined) await sendMid($, pr.text).catch((x) => (pr.undo(), Promise.reject(x)))
}

// ---- the switch ----
// session.start: where an organization's settings are installed and the switch is off, the person is told once per process how to turn it on.
export async function guardStart($: any, e: any, next: any) {
  try {
    if (!mem.toasted.has('guard') && !(await managedOn($)) && (await Promise.all(GUARD_FILES.map((p) => Promise.resolve($.fs.exists(p)).catch(() => false)))).some((x) => x === true)) {
      mem.toasted.add('guard')
      toast($, T['toast.guard']({}))
    }
  } catch {}
  return next(e)
}
