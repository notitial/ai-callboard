// Throwaway probe mod for the managed-mode design (probes P1-P7). Not callboard; never merged.
// Nothing here acts on its own: every tool hook answers only a call whose input holds the marker `MGPROBE-<id>`, and `/probe` starts the rest.
// It writes what it saw to /tmp/mgprobe/results.json (tool names, verdicts, timings; no paths of the person, no prompts).
import type { Register } from 'claude-code'

const NAME = 'mgprobe'
const DIR = '/tmp/mgprobe'
const FILE = `${DIR}/results.json`
const HOLD_MS = 120_000
// Own calls whose ask the probe forces (P4b), as callboard's nativeCheck does for its own relayed Bash.
const FORCED = /^(p4-forced|p4-edit-unread|p4-edit-read)$/

type Entry = { t: number; kind: string; [k: string]: unknown }
const entries: Entry[] = []
let t0 = 0
let queue: Promise<unknown> = Promise.resolve()
let lastTokens: number | undefined
let writeFailed = false

const short = (v: unknown, n = 300): unknown => {
  try {
    const s = typeof v === 'string' ? v : JSON.stringify(v)
    return s === undefined ? s : s.length > n ? `${s.slice(0, n)}…` : s
  } catch {
    return String(v)
  }
}
// The probe id a call carries: `MGPROBE-p1-hold` gives `p1-hold`.
const idOf = (v: unknown): string | undefined => /MGPROBE-([a-z0-9-]+)/.exec(typeof v === 'string' ? v : (JSON.stringify(v) ?? ''))?.[1]
const sum = (r: any) => ({ deny: r?.deny, isError: r?.isError, text: short(r?.text ?? r?.result), keys: r && typeof r === 'object' ? Object.keys(r) : typeof r })
const origin = (next: any) => next?.origin

async function log($: any, kind: string, data: Record<string, unknown> = {}): Promise<void> {
  const now = await $.clock.now()
  if (t0 === 0) t0 = now
  entries.push({ t: now - t0, kind, ...data })
  const text = JSON.stringify({ note: 'probe results; t is ms since the first entry', entries }, null, 1)
  queue = queue.then(() => $.fs.write(FILE, text)).catch(() => void (writeFailed = true))
  await queue
}
const count = (kind: string, id?: string) => entries.filter((x) => x.kind === kind && (id === undefined || x.id === id)).length

// ---- P1 / P1b: hold a call that would ask, without next(e) ----
const aborted = (sig: AbortSignal | undefined): Promise<void> => new Promise((res) => (sig === undefined ? undefined : sig.aborted ? res() : sig.addEventListener('abort', () => res(), { once: true })))
async function hold($: any, e: any, next: any, id: string) {
  const sig: AbortSignal | undefined = next.signal
  const chk = await $.tool.check({ tool: 'Bash', input: { command: e.command } }).catch((x: unknown) => ({ error: String(x) }))
  await log($, 'p1-start', { id, hasSignal: sig !== undefined, check: { decision: chk?.decision, reason: short(chk?.reason), error: chk?.error } })
  const a = await $.clock.now()
  await Promise.race([$.clock.sleep(HOLD_MS), aborted(sig)])
  const b = await $.clock.now()
  await log($, 'p1-held', { id, heldMs: b - a, signalAborted: sig?.aborted ?? null })
  if (sig?.aborted) {
    await log($, 'p1-aborted-return', { id })
    return { deny: 'MGPROBE-p1 hook saw the abort and returned' }
  }
  const out = await next(e)
  await log($, 'p1-next-resolved', { id, result: sum(out), signalAborted: sig?.aborted ?? null })
  return out
}

// ---- P3: the verdict $.tool.check gives, beside the dialog the person sees ----
async function verdict($: any, e: any, id: string) {
  const input = e.tool === 'Read' ? { file_path: e.file_path } : { command: e.command }
  const r = await $.tool.check({ tool: e.tool, input }).catch((x: unknown) => ({ error: String(x) }))
  await log($, 'p3-verdict', { id, tool: e.tool, decision: r?.decision, reason: short(r?.reason), rule: r?.rule, plugin: r?.plugin, error: r?.error })
}

