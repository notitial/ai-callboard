// The ask, as one timeline: who may decide it now (eligible), when it closes, which answer counts, and what a reader is shown of it. Pure. Trust rules held here:
// an ask's deciders are only sessions above its asker now (or the person); every ask closes at 15 minutes awake; a liveness that cannot be read never closes anything
// early and never moves an owner.
import type { Answer, Ask, Decision, Question, RaisedBy, Sid, UpMark, View } from './model.ts'
import { PERSON, chain, liveness, nameOf, refusal } from './model.ts'
import type { RefuseCode } from './msg.ts'

export const HEAD_START_MS = 30_000 // wall time: hidden this long
export const MANAGER_AT_MS = 5 * 60_000 // awake: the manager is reached whatever happened below
// While the person is away (an unattended window is on) nobody is at his panel, so the same two steps come sooner.
export const AWAY_HEAD_START_MS = 5_000
export const AWAY_MANAGER_AT_MS = 30_000
export const EXPIRE_MS = 15 * 60_000 // awake: every ask closes
const STALE_BEAT_MS = 60_000
const SWEEPER_AWAKE_MS = 90_000
const AWAKE_GAP_CAP_MS = 10_000

// Awake time: the gap since the last poll, never more than the cap and never negative (a clock that ran back or a Mac that slept adds nothing).
export const awakeAdd = (awake: number, gapMs: number): number => awake + (Number.isFinite(gapMs) ? Math.min(Math.max(gapMs, 0), AWAKE_GAP_CAP_MS) : 0)

// away: an unattended window is on (the engine reads the window file; this file stays pure).
export type StageIn = { ask: Ask; now: number; ups: readonly UpMark[]; v: View; away: boolean }
// toPerson: the ask has reached past the chain, so the person's click counts. relay: the manager's dialog may show it (relayTick raises none while unattended).
export type Open = { open: true; eligible: Sid[]; toPerson: boolean; relay: boolean }
export type Stage = Open | ({ open: false } & Decision<'deny'>)

// An off session's ask is never staged: the hook's first line (isOff) returns the dialog to him before any ask exists, the one place managed-or-not is decided.

export function stage(x: StageIn): Stage {
  const c = chain(x.v, x.ask.asker)
  const [headStart, managerAt] = x.away ? [AWAY_HEAD_START_MS, AWAY_MANAGER_AT_MS] : [HEAD_START_MS, MANAGER_AT_MS]
  let reach = x.now - x.ask.t0 >= headStart ? 1 : 0
  // An escalation by a session of the chain moves the ask one past it, at once; one by a session no longer above the asker counts for nothing.
  for (const u of x.ups) if (reach > 0 && u.kind === 'escalated' && c.up.includes(u.by)) reach = Math.max(reach, c.up.indexOf(u.by) + 2)
  if (reach > 0 && x.ask.awake >= managerAt) {
    const m = c.up.indexOf(x.v.manager as Sid)
    reach = Math.max(reach, m >= 0 ? m + 1 : c.up.length + (c.top === PERSON ? 1 : 0))
  }
  const toPerson = reach > c.up.length && c.top === PERSON
  const p = { parent: c.up.length > 0 ? nameOf(x.v, c.up[0]) : c.top }
  if (x.ask.awake >= EXPIRE_MS) return { open: false, act: 'deny', msg: 'ask.expired', p }
  // A session told of the ask stays eligible while it is above the asker: a lead that restarts does not take an ask back from the manager. An escalation ends the
  // right of the escalator and of everyone below it, save the manager, who answers on the person's words.
  const top = Math.max(-1, ...x.ups.filter((u) => u.kind === 'escalated').map((u) => c.up.indexOf(u.by)))
  const marked = x.ups.map((u) => u.by).filter((s) => c.up.includes(s))
  const eligible = [...new Set([...c.up.slice(0, reach), ...marked])].filter((s) => c.up.indexOf(s) > top || s === x.v.manager)
  const relay = toPerson && reach > 0 && typeof x.v.manager === 'string' && x.v.manager !== 'unknown' && x.v.manager !== x.ask.asker
  return { open: true, eligible, toPerson, relay }
}

