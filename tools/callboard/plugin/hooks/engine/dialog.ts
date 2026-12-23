// The person's chat question: the one way callboard asks them anything itself. It is an AskUserQuestion that callboard calls in this session (`$.agent.call`), and its abort signal is the
// plugin's handle on it, so callboard closes it itself: each tick (relayTick, engine/relay.ts) closes one once what it asks about no longer waits (`still`), its time runs out
// (`ends`) or a window is not off, and a relayed one is also closed as a turn ends under it. There is one open question per session, in mem.proxy. Trust rules held here: a pick counts only for a dialog that callboard's PermissionRequest hook saw
// go to the person with no hook beneath deciding it, so a result or a refusal that came before that is no answer; a label is an answer only if the dialog offered it; typed words or a
// dismissal are a decline; nothing opens unless the window reads off.
import type { Picked } from '../core/asks.ts'
import { QUESTION_TOOL, readAnswers } from '../core/asks.ts'
import { refusal } from '../core/model.ts'
import type { AskQuestion, DialogSpec } from '../ui.ts'
import { askOf, stamp } from '../ui.ts'
import { newId, windowNow } from './io.ts'
import { mem } from './mem.ts'

export type Relay = NonNullable<typeof mem.proxy>
// What came of one dialog: his picks or his note, his dismissal, or nothing (cut, never shown to him, closed by itself, or empty).
type Out = Picked | 'dismissed'
export type Chosen = { label: string } | Exclude<Out, { picks: (number | string)[] }>

// One dialog in this session. The call resolves with the tool's result, or `{ deny }` once he dismissed it, a check refused it, or the tick cut it. Only a dialog the
// ask hook saw go to him is his: a result a hook gave in his place is nothing. One that closed by itself while he was idle is put again (`idle`).
export async function put($: any, p: Relay, questions: AskQuestion[]): Promise<Out> {
  p.first = questions[0]!.question
  p.shown = false
  const r = await $.agent.call({ tool: QUESTION_TOOL, input: { questions } }, { signal: p.ctrl.signal })
  if (p.ctrl.signal.aborted || !p.shown) return undefined
  if (r?.deny !== undefined) return 'dismissed'
  if (r?.result?.afkTimeoutMs !== undefined) p.idle = true
  return readAnswers(questions, r?.result)
}
// A dialog of the plugin's own: the label he picked, or what else came of it.
export async function pick($: any, p: Relay, spec: DialogSpec): Promise<Chosen> {
  const qs = askOf(spec)
  const r = await put($, p, qs)
  if (r === undefined || r === 'dismissed' || !('picks' in r)) return r
  const k = r.picks[0]!
  return typeof k === 'string' ? { note: k } : { label: qs[0]!.options[k - 1]!.label }
}

// The dialog helper of the go and force-stop dialogs. It opens only while the window reads off and no other question is open in this session, and callboard closes it at `ms`
// (the tick reads `ends`), or at once when `signal`, the asking call's own, aborts or `still` turns false. `unattended` and `busy` mean nothing was asked; `declined` is his No, his dismissal or his own words; `timeout` and `error` mean he gave no answer.
export async function personDialog($: any, kind: 'go' | 'stop', spec: DialogSpec, ms = 90_000, signal?: AbortSignal, still?: () => Promise<boolean>): Promise<{ label: string } | { no: 'unattended' | 'busy' | 'declined' | 'timeout' | 'error' }> {
  if (mem.proxy !== undefined) return { no: 'busy' }
  // The slot is taken before any wait, so a second call finds it taken; the tick closes a dialog only once it has an end.
  const p: Relay = { id: newId(), kind, ctrl: new AbortController(), shown: false, ...(still === undefined ? {} : { still }) }
  mem.proxy = p
  const cut = (): void => p.ctrl.abort()
  signal?.addEventListener('abort', cut)
  if (signal?.aborted) cut()
  try {
    if ((await windowNow($, true)).state !== 'off') return { no: 'unattended' }
    const now = await $.clock.now()
    p.ends = now + ms
    let r = await pick($, p, spec)
    // One the engine closed by itself while he was away is put again, as the relay does, until the limit or a window.
    while (r === undefined && p.idle && !p.ctrl.signal.aborted && (await $.clock.now()) < now + ms && (await windowNow($, true)).state === 'off') {
      p.idle = false
      r = await pick($, p, spec)
    }
    if (r === 'dismissed' || (r !== undefined && 'note' in r)) return { no: 'declined' }
    const late = (await $.clock.now()) >= now + ms
    if (r === undefined) return { no: late ? 'timeout' : 'error' }
    return late ? { no: 'timeout' } : spec.options.some((o) => o.label === r.label) ? { label: r.label } : { no: 'error' }
  } catch {
    return { no: 'error' }
  } finally {
    signal?.removeEventListener('abort', cut)
    if (mem.proxy === p) mem.proxy = undefined
  }
}

// The refusal of a call that wanted to ask the person while a question is open: it names the open one and, for a go or a force stop, when it closes.
export function busyRefusal(tool: string) {
  const open = mem.proxy
  return refusal('refuse', 'dialog-open', { tool, ...(open === undefined ? {} : { target: open.kind, ...(open.ends === undefined ? {} : { detail: stamp(open.ends) }) }) })
}
