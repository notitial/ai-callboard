// The relay: by day, an ask that has reached the person is put to them in the manager's session as an AskUserQuestion that callboard calls there itself (`$.agent.call`), one at a
// time, raised only while the manager is idle: the asker's own questions, or for a tool ask one or more questions of callboard's that show
// the call (relayDialogs). The dialog is the engine's own, and its abort signal
// is the plugin's handle on it: each tick first closes the open one once its ask is closed elsewhere or a window is not off. Trust rules held here: the answer is the person's pick or typed words
// in that dialog, written as theirs by answerAsk after the ask is read again (a pick on a closed ask writes nothing and says so); only a dialog the ask hook saw go to the person
// is theirs, so a result or a refusal that came before it writes nothing, and a dismissal after it is their deny; a dialog that was cut or closed by itself writes nothing and is
// put again; nothing is raised unless the window reads off; the dialogs and the OS notification name the asker by a plain name or its id, and the notification names the tool, never the command.
import type { Ask, Question, Sid, View } from '../core/model.ts'
import { PERSON, nameOf } from '../core/model.ts'
import { QUESTION_TOOL } from '../core/asks.ts'
import { T } from '../texts.ts'
import { mirrorOf, relayDialogs } from '../ui.ts'
import type { Chosen, Relay } from './dialog.ts'
import { pick, put } from './dialog.ts'
import { log, notify, toast, unnotify, windowNow } from './io.ts'
import { mem } from './mem.ts'
import { askOpen, askState, getView, guardOk, offFile } from './store.ts'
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

// The dialog waits as long as the ask lives: its close is the tick's.
async function relayRun($: any, me: Sid, ask: Ask, v: View): Promise<void> {
  const p: Relay = { id: ask.id, kind: 'relay', ctrl: new AbortController(), shown: false }
  mem.proxy = p
  try {
    // Names as the person reads them, in plain text: a plain session name, else the asker's id and no name for the manager.
    const plain = (s: string): string | undefined => (/^[A-Za-z0-9_-]{1,40}$/.test(s) ? s : undefined)
    const name = plain(nameOf(v, ask.asker)) ?? ask.asker
    notify($, ask.id, T['notify.relay']({ name, tool: ask.tool }))
    const qs = ask.questions ?? (ask.question === undefined ? undefined : [ask.question])
    // The note the person reads is the manager's own, never a lead's: an escalate of the manager's with no note shows the command.
    const note = qs === undefined ? (await askState($, ask.id)).ups.find((u) => u.kind === 'escalated' && u.by === v.manager)?.note : undefined
    const a = await (qs === undefined ? relayCall($, p, ask, name, note, plain(nameOf(v, me))) : relayQuestions($, p, ask, name, qs))
    if (a === undefined) {
      // Cut while still open (a window came on), or closed by itself while he was idle: offered again. Never shown to him: not offered again, and logged.
      if (p.ctrl.signal.aborted || p.idle) mem.relayed.delete(ask.id)
      else if (!p.shown) await log($, me, 'relay-refused', ask.id)
      return
    }
    const out = await answerAsk($, await getView($, true), ask.id, a, PERSON)
    if (out.act === 'ok') return
    const bare = out.msg === 'refuse.no-guard'
    if (bare) mem.relayed.delete(ask.id)
    toast($, T[bare ? 'toast.noGuard' : 'toast.askClosed']({}))
  } catch {
    await log($, me, 'relay-error', ask.id)
  } finally {
    if (mem.proxy === p) mem.proxy = undefined
    unnotify($, ask.id)
  }
}

export async function relayTick($: any, me: Sid, v: View, now: number): Promise<void> {
  // The close comes first, before every gate, so it runs while the session is busy too, and for any dialog in it: a relay dialog once its ask is closed, a go or a force stop once its time is up.
  const p = mem.proxy
  if (p !== undefined && !p.ctrl.signal.aborted && ((await windowNow($)).state !== 'off' || (p.kind === 'relay' ? !(await askOpen($, p.id)) : p.ends !== undefined && now >= p.ends))) p.ctrl.abort()
  if (mem.proxy !== undefined || v.manager !== me || (await offFile($)) || !(await guardOk($)) || !(await idle($, me))) return
  let hit: { ask: Ask } | undefined
  for (const o of (await openAsks($, me, v, now)).open) if (o.st.relay && o.ask.asker !== me && !mem.relayed.has(o.ask.id) && (o.ask.tool !== QUESTION_TOOL || o.ask.question !== undefined || o.ask.questions !== undefined) && (await askOpen($, o.ask.id))) {
      hit = o
      break
    }
  // The slot is read last, with no wait before relayRun takes it: a go or a force stop opened while this tick read the asks is not overwritten.
  if (hit === undefined || (await windowNow($, true)).state !== 'off' || mem.proxy !== undefined) return
  if (mem.relayed.size > 500) mem.relayed.clear()
  mem.relayed.add(hit.ask.id)
  void relayRun($, me, hit.ask, v)
}