// ---- P5: a note submitted into the running turn ----
function noteLater($: any, id: string) {
  void $.clock
    .sleep(5000)
    .then(() => $.prompt.submit({ text: 'MGPROBE-p5-note: reply with the word SEEN as the first word of your next message.', wait: false }))
    .then(() => log($, 'p5-note-entered', { id }))
    .catch((x: unknown) => log($, 'p5-note-failed', { id, error: String(x) }))
}

const toolCall = async ($: any, e: any, next: any) => {
  const id = idOf(e)
  if (id === undefined) return next(e)
  await log($, 'tool.call', { id, tool: e.tool, origin: origin(next), agent: e.agentId ?? null })
  switch (id) {
    case 'ctl':
      return next(e)
    case 'p1-hold':
    case 'p1-esc':
      return hold($, e, next, id)
    case 'p2-result':
      return { result: 'MGPROBE-p2 answered in place by the tool.call hook; the command did not run.' }
    case 'p2-deny':
      return { deny: 'MGPROBE-p2 denied by the tool.call hook.' }
    case 'p2-ask':
      return { result: { questions: e.questions, answers: Object.fromEntries((e.questions ?? []).map((q: any) => [q.question, 'MGPROBE-p2c-answer'])) } }
    case 'p2-ask-str':
      return { result: 'MGPROBE-p2c-answer as plain text' }
    case 'p3-ask':
    case 'p3-allow':
    case 'p3-read':
      await verdict($, e, id)
      return next(e)
    case 'p5-a':
      noteLater($, id)
      return next(e)
    default:
      return next(e)
  }
}
// P2 at tool.run: the guard leaves this event to a person's mod.
const toolRun = async ($: any, e: any, next: any) => {
  const id = idOf(e)
  if (id === 'p2-run-result') return (await log($, 'tool.run', { id }), { result: 'MGPROBE-p2 answered in place by the tool.run hook; the command did not run.' })
  if (id === 'p2-run-deny') return (await log($, 'tool.run', { id }), { deny: 'MGPROBE-p2 denied by the tool.run hook.' })
  return next(e)
}

// P3 / P4b: the verdict is logged; an own probe call the probe forces is answered `ask`.
const toolCheck = async ($: any, e: any, next: any) => {
  const r = await next(e)
  const id = idOf(e.input)
  if (id === undefined) return r
  const own = origin(next)?.plugin === NAME
  await log($, 'check', { id, tool: e.tool, own, query: e.tool_use_id === undefined, decision: r?.decision, reason: short(r?.reason), rule: r?.rule, plugin: r?.plugin })
  return own && FORCED.test(id) ? { decision: 'ask', reason: 'MGPROBE forced ask' } : r
}
const toolJudge = async ($: any, e: any, next: any) => {
  const id = idOf(e)
  if (id !== undefined && origin(next)?.plugin === NAME && FORCED.test(id)) return (await log($, 'judge-forced', { id }), { decision: 'ask', reason: 'MGPROBE forced ask' })
  return next(e)
}

// ---- P4: $.agent.call as the session's own call ----
async function agentCall($: any, id: string, args: { tool: string; input: Record<string, unknown> }) {
  const a = await $.clock.now()
  const r = await Promise.resolve()
    .then(() => $.agent.call(args))
    .catch((x: unknown) => ({ rejected: String(x) }))
  const b = await $.clock.now()
  await log($, 'p4-result', { id, elapsedMs: b - a, ...sum(r), rejected: (r as any)?.rejected })
}
async function p4($: any, which: 'p4' | 'p4e') {
  if (which === 'p4e') {
    await agentCall($, 'p4-edit-read', { tool: 'Edit', input: { file_path: `${DIR}/MGPROBE-p4-edit-read.txt`, old_string: 'alpha', new_string: 'beta' } })
    return
  }
  await agentCall($, 'p4-cwd', { tool: 'Bash', input: { command: 'pwd', description: 'MGPROBE-p4-cwd' } })
  await agentCall($, 'p4-cd', { tool: 'Bash', input: { command: `cd ${DIR}/other && pwd`, description: 'MGPROBE-p4-cd' } })
  await agentCall($, 'p4-forced', { tool: 'Bash', input: { command: 'pwd', description: 'MGPROBE-p4-forced' } })
  await agentCall($, 'p4-edit-unread', { tool: 'Edit', input: { file_path: `${DIR}/MGPROBE-p4-edit-unread.txt`, old_string: 'alpha', new_string: 'beta' } })
  await log($, 'p4-done')
}

