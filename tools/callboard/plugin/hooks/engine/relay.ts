// The relay: by day, an ask that has reached the person, and another session's go request, is put to them in the manager's session as an AskUserQuestion that callboard calls there itself (`$.agent.call`), one at a
// time, raised only while the manager is idle: the asker's own questions, or for a tool ask one or more questions of callboard's that show
// the call (relayDialogs). The dialog is the engine's own, and its abort signal
// is the plugin's handle on it: each tick first closes the open one once its ask or request is closed elsewhere or a window is not off; a turn's end closes it too, and it is put again.
// A go request is no ask: no tool sees it, and the pick here is written back for the asker, which alone records a go (engine/tools-ask.ts). Trust rules held here: the answer is the person's pick or typed words
// in that dialog, written as theirs by answerAsk after the ask is read again (a pick on a closed ask writes nothing and says so); only a dialog the ask hook saw go to the person
// is theirs, so a result or a refusal that came before it writes nothing, and a dismissal after it is their deny; a dialog that was cut or closed by itself writes nothing and is
// put again; nothing is raised unless the window reads off; the dialogs and the OS notification name the asker by a plain name or its id, and the notification names the tool, never the command.
import type { GoAsk } from '../core/go.ts'
import type { Ask, Question, Sid, View } from '../core/model.ts'
import { PERSON, keysNamed, nameOf } from '../core/model.ts'
import { QUESTION_TOOL } from '../core/asks.ts'
import { T } from '../texts.ts'
import { goDialog, mirrorOf, relayDialogs } from '../ui.ts'
import type { Chosen, Relay } from './dialog.ts'
import { pick, put } from './dialog.ts'
import { log, notify, toast, unnotify, windowNow } from './io.ts'
import { mem } from './mem.ts'
import { askOpen, askState, getView, guardOk, offFile, openGoAsk, openGoAsks, writeGoReply } from './store.ts'
import { answerAsk, openAsks } from './tools-ask.ts'
import { idle } from './upkeep.ts'

type Answer = { decision: 'allow' | 'deny' | 'answer'; note?: string; picks?: (number | string)[] }

// Allow and Deny decide; a dismissal is a deny, and his note a deny that carries it; Leave it, or nothing, writes nothing.
const answerOf = (r: Chosen): Answer | undefined =>
  r === undefined ? undefined : r === 'dismissed' ? { decision: 'deny' } : 'note' in r ? { decision: 'deny', note: r.note } : r.label === T['dialog.allow']({}) ? { decision: 'allow' } : r.label === T['dialog.deny']({}) ? { decision: 'deny' } : undefined

// A tool ask: its dialogs in order (relayDialogs), each put only after Show full or Next on the one
// before it and while the ask is still open. Any other answer, at any of them, decides.
async function relayCall($: any, p: Relay, ask: Ask, name: string, note: string | undefined, by: string | undefined): Promise<Answer | undefined> {
  for (const spec of relayDialogs(name, ask, by, note)) {
    const r = await pick($, p, spec)
    if (typeof r !== 'object' || !('label' in r) || (r.label !== T['dialog.show']({}) && r.label !== T['dialog.next']({}))) return answerOf(r)
    if (!(await askOpen($, ask.id))) return undefined
  }
  return undefined
}
// A question, or a call of several: the asker's own questions in one dialog, his answer to each (a pick or his own words) sent together. A question not shown whole gets one dialog with Deny alone.
async function relayQuestions($: any, p: Relay, ask: Ask, name: string, qs: readonly Question[]): Promise<Answer | undefined> {
  const sent = mirrorOf(name, qs)
  if (sent === undefined || ask.cut) return answerOf(await pick($, p, relayDialogs(name, { ...ask, cut: true })[0]!))
  const r = await put($, p, sent)
  return r === undefined || r === 'dismissed' || 'note' in r ? answerOf(r) : { decision: 'answer', picks: r.picks }
}

