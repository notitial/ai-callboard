// Managed mode, the adapter over core.ts: callboard without the hooks an organization's guard skips. The briefing rides on the next prompt as its context (for
// `prompt.compose`), a compaction is booked from the compact command's own promise and from a fall in the context (for `classic.PostCompact`), and the mid-turn texts go
// into the running turn with `wait: false` (for `classic.PostToolUse`). With the switch off (`/callboard config managed on|off`, his typed step; off by default) every hook
// here passes on and the tick step does nothing, and the classic hooks run as before; with it on, they step aside.
// Trust rules held here: nothing here allows, approves or answers anything; every text it sends is one of the plugin's own, framed as such; a compaction is booked once.
import type { Sid, View } from '../core/model.ts'
import { T } from '../texts.ts'
import { briefBody } from '../engine/commands.ts'
import { log, toast } from '../engine/io.ts'
import { getUp, mem, staleView } from '../engine/mem.ts'
import { prClaim } from '../engine/pr.ts'
import { cfgNow, getView } from '../engine/store.ts'
import { checkIn, owed } from '../engine/tick.ts'
import { compactDone, midNudge } from '../engine/upkeep.ts'
import { briefDue, compactDrop } from './core.ts'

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
// prompt.submit: the briefing goes as the prompt's context when it is due. It is recorded before `next`, so a text of this file's (the briefing itself) carries no second
// copy, and put back when the prompt does not enter.
export async function briefSubmit($: any, e: any, next: any) {
  const before = mem.managed.brief
  let ctx: string | undefined
  try {
    if (await managedOn($)) {
      const me = (await $.session.id()) as Sid
      const body = await briefBody($, me, await getView($))
      if (body !== undefined && briefDue(before, body, (await getUp($)).counters.lastCompactMs, e?.command !== undefined)) {
        mem.managed.brief = { body, at: await $.clock.now() }
        ctx = frame(body)
      }
    }
  } catch {}
  if (ctx === undefined) return next(e)
  try {
    const r = await next({ ...e, context: [...(Array.isArray(e.context) ? e.context : []), ctx] })
    if (r?.drop !== undefined) mem.managed.brief = before
    return r
  } catch (x) {
    mem.managed.brief = before
    throw x
  }
}

// ---- the compaction ----
// The compact command's own promise settled: the compaction it started is booked, unless a fall in the context booked it first (the request is no longer compacting). The
// fill is forgotten, so the reading after it is not taken for a second fall.
export async function ownCompacted($: any): Promise<void> {
  try {
    if (!(await managedOn($)) || (await getUp($)).req?.phase !== 'compacting') return
    mem.managed.fill = undefined
    await compactDone($, await $.clock.now())
  } catch {}
}
// session.measure: a fall in the context is a compaction (Claude Code's own autocompact, or one whose promise has not settled). It is booked; a session in a turn gets its
// briefing at once, into that turn, and one between turns on its next prompt.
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
  const now = await $.clock.now()
  const me = (await $.session.id()) as Sid
  await compactDone($, now)
  await log($, me, 'compacted', 'drop')
  if (!(await busy($, me))) return
  const before = mem.managed.brief
  const body = await briefBody($, me, await getView($))
  if (body === undefined || !briefDue(before, body, now, false)) return
  mem.managed.brief = { body, at: now }
  await sendMid($, frame(body)).catch(() => void (mem.managed.brief = before))
}

// ---- the mid-turn texts ----
// A tick step: while the session is in a turn, at most one owed text goes into it, in the order the PostToolUse hook adds them: the size nudge, the check-in (its keys spent
// once it entered), a PR note (given back if it did not). Between turns the tick's own steps send them, as without the switch.
export async function midTick($: any, me: Sid, v: View, now: number): Promise<void> {
  if (!(await managedOn($)) || !(await busy($, me))) return
  const nudge = await midNudge($, {})
  if (nudge !== undefined) return sendMid($, nudge)
  const o = await owed($, me, v, now)
  if (o.list.length > 0) {
    const c = checkIn(o)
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
