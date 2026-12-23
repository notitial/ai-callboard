// The ask and go tools: prompt_list, prompt_answer, go_request, go_status, and what the tick and the relay share of the open asks.
// Trust rules held here: an answer's author is the caller's own session id (or the person on his click), never a name in the input; eligibility is checked again at the write and the first
// writer wins; a go is reported only while the protected-paths guard is in place; go_request opens a dialog only in a session no lead is above and waits for it; only the person's click, on it or on the
// manager's copy of it, writes a go, always in the asker's own words.
import type { Ask, Decision, Owner, Sid, View } from '../core/model.ts'
import { capability, chain, isOff, nameOf, refusal } from '../core/model.ts'
import type { Open } from '../core/asks.ts'
import { capBytes, decide, noteOf, stage } from '../core/asks.ts'
import type { GoAsk } from '../core/go.ts'
import { GO_DIALOG_MS, GO_HOURS, goAsker, goTextOk, yesTo } from '../core/go.ts'
import type { RefuseCode } from '../core/msg.ts'
import { WINDOW_MIN_MS, parseSpan } from '../core/unattended.ts'
import { T } from '../texts.ts'
import { goDialog, promptList, stamp } from '../ui.ts'
import { busyRefusal, personDialog } from './dialog.ts'
import { awayNow, newId, windowNow } from './io.ts'
import { mem } from './mem.ts'
import { askState, getView, goReplied, goesCovering, guardOk, logAsk, offFile, readAsk, readAskLog, readAsks, readGoReply, readRules, rmGoAsk, writeAnswer, writeGo, writeGoAsk, writeUp } from './store.ts'
import { deny, isSub, say } from './tools-any.ts'

const ASKS_MS = 10_000
const NOTE_MAX = 300
const TYPED_MAX = 2000

// The open asks as this process reads them, kept 10 s unless `fresh`: each with its stage now. A session eligible for an ask with no mark of its own writes a `told` mark once, so it
// stays eligible while it is above the asker.
export async function openAsks($: any, me: Sid, v: View, now: number, fresh = false): Promise<NonNullable<typeof mem.asks>> {
  if (!fresh && mem.asks !== undefined && now - mem.asks.at < ASKS_MS) return mem.asks
  const { asks, ups, answered } = await readAsks($)
  const away = await awayNow($)
  const open: { ask: Ask; st: Open }[] = []
  for (const ask of asks) {
    const st = answered.has(ask.id) ? undefined : stage({ ask, now, ups: ups.get(ask.id) ?? [], v, away })
    if (st?.open !== true) continue
    open.push({ ask, st })
    if (!st.eligible.includes(me) || isOff(v, me) || mem.told.has(ask.id) || (ups.get(ask.id) ?? []).some((u) => u.by === me)) continue
    if (mem.told.size > 500) mem.told.clear()
    mem.told.add(ask.id)
    if (await writeUp($, ask.id, me, 'told', now)) await logAsk($, { ev: 'told', ask: ask.id, asker: ask.asker, by: me })
  }
  const rows = (await readAskLog($, Math.max(mem.since, now - 3_600_000))) ?? mem.asks?.log ?? []
  return (mem.asks = { at: now, open, log: rows })
}

// The question as the ask file keeps it, in the shape decide reads a live input in.
const liveOf = (a: Ask): unknown => {
  const qs = a.questions ?? (a.question === undefined ? undefined : [a.question])
  return qs === undefined ? undefined : { questions: qs.map((q) => ({ header: q.header, question: q.question, options: q.options })) }
}