// Names as the person reads them, in plain text: a plain session name, else the session id.
const plain = (s: string): string | undefined => (/^[A-Za-z0-9_-]{1,40}$/.test(s) ? s : undefined)
const named = (v: View, s: Sid): string => plain(nameOf(v, s)) ?? s
// The asker of a go, which no panel identifies in the manager's chat: a name another session holds too, or the manager's, gets the folder and the start of the id beside it.
function goAskerName(v: View, s: Sid): string {
  const name = named(v, s)
  if (keysNamed(v, name).length <= 1 && name !== v.managerName) return name
  const row = v.rows === 'unknown' ? undefined : v.rows.get(s)
  const folder = plain((v.table[s]?.folder ?? row?.folder ?? '').split('/').at(-1)!)
  return `${name} (${folder === undefined ? '' : `${folder}, `}${s.slice(0, 8)})`
}

// One OS notification for an ask or a go request, however often its dialog is put, withdrawn once it no longer waits.
function tell($: any, id: string, still: () => Promise<boolean>, text: string): void {
  if (mem.notified.has(id)) return
  mem.notified.set(id, still)
  notify($, id, text)
}
async function withdraw($: any): Promise<void> {
  for (const [id, still] of [...mem.notified]) if (!(await still()) && mem.notified.delete(id)) unnotify($, id)
}
// A go request still waits while its file does and its asker lives: an asker that is gone would never record the answer.
async function goWaits($: any, q: GoAsk): Promise<boolean> {
  const rows = (await getView($)).rows
  return (rows === 'unknown' || rows.has(q.asker)) && (await openGoAsk($, q.id)) !== undefined
}
// The manager's copy may stay up: this session is still the manager, and no window came on (read now, not from the cache).
async function goDialogStays($: any, me: Sid, q: GoAsk): Promise<boolean> {
  return (await getView($)).manager === me && (await windowNow($, true)).state === 'off' && (await goWaits($, q))
}
// A dialog that gave no answer: cut (its ask or request closed, a window came on, a turn ended under it) or closed by itself while he was idle, it is offered again. Never shown to him: not
// offered again, and logged.
async function unanswered($: any, me: Sid, p: Relay): Promise<void> {
  if (p.ctrl.signal.aborted || p.idle) mem.relayed.delete(p.id)
  else if (!p.shown) await log($, me, 'relay-refused', p.id)
}

// Another session's go request: the question its asker shows, behind the asker's name, in words no relayed question can open with. The pick goes back with all that was shown. No is the first
// option, so a key meant for the question this one replaced declines.
async function goRun($: any, me: Sid, q: GoAsk, name: string): Promise<void> {
  const p: Relay = { id: q.id, kind: 'relay', ctrl: new AbortController(), shown: false, ends: q.ends, still: () => goDialogStays($, me, q) }
  mem.proxy = p
  try {
    const d = goDialog(q.text, q.until)
    const r = await pick($, p, { ...d, question: T['dialog.go.relayed']({ asker: name, question: d.question }), options: [...d.options].reverse() })
    if (r === undefined) return await unanswered($, me, p)
    if (!(await guardOk($))) {
      mem.relayed.delete(q.id)
      return toast($, T['toast.noGuard']({}))
    }
    const yes = r !== 'dismissed' && 'label' in r && r.label === T['dialog.yes']({})
    if (!(await goWaits($, q)) ||(await writeGoReply($, { ...q, yes, at: await $.clock.now() })) !== 'ok') toast($, T['toast.askClosed']({}))
  } catch {
    await log($, me, 'relay-error', q.id)
  } finally {
    if (mem.proxy === p) mem.proxy = undefined
    await withdraw($)
  }
}