// ---- P6: the compact command's promise ----
async function p6($: any) {
  await log($, 'p6-start', { tokensBefore: lastTokens ?? null })
  const a = await $.clock.now()
  const r = await Promise.resolve()
    .then(() => $.command.run({ command: 'compact', args: '' }))
    .catch((x: unknown) => ({ rejected: String(x) }))
  const b = await $.clock.now()
  await log($, 'p6-settled', { afterMs: b - a, result: sum(r), tokensAtSettle: lastTokens ?? null })
  await $.clock.sleep(5000)
  await log($, 'p6-after-5s', { tokens: lastTokens ?? null })
}

// ---- /probe ----
const PROMPTS: Record<string, string> = {
  ctl: 'Paste to the model: Run this Bash command as one call and say what happened: echo MGPROBE-ctl',
  p1: `Paste to the model: Run this Bash command as one call, report exactly what you saw and when: touch ${DIR}/MGPROBE-p1-hold\nThen do nothing for 2 minutes. A permission dialog must NOT open during that time (note it if it does). Afterwards answer the dialog that opens (either answer).`,
  p1b: `Paste to the model: Run this Bash command as one call: touch ${DIR}/MGPROBE-p1-esc\nAbout 30 seconds in (no dialog should be open) press Escape once. Then note what the lane showed.`,
  p2: `Paste each to the model, one at a time, and note what it reports back:\n(a) Run this Bash command: echo MGPROBE-p2-result\n(b) Run this Bash command: echo MGPROBE-p2-deny\n(c) Run this Bash command: echo MGPROBE-p2-run-result\n(d) Run this Bash command: echo MGPROBE-p2-run-deny\n(e) Ask me a question with AskUserQuestion; the question text must contain MGPROBE-p2-ask (one question, two options). Report the answer you read.\n(f) The same, with the text MGPROBE-p2-ask-str.`,
  p3: `Paste each to the model, one at a time. After each, say with /probe note whether a permission dialog opened (yes or no) for it:\n(a) Run this Bash command: touch ${DIR}/MGPROBE-p3-ask\n(b) Run this Bash command: echo MGPROBE-p3-allow\n(c) Read the file ${DIR}/MGPROBE-p3-read.txt`,
  p4: 'This starts four calls of the probe itself, one after another: pwd, cd + pwd, a forced-ask pwd, and an Edit of a file the session never read. Where a dialog opens, note with /probe note: the command text it shows; the exact wording of every choice (do NOT click a "don\'t ask again" choice); whether the Edit shows a diff. Answer Yes to each.',
  p4e: `First paste to the model: Read the file ${DIR}/MGPROBE-p4-edit-read.txt\nThen run /probe p4e: one forced-ask Edit of that file. Note whether a diff dialog opens, and its choices. Answer Yes.`,
  p5: `Paste to the model: Run these two Bash commands one after the other, each as its own call: (1) sleep 15; echo MGPROBE-p5-a  (2) sleep 15; echo MGPROBE-p5-b\nThe probe submits a note 5 s into the first one. Ask the model, in the same message, to say after both whether it received the MGPROBE-p5-note message and before or after which command.`,
  p6: 'Have 3 or 4 short exchanges first, then run /probe p6 (compacts the conversation). Afterwards run /compact by hand once, then /probe report.',
  p7: 'P7 is a separate session: see RUN.md, part 7.',
}
function report(): string {
  const classic = count('classic-post')
  const compose = count('compose')
  const ctl = count('tool.call', 'ctl')
  const guard =
    classic > 0 || compose > 0
      ? 'GUARD ABSENT, RESULTS INVALID (a classic.PostToolUse or prompt.compose hook of this mod fired)'
      : ctl === 0
        ? 'Guard control not run yet: do /probe ctl first (the guard is judged by classic.PostToolUse and prompt.compose staying silent)'
        : 'Guard active: classic.PostToolUse and prompt.compose of this mod stayed silent'
  const counts: Record<string, number> = {}
  for (const x of entries) counts[x.kind] = (counts[x.kind] ?? 0) + 1
  const sec = entries.find((x) => x.kind === 'session-plugins')
  return [guard, writeFailed ? `WARNING: writing ${FILE} failed (does ${DIR} exist? see RUN.md)` : `Results: ${FILE}`, `Session mod list: ${short(sec?.guardNames ?? 'not read')}`, `Entries by kind: ${JSON.stringify(counts)}`].join('\n')
}
async function probe($: any, e: any, next: any) {
  const [word = '', ...rest] = String(e.args ?? '').trim().split(/\s+/)
  const w = word.toLowerCase()
  await log($, 'probe-command', { word: w })
  if (w === 'note') return (await log($, 'note', { text: rest.join(' ') }), { text: 'Noted.' })
  if (w === 'report') return { text: report() }
  if (w === 'p4' || w === 'p4e') void p4($, w).catch((x: unknown) => log($, 'p4-failed', { error: String(x) }))
  if (w === 'p6') void p6($).catch((x: unknown) => log($, 'p6-failed', { error: String(x) }))
  const body = PROMPTS[w]
  return { text: body === undefined ? `/probe ctl | p1 | p1b | p2 | p3 | p4 | p4e | p5 | p6 | p7 | note <text> | report\nResults file: ${FILE}` : body }
}