// One answer, from a session or the person: the ask is read and staged again, the answer is checked with decide, and it is written exclusively.
export async function answerAsk($: any, v: View, id: string, a: { decision: 'allow' | 'deny' | 'answer'; note?: string; option?: number; picks?: (number | string)[] }, by: Owner): Promise<Decision> {
  const no = (code: RefuseCode, detail?: string): Decision => refusal('refuse', code, { tool: 'prompt_answer', target: id, ...(detail === undefined ? {} : { detail }) })
  const ask = await readAsk($, id)
  if (ask === undefined) return no('no-such-ask')
  const { ups, answered } = await askState($, id)
  const now = await $.clock.now()
  const st = answered ? undefined : stage({ ask, now, ups, v, away: await awayNow($) })
  if (st?.open !== true) return no('ask-closed')
  const answer = { ask: id, by, decision: a.decision, at: now, ...(a.note === undefined ? {} : { note: capBytes(a.note, NOTE_MAX).text }), ...(a.option === undefined ? {} : { option: a.option }), ...(a.picks === undefined ? {} : { picks: a.picks.map((p) => (typeof p === 'string' ? capBytes(p, TYPED_MAX).text : p)) }) }
  const d = decide(answer, ask, st, v, liveOf(ask))
  if (d.act === 'ignore') return d
  if (!(await guardOk($))) return no('no-guard')
  const w = await writeAnswer($, answer)
  return w === 'ok' ? { act: 'ok', msg: d.act === 'allow' ? 'ask.allowed' : d.act === 'deny' ? 'ask.denied' : 'ask.answered', p: { ask: id } } : w === 'exists' ? no('ask-closed') : no('not-saved', 'answer')
}

// The caller of an ask tool: a main agent that is on, or the refusal.
async function caller($: any, e: any, tool: string): Promise<{ me: Sid; v: View } | Decision> {
  const me = (await $.session.id()) as Sid
  const v = await getView($)
  return isSub(e) ? refusal('refuse', 'bad-input', { tool, detail: 'subagent' }) : isOff(v, me) ? refusal('refuse', 'is-off', { tool }) : { me, v }
}
const isCaller = (c: { me: Sid; v: View } | Decision): c is { me: Sid; v: View } => 'me' in c

export async function promptListCall($: any, e: any, _next: any) {
  const c = await caller($, e, 'prompt_list')
  if (!isCaller(c)) return deny(c)
  if (await offFile($)) return deny(refusal('refuse', 'is-off', { tool: 'prompt_list' }))
  const cap = capability(c.v, c.me)
  if (cap === 'none') return deny(refusal('refuse', 'no-capability', { tool: 'prompt_list' }))
  const now = await $.clock.now()
  const mine = (await openAsks($, c.me, c.v, now, true)).open.filter((o) => o.st.eligible.includes(c.me))
  const views = mine.map(({ ask }) => ({ ask, asker: nameOf(c.v, ask.asker), ageMin: Math.floor((now - ask.t0) / 60_000) }))
  return { result: promptList(cap === 'manager' ? await readRules($) : undefined, views) }
}

export async function promptAnswerCall($: any, e: any, _next: any) {
  const c = await caller($, e, 'prompt_answer')
  if (!isCaller(c)) return deny(c)
  if (await offFile($)) return deny(refusal('refuse', 'is-off', { tool: 'prompt_answer' }))
  const no = (code: RefuseCode, detail?: string) => deny(refusal('refuse', code, { tool: 'prompt_answer', ...(typeof e.id === 'string' ? { target: e.id.slice(0, 32) } : {}), ...(detail === undefined ? {} : { detail }) }))
  const v = await getView($, true)
  if (capability(v, c.me) === 'none') return no('no-capability')
  const id = typeof e.id === 'string' ? e.id : ''
  if (e.decision === 'escalate') {
    const ask = await readAsk($, id)
    const { ups, answered } = await askState($, id)
    const now = await $.clock.now()
    const st = ask === undefined || answered ? undefined : stage({ ask, now, ups, v, away: await awayNow($) })
    if (ask === undefined) return no('no-such-ask')
    if (st?.open !== true) return no('ask-closed')
    if (!st.eligible.includes(c.me)) return no('not-eligible')
    if (!(await writeUp($, id, c.me, 'escalated', now, c.me === v.manager ? noteOf(e.note) : undefined))) return no('not-saved', 'escalate')
    await logAsk($, { ev: 'escalated', ask: id, asker: ask.asker, by: c.me })
    const up = chain(v, ask.asker)
    const next = up.up[up.up.indexOf(c.me) + 1]
    return { result: say({ msg: 'ask.escalated', p: { ask: id, to: next === undefined ? up.top : nameOf(v, next) } }) }
  }
  if (e.decision !== 'allow' && e.decision !== 'deny' && e.decision !== 'answer') return no('bad-input', 'decision')
  const r = await answerAsk($, v, id, { decision: e.decision, ...(typeof e.note === 'string' ? { note: e.note } : {}), ...(Number.isInteger(e.option) ? { option: e.option } : {}) }, c.me)
  return r.act === 'ok' ? { result: say(r) } : deny(r)
}