// The dialog waits as long as the ask lives: its close is the tick's.
async function relayRun($: any, me: Sid, ask: Ask, v: View): Promise<void> {
  const p: Relay = { id: ask.id, kind: 'relay', ctrl: new AbortController(), shown: false, still: () => askOpen($, ask.id) }
  mem.proxy = p
  try {
    const name = named(v, ask.asker)
    tell($, ask.id, p.still!, T['notify.relay']({ name, tool: ask.tool }))
    const qs = ask.questions ?? (ask.question === undefined ? undefined : [ask.question])
    // The note the person reads is the manager's own, never a lead's: an escalate of the manager's with no note shows the command.
    const note = qs === undefined ? (await askState($, ask.id)).ups.find((u) => u.kind === 'escalated' && u.by === v.manager)?.note : undefined
    const a = await (qs === undefined ? relayCall($, p, ask, name, note, plain(nameOf(v, me))) : relayQuestions($, p, ask, name, qs))
    if (a === undefined) return await unanswered($, me, p)
    const out = await answerAsk($, await getView($, true), ask.id, a, PERSON)
    if (out.act === 'ok') return
    const bare = out.msg === 'refuse.no-guard'
    if (bare) mem.relayed.delete(ask.id)
    toast($, T[bare ? 'toast.noGuard' : 'toast.askClosed']({}))
  } catch {
    await log($, me, 'relay-error', ask.id)
  } finally {
    if (mem.proxy === p) mem.proxy = undefined
    await withdraw($)
  }
}

export async function relayTick($: any, me: Sid, v: View, now: number): Promise<void> {
  // The close comes first, before every gate, so it runs while the session is busy too, and for any dialog in it.
  const p = mem.proxy
  if (p !== undefined && !p.ctrl.signal.aborted && ((await windowNow($)).state !== 'off' || (p.ends !== undefined && now >= p.ends) || (p.still !== undefined && !(await p.still())))) p.ctrl.abort()
  await withdraw($)
  if (v.manager !== me || (await offFile($)) || !(await guardOk($))) return
  // Other live sessions' go requests, none while a window is on: each is told to the person as it arrives, and its dialog goes before the asks.
  let gos = (await openGoAsks($)).filter((q) => q.asker !== me && v.rows !== 'unknown' && v.rows.has(q.asker))
  if (gos.length > 0 && (await windowNow($, true)).state !== 'off') gos = []
  for (const q of gos) tell($, q.id, () => goWaits($, q), T['notify.go']({ name: goAskerName(v, q.asker) }))
  if (mem.proxy !== undefined || !(await idle($, me))) return
  // The one a turn's end cut comes back first, so a question is not swapped for another under the person.
  const front = <X extends { id: string }>(l: X[]): X[] => [...l].sort((a, b) => Number(b.id === mem.front) - Number(a.id === mem.front))
  let go = front(gos.filter((q) => !mem.relayed.has(q.id)))[0]
  let hit: { ask: Ask } | undefined
  if (go === undefined || go.id !== mem.front) {
    const asks = (await openAsks($, me, v, now)).open.filter((o) => o.st.relay && o.ask.asker !== me && !mem.relayed.has(o.ask.id) && (o.ask.tool !== QUESTION_TOOL || o.ask.question !== undefined || o.ask.questions !== undefined))
    for (const o of front(asks.map((a) => ({ id: a.ask.id, ask: a.ask })))) if (await askOpen($, o.id)) {
      hit = o
      break
    }
    if (hit !== undefined && (go === undefined || hit.ask.id === mem.front)) go = undefined
    else hit = undefined
  }
  // The slot is read last, with no wait before goRun or relayRun takes it: a go or a force stop opened while this tick read the asks is not overwritten.
  const id = go?.id ?? hit?.ask.id
  if (id === undefined || (await windowNow($, true)).state !== 'off' || mem.proxy !== undefined) return
  if (mem.relayed.size > 500) mem.relayed.clear()
  mem.relayed.add(id)
  mem.front = id
  void (go === undefined ? relayRun($, me, hit!.ask, v) : goRun($, me, go, goAskerName(v, go.asker)))
}