// One check for an answer: it names this ask, and its author is eligible now, or the person on an ask that has reached him (the relay dialog). Then it must fit
// the ask: deny for either kind; allow for a permission ask and answer for a question, each only on an input that was not cut (the person may also allow from the manager's note, when the command prints whole). A pick's label comes from the live input; the person's typed words are their own.
export type Verdict = Decision<'allow' | 'deny' | 'ignore'> | { act: 'answer'; by: string; picks: { question: string; label: string }[] }
export function decide(a: Answer, ask: Ask, s: Open, v: View, liveInput: unknown): Verdict {
  const no = (code: RefuseCode, detail?: string): Verdict => refusal('ignore', code, { tool: 'prompt_answer', target: ask.id, ...(detail === undefined ? {} : { detail }) })
  if (a.ask !== ask.id) return no('no-such-ask')
  const by = a.by === PERSON ? PERSON : nameOf(v, a.by)
  if (a.by === PERSON ? !s.toPerson : !s.eligible.includes(a.by)) return no('not-eligible')
  if (a.decision === 'deny') return { act: 'deny', msg: 'ask.denyText', p: { by, note: a.note ?? '' } }
  if (ask.cut) return no('input-cut')
  const isQuestion = ask.tool === QUESTION_TOOL
  if (a.decision === 'allow') return isQuestion ? no('bad-input', 'question') : { act: 'allow', msg: 'ask.allowed', p: { ask: ask.id } }
  // The person's relay dialog answers every question of a call, a pick or typed words for each; a session answers one question, by an option.
  const picks = !isQuestion ? undefined : a.picks !== undefined ? (a.by === PERSON ? picksOf(liveInput, a.picks) : undefined) : a.option !== undefined ? [answerOf(liveInput, a.option)] : undefined
  return picks === undefined || picks.some((x) => x === undefined) ? no('bad-input', 'pick') : { act: 'answer', by, picks: picks as { question: string; label: string }[] }
}

// The sweep of one ask file by any session's tick: a dead asker's ask ends; a live asker's beat is judged only once the sweeper itself has been awake long enough
// since its last wake (a Mac that slept stops every beat alike), and then it is only marked stale. A live asker that finds its file stale or gone writes it again.
export function sweep(ask: Ask, v: View, now: number, sweeperAwake: number): 'keep' | 'sweep' | 'stale' {
  const l = liveness(v, ask.asker)
  return l === 'no' ? 'sweep' : l === 'yes' && sweeperAwake >= SWEEPER_AWAKE_MS && now - ask.beat > STALE_BEAT_MS ? 'stale' : 'keep'
}

// ---- what raised it ----
// What tool.check reported for the call, joined by session, tool and input hash. None (no entry, two identical calls, one too old): raised by `unknown`.
export type CheckFacts = { reason?: unknown; rule?: unknown; hook?: unknown; setting?: unknown; plugin?: unknown; ceiling?: unknown }
export const QUESTION_TOOL = 'AskUserQuestion'
const GUARD_PREFIX = 'github-mcp-guard: '
const GUARD_TOOLS = ['mcp__github__create_pull_request', 'mcp__github__add_issue_comment', 'mcp__github__add_reply_to_pull_request_comment', 'mcp__github__update_pull_request']
const set = (x: unknown): boolean => x !== undefined && x !== null && x !== ''
// The widest source behind the ask; it changes nothing about who may decide it.
export function classify(tool: string, f: CheckFacts | undefined): RaisedBy {
  if (f === undefined) return 'unknown'
  const guard = f.hook === 'PreToolUse' && !set(f.rule) && typeof f.reason === 'string' && f.reason.startsWith(GUARD_PREFIX) && GUARD_TOOLS.includes(tool)
  return set(f.ceiling) ? 'ceiling' : set(f.setting) ? 'setting' : set(f.plugin) ? 'plugin' : set(f.hook) ? (guard ? 'guard' : 'hook') : set(f.rule) ? 'rule' : 'mode'
}