const GO_MS = GO_HOURS * 3_600_000
// A text that opens with "until" would read as the go's end in the dialog ("GO: until 15:00: ...") while the go lasts the default.
const UNTIL_RE = /^[\s\p{P}\p{S}]*(?:go(?![a-z])[\s\p{P}\p{S}]*)*until(?![a-z])/iu
// The request as the manager's chat shows it too: written only while a manager other than the asker is live, the window reads off and this session can ask now.
async function shareGo($: any, me: Sid, q: Omit<GoAsk, 'id' | 'asker'>): Promise<GoAsk | undefined> {
  const m = (await getView($, true)).manager
  if (mem.proxy !== undefined || m === null || m === 'unknown' || m === me || (await windowNow($, true)).state !== 'off') return undefined
  const sent = { id: newId(), asker: me, ...q }
  return (await writeGoAsk($, sent)) ? sent : undefined
}
// The call asks the person and returns once the dialog closes: a question no running call holds is not restored on their phone. Only their click writes a go; an interrupted call closes it.
// The manager's copy answers through a file that must repeat the request, and the go is made from this call's own text. Their No in either chat stands.
export async function goRequestCall($: any, e: any, next: any) {
  const c = await caller($, e, 'go_request')
  if (!isCaller(c)) return deny(c)
  const up = goAsker(c.v, c.me)
  if (up !== undefined) return deny(refusal('refuse', 'go-ask-parent', { tool: 'go_request', target: nameOf(c.v, up) }))
  const no = (code: RefuseCode, detail?: string) => deny(refusal('refuse', code, { tool: 'go_request', ...(detail === undefined ? {} : { detail }) }))
  if (!goTextOk(e.text)) return no('go-bad-text')
  if (UNTIL_RE.test(e.text)) return no('bad-input', 'go-until-text')
  const now = await $.clock.now()
  const span = e.until === undefined ? undefined : parseSpan(typeof e.until === 'string' ? e.until : '', now, WINDOW_MIN_MS, GO_MS)
  if (span !== undefined && span.op !== 'on') return no('bad-input', 'go-until')
  const text: string = e.text
  const until = span !== undefined && span.end < now + GO_MS ? span.end : undefined
  const far = await shareGo($, c.me, { text, ...(until === undefined ? {} : { until }), ends: now + GO_DIALOG_MS })
  const r = await personDialog($, 'go', goDialog(text, until), GO_DIALOG_MS, next.signal, far && (async () => !(await goReplied($, far.id))))
  const said = far === undefined ? undefined : await readGoReply($, far.id)
  if (far !== undefined) await rmGoAsk($, far.id)
  if ('no' in r && r.no === 'unattended') return no('unattended')
  if ('no' in r && r.no === 'busy') return deny(busyRefusal('go_request'))
  const picked = 'no' in r ? (r.no === 'declined' ? false : undefined) : r.label === T['dialog.yes']({})
  const refused = picked === false || (said !== undefined && said.id === far?.id && !said.yes)
  const agreed = picked === true || (said !== undefined && far !== undefined && yesTo(said, far) && (await guardOk($)))
  const outcome = next.signal?.aborted ? 'closed' : refused ? 'declined' : !agreed ? 'closed' : (await writeGo($, { id: newId(), giver: c.me, text, end: until ?? now + GO_MS })) ? 'given' : 'unsaved'
  return { result: say({ msg: 'go.answered', p: { outcome } }) }
}

export async function goStatusCall($: any, e: any, _next: any) {
  if (isSub(e)) return deny(refusal('refuse', 'bad-input', { tool: 'go_status', detail: 'subagent' }))
  const me = (await $.session.id()) as Sid
  if (!(await guardOk($))) return { result: say({ msg: 'go.noGuard', p: {} }) }
  const v = await getView($, true)
  const mine = await goesCovering($, v, me, await $.clock.now())
  return { result: say(mine.length === 0 ? { msg: 'go.none', p: {} } : { msg: 'go.status', p: { covers: mine.map((g) => ({ giver: nameOf(v, g.giver), text: g.text, end: stamp(g.end) })) } }) }
}