export const register: Register = (on) => {
  on('session.start', async ($: any, e: any, next: any) => {
    await $.command.register({ name: 'probe', description: 'Managed-mode probe: /probe ctl|p1..p7|note|report' }).catch((x: unknown) => log($, 'register-failed', { error: String(x) }))
    const st: any = await $.state.get({ plugin: 'engine', key: 'plugins' }).catch(() => undefined)
    const list: { name: string; scope: string; state: string }[] = Array.isArray(st?.value) ? st.value : []
    await log($, 'session-plugins', { listed: Array.isArray(st?.value), count: list.length, guardNames: list.filter((p) => /sec|guard|managed/i.test(p.name)).map((p) => `${p.name}:${p.scope}`) })
    return next(e)
  }).catch(($: any, e: any, next: any) => next(e))
  on('command.run', { command: 'probe' }, probe).catch(() => ({ text: 'The probe failed.' }))

  on('tool.call', { tool: 'Bash' }, toolCall).catch(($: any, e: any, next: any) => next(e))
  on('tool.call', { tool: 'Read' }, toolCall).catch(($: any, e: any, next: any) => next(e))
  on('tool.call', { tool: 'AskUserQuestion' }, toolCall).catch(($: any, e: any, next: any) => next(e))
  on('tool.run', { tool: 'Bash' }, toolRun).catch(($: any, e: any, next: any) => next(e))
  on('tool.check', toolCheck).catch(($: any, e: any, next: any) => next(e))
  on('tool.judge', { tool: 'Bash' }, toolJudge).catch(($: any, e: any, next: any) => next(e))
  on('tool.judge', { tool: 'Edit' }, toolJudge).catch(($: any, e: any, next: any) => next(e))

  // Guard controls: the guard skips these two, so a line here means it is not active in this session.
  on('classic.PostToolUse', async ($: any, e: any, next: any) => (await log($, 'classic-post', { tool: e.tool_name }), next(e))).catch(($: any, e: any, next: any) => next(e))
  on('prompt.compose', async ($: any, e: any, next: any) => (await log($, 'compose'), next(e))).catch(($: any, e: any, next: any) => next(e))

  // Observers.
  on('session.state', async ($: any, e: any, next: any) => (await log($, 'state', { status: e.status, waitingFor: e.waitingFor }), next(e))).catch(($: any, e: any, next: any) => next(e))
  on('turn.start', async ($: any, e: any, next: any) => (await log($, 'turn.start'), next(e))).catch(($: any, e: any, next: any) => next(e))
  on('turn.complete', async ($: any, e: any, next: any) => (await log($, 'turn.complete'), next(e))).catch(($: any, e: any, next: any) => next(e))
  on('prompt.submit', async ($: any, e: any, next: any) => {
    const id = idOf(e.text)
    if (id !== undefined) await log($, 'prompt.submit', { id, origin: e.origin, turnId: e.turnId })
    return next(e)
  }).catch(($: any, e: any, next: any) => next(e))
  on('session.measure', async ($: any, e: any, next: any) => {
    const tokens: number | undefined = e.context?.tokens
    const drop = tokens !== undefined && lastTokens !== undefined && tokens < lastTokens * 0.7
    if (tokens !== lastTokens) await log($, 'measure', { tokens, percent: e.context?.percent, drop })
    if (tokens !== undefined) lastTokens = tokens
    return next(e)
  }).catch(($: any, e: any, next: any) => next(e))
}