// ---- questions ----
const obj = (x: unknown): Record<string, unknown> => (x !== null && typeof x === 'object' && !Array.isArray(x) ? (x as Record<string, unknown>) : {})
const str = (x: unknown): string => (typeof x === 'string' ? x : '')
const LABEL_MAX = 200
// The plugin's own Deny button: a click is read by its label, so no asker's option may carry it.
export const DENY_LABEL = 'Deny'
// A label may not hold a control character, a line or paragraph break, a bidi override or isolate, or a zero-width or tag character: text that can hide or reorder
// what a reader sees.
const CONTROL_RE = /[\u0000-\u001f\u007f-\u009f\u200b\u2028-\u202e\u2060-\u2069\ufeff\u{e0000}-\u{e007f}]/u
// A label as every reader sees it: redacted, then trimmed, in that order.
const labelOf = (l: unknown): string => redact(str(l)).trim()
const labelsOf = (q: Record<string, unknown>): unknown[] => (Array.isArray(q.options) ? q.options.slice(0, 8).map((x) => obj(x).label) : [])
const labels = (input: unknown): unknown[] => {
  const qs = obj(input).questions
  return Array.isArray(qs) ? labelsOf(obj(qs[0])) : []
}
// A question a session may answer: one question, single select, 2 to 4 distinct plain labels (raw and as read), a text, a header that is not Person, no answers yet.
type ShapeCode = 'question-count' | 'question-multi' | 'question-options' | 'question-person' | 'question-shape'
export function questionShape(input: unknown): { ok: true } | { ok: false; code: ShapeCode } {
  const i = obj(input)
  return !Array.isArray(i.questions) || i.questions.length !== 1 ? { ok: false, code: 'question-count' } : oneShape(i.questions[0], 'answers' in i)
}
function oneShape(x: unknown, answered: boolean): { ok: true } | { ok: false; code: ShapeCode } {
  const q = obj(x)
  if (q.multiSelect === true) return { ok: false, code: 'question-multi' }
  const raw = labelsOf(q)
  const n = Array.isArray(q.options) ? q.options.length : 0
  const plain = raw.every((l) => typeof l === 'string' && l.trim() !== '' && bytes(l) <= LABEL_MAX && bytes(labelOf(l)) <= LABEL_MAX && !CONTROL_RE.test(l))
  if (n < 2 || n > 4 || !plain || new Set(raw.map((l) => str(l).trim())).size !== n || new Set(raw.map(labelOf)).size !== n || raw.some((l) => labelOf(l) === DENY_LABEL)) return { ok: false, code: 'question-options' }
  if (str(q.header).trim().toLowerCase() === 'person') return { ok: false, code: 'question-person' }
  if (typeof q.question !== 'string' || (q.header !== undefined && typeof q.header !== 'string') || answered) return { ok: false, code: 'question-shape' }
  return { ok: true }
}
// What a reader is shown of a question: header, text and options, each redacted and capped as inputText caps a string (which then marks the ask cut).
const viewOf = (x: unknown): Question => {
  const q = obj(x)
  const t = (y: unknown): string => shown(str(y), STRING_CAP).text
  return { header: t(q.header), question: t(q.question), options: (q.options as unknown[]).map((o) => ({ label: labelOf(obj(o).label), description: t(obj(o).description) })) }
}
export function questionView(input: unknown): Question | undefined {
  return questionShape(input).ok ? viewOf((obj(input).questions as unknown[])[0]) : undefined
}
// The 2 to 4 questions of one call, each of the shape above: relayed to the person only (a session answers one question at a time).
export function questionsView(input: unknown): Question[] | undefined {
  const qs = obj(input).questions
  return Array.isArray(qs) && qs.length >= 2 && qs.length <= 4 && qs.every((q) => oneShape(q, 'answers' in obj(input)).ok) && new Set(qs.map((q) => str(obj(q).question))).size === qs.length ? qs.map(viewOf) : undefined
}
// The person's answer to each question of a call of 1 to 4, from the LIVE input: for a pick (1-based) the same text as answerOf gives, for typed words the words themselves.
export function picksOf(liveInput: unknown, picks: readonly (number | string)[]): ({ question: string; label: string } | undefined)[] | undefined {
  const qs = obj(liveInput).questions
  if (!Array.isArray(qs) || qs.length < 1 || qs.length > 4 || qs.length !== picks.length) return undefined
  return qs.map((q, k) => {
    const p = picks[k]!
    if (!oneShape(q, 'answers' in obj(liveInput)).ok) return undefined
    if (typeof p === 'string') return p.trim() === '' ? undefined : { question: str(obj(q).question), label: p.trim() }
    const l = Number.isInteger(p) ? labelsOf(obj(q))[p - 1] : undefined
    return typeof l === 'string' ? { question: str(obj(q).question), label: l.trim() } : undefined
  })
}
// The chosen option (1-based, as prompt_answer takes it) from the LIVE input, never from the answer file: the question's text and the label as the asker wrote it.
export function answerOf(liveInput: unknown, option: number): { question: string; label: string } | undefined {
  if (!questionShape(liveInput).ok || !Number.isInteger(option)) return undefined
  const q = obj((obj(liveInput).questions as unknown[])[0])
  const l = labels(liveInput)[option - 1]
  return typeof l === 'string' ? { question: str(q.question), label: l.trim() } : undefined
}
// What the person answered in a dialog the relay put to them as an AskUserQuestion, read from that tool's result: for each question sent, the pick (1-based) when the answer is
// exactly one of its labels, else the words they typed; or a note when a question was left out or they added a response. A dialog that closed by itself (`afkTimeoutMs`) or
// holds no answer is none.
export type Picked = { picks: (number | string)[] } | { note: string } | undefined
export function readAnswers(sent: readonly { question: string; options: readonly { label: string }[] }[], result: unknown): Picked {
  const r = obj(result)
  if (r.afkTimeoutMs !== undefined) return undefined
  const got = sent.map((q) => str(obj(r.answers)[q.question]))
  const typed = str(r.response)
  if (typed === '' && sent.length > 0 && got.every((g) => g.trim() !== '')) return { picks: sent.map((q, k) => q.options.findIndex((o) => o.label === got[k]) + 1 || got[k]!) }
  const note = [...got, typed].filter((s) => s !== '').join('\n')
  return note === '' ? undefined : { note }
}
// The person's No (or Esc) in the engine's own permission dialog, read from the call's deny, with what they typed under it as the note: the text after "the user said:",
// without the line the engine may add after it. A deny of any other wording is no answer of theirs (undefined).
const NO_RE = /^The user doesn't want to proceed with this tool use\./
const SAID_RE = / the user said:\n([\s\S]*?)(?:\n\nNote: The user's next message[\s\S]*)?$/
export function rejectionOf(deny: unknown): { note?: string } | undefined {
  if (typeof deny !== 'string' || !NO_RE.test(deny)) return undefined
  const note = SAID_RE.exec(deny)?.[1]?.trim()
  return note ? { note } : {}
}

// ---- redaction and capping: what a parent sees of the input. A copy of the toolkit's audit-logger.sh rules, best effort (that script says the same) ----
const REDACT: [RegExp, string | ((m: string, k: string) => string)][] = [
  [/-----BEGIN[^-]*PRIVATE KEY-----[\s\S]*?-----END[^-]*PRIVATE KEY-----/g, '[REDACTED_PEM]'],
  [/-----BEGIN[^-]*PRIVATE KEY-----(?:\\[nrt]|[A-Za-z0-9+/=:,\s-])*/g, '[REDACTED_PEM]'],
  [/eyJ[A-Za-z0-9_-]+\.eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+/g, '[REDACTED_JWT]'],
  [/NR[A-Z][A-Z]-[A-Za-z0-9]+/g, '[REDACTED_NRKEY]'],
  [/(AKIA|ASIA)[A-Z0-9]+/g, '[REDACTED_AWSKEY]'],
  [/gh[pousr]_[A-Za-z0-9]+/g, '[REDACTED_GHTOKEN]'],
  [/github_pat_[A-Za-z0-9_]+/g, '[REDACTED_GHTOKEN]'],
  [/glpat-[A-Za-z0-9_-]+/g, '[REDACTED_GLPAT]'],
  [/(?:(?<![A-Za-z0-9])|(?<=\\[nrt]))sk-(ant-)?[A-Za-z0-9_-]+/g, '[REDACTED_APIKEY]'],
  [/(sk|rk)_live_[A-Za-z0-9_-]+/g, '[REDACTED_STRIPE]'],
  [/AIza[A-Za-z0-9_-]+/g, '[REDACTED_GOOGLE]'],
  [/xox[bpasr]-[A-Za-z0-9-]+/g, '[REDACTED_SLACK]'],
  [/(\b[a-z][a-z0-9+.-]*:\/\/[^:@/\s]+:)[^@/\s]+@/gi, (_m, k) => `${k}[REDACTED]@`],
  [/(--(?:password|passwd|pass|token|secret|api[_-]?key|auth)\s+)[^\s-]\S*/gi, (_m, k) => `${k}[REDACTED]`],
  [/(\b(?:mysql|mariadb|mysqldump|mysqladmin)\b[^\n|;&]*\s-p)[^\s=-]\S*/g, (_m, k) => `${k}[REDACTED]`],
  [/(\bBasic\s+)[A-Za-z0-9+/=]{8,}/g, (_m, k) => `${k}[REDACTED]`],
  [/((?:api[_-]?key|apikey|access[_-]?(?:token|key)|token|secret|password|passwd|[_-]pass|pwd|service_role[a-z_]*|client[_-]?secret)[A-Za-z0-9_]*"?\s*[=:]\s*"?)[^\s"&|;,]+/gi, (_m, k) => `${k}[REDACTED]`],
  [/([Bb]earer\s+)[A-Za-z0-9._-]+/g, (_m, k) => `${k}[REDACTED]`],
]
// An object key that names a secret: whatever string it holds is replaced.
const SECRET_KEY_RE = /(password|passwd|passphrase|pwd|secret|token(?!s)|api_?key|authorization|cookie|credential|private_?key|access_?key|bearer|(^|_)auth(_|$)|^(key|pass)$)/i
const secretKey = (k: string): boolean => SECRET_KEY_RE.test(k.replace(/([a-z0-9])([A-Z])/g, '$1_$2').replace(/-/g, '_'))
const redact = (s: string): string => REDACT.reduce((t, [re, to]) => t.replace(re, to as string), s)

const enc = new TextEncoder()
const bytes = (s: string): number => enc.encode(s).length
// The text cut to at most `max` bytes, never inside a character.
export function capBytes(s: string, max: number): { text: string; cut: boolean } {
  const b = enc.encode(s)
  if (b.length <= max) return { text: s, cut: false }
  return { text: new TextDecoder().decode(b.slice(0, max)).replace(/\ufffd+$/, ''), cut: true }
}
// An escalate note as stored: one line, trimmed, at most 300 characters; empty or not a string is no note.
export const noteOf = (x: unknown): string | undefined => (typeof x === 'string' ? Array.from(x.replace(/\s+/g, ' ').trim()).slice(0, 300).join('').trim() || undefined : undefined)

// The relay's description, read as a person reads it: only its letters and digits count (so no invisible character, space or mark between them), the common look-alikes of
// the letters of "relayedfrom" (Cyrillic, Greek and a few more, the digits 0 and 1, `i` and `|`) read as that letter, and what is left must start with "relayedfrom". Any
// other letter is itself, so a description in another script is no match. The list is not every confusable: the engine's mark in the relay dialog's title is what tells it
// from one it lacks, so a description that holds the question form's closing sentence is refused too, and so is one with a character that shows as blank or turns the text round.
const LOOKALIKES = new Map(Object.entries({ '\u0430': 'a', '\u0251': 'a', '\u03b1': 'a', '\u0435': 'e', '\u03b5': 'e', '\u043e': 'o', '\u03bf': 'o', '\u0585': 'o', '0': 'o', '\u0443': 'y', '\u04af': 'y', '\u03b3': 'y', '\u0456': 'l', '\u04cf': 'l', '\u03b9': 'l', '\u01c0': 'l', 'i': 'l', '|': 'l', '1': 'l', '\u0501': 'd', '\u0433': 'r', '\u1d26': 'r', '\u027e': 'r', '\u043c': 'm', '\u03bc': 'm', '\u03c5': 'y', '\u0192': 'f' }))
const HIDDEN_RE = /[\u115f\u1160\u3164\uffa0\u202a-\u202e\u2066-\u2069]/
const MARK_RE = /[\u200e\u200f\u061c]/
export const fold = (s: string): string => s.normalize('NFKD').toLowerCase().replace(/[^\p{L}\p{N}|]/gu, '').replace(/[^a-z]|i/g, (c) => LOOKALIKES.get(c) ?? c)
const RELAYED = fold('relayedfrom')
const TELL = fold('yourclickdecides')
// The refusal a Bash description earns, if any, as its message id: the reserved one, or the one for a character or sentence that could pass it for the relay's. The marks
// right-to-left text carries (U+200E, U+200F, U+061C) are format characters, which fold() drops; with both words of the phrase beside them they could reorder it on screen, so
// that is refused.
export const descRefusal = (d: unknown): 'dialog.relay.reserved' | 'dialog.relay.hidden' | undefined => {
  const raw = String(d ?? '')
  const s = fold(raw)
  return s.startsWith(RELAYED) ? 'dialog.relay.reserved' : HIDDEN_RE.test(raw) || s.includes(TELL) || (MARK_RE.test(raw) && s.includes('relayed') && s.includes('from')) ? 'dialog.relay.hidden' : undefined
}
const STRING_CAP = 10 * 1024
const INPUT_CAP = 32 * 1024
const KEY_CAP = 200
// What a reader is shown of one string: capped before redaction (some patterns are super-linear on long text), redacted, then capped. changed: a pattern hit.
const shown = (s: string, max: number): { text: string; cut: boolean; changed: boolean } => {
  const head = capBytes(s, max + 512)
  const red = redact(head.text)
  const r = capBytes(red, max)
  return { text: r.text, cut: head.cut || r.cut, changed: red !== head.text }
}
// Text a shell or an interpreter could run: a redaction that removed some of it leaves the input cut, as a reader has not seen what runs.
const RUNNABLE_RE = /[$`(<>;|&\n\r]/
// The input as a parent reads it: every string redacted and capped, at most 12 deep, 200 items and 100 keys a level, the whole under INPUT_CAP; never throws.
// cut: a reader has not seen all of it, so no session may allow it.
export function inputText(input: unknown): { text: string; cut: boolean } {
  let cut = false
  const walk = (x: unknown, depth: number, secret: boolean): unknown => {
    if (typeof x === 'string') {
      if (secret) return ((cut ||= RUNNABLE_RE.test(x)), '[REDACTED]')
      const s = shown(x, STRING_CAP)
      cut ||= s.cut || (s.changed && RUNNABLE_RE.test(x))
      return s.text
    }
    if (x === null || x === undefined || typeof x === 'number' || typeof x === 'boolean') return x
    if (depth > 12) return ((cut = true), '[too deep]')
    if (Array.isArray(x)) return ((cut ||= x.length > 200), x.slice(0, 200).map((y) => walk(y, depth + 1, secret) ?? null))
    if (typeof x === 'object') {
      const keys = Object.keys(x).filter((k) => (x as Record<string, unknown>)[k] !== undefined)
      cut ||= keys.length > 100
      // A key shown other than as written, or as one already shown, hides an entry: the input is cut.
      // No prototype: a `__proto__` key is then an ordinary entry, found by hasOwn and shown, not a silent change of the object's prototype.
      const out: Record<string, unknown> = Object.create(null)
      for (const k of keys.slice(0, 100)) {
        const s = shown(k, KEY_CAP)
        cut ||= s.cut || s.changed || Object.hasOwn(out, s.text)
        out[s.text] = walk((x as Record<string, unknown>)[k], depth + 1, secret || secretKey(k))
      }
      return out
    }
    return ((cut = true), '[unsupported]')
  }
  const all = capBytes(JSON.stringify(walk(input, 0, false), null, 1) ?? 'null', INPUT_CAP)
  return { text: all.text, cut: cut || all.cut }
}
