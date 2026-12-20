// What the person and a parent session see: the status page, the lane table, prompt_list and the dialogs. Pure: every
// string comes from `T`. Trust rules held here: text a session wrote (an ask's input, a name, a folder) is escaped before it reaches a text (`<` and invisible characters
// become escapes, so nothing closes a frame, hides text or reorders it); an input whose printed form had to be cut is reported cut, so no session may allow it.
import { capBytes } from './core/asks.ts'
import type { Ask, Capability, Question, Sid } from './core/model.ts'
import type { StatusRow, UiColumn, UiState } from './core/msg.ts'
import { esc, escBlock, escCell, T } from './texts.ts'

export const PRINT_CAP = 32 * 1024
const two = (n: number): string => String(n).padStart(2, '0')
// A time as the person reads it, with its date.
const clock = (t: number): string => `${two(new Date(t).getHours())}:${two(new Date(t).getMinutes())}`
export const stamp = (t: number): string => `${new Date(t).getFullYear()}-${two(new Date(t).getMonth() + 1)}-${two(new Date(t).getDate())} ${clock(t)}`
export const RULES_CAP = 8 * 1024
// What one dialog is trusted to show whole.
const DIALOG_CAP = 4 * 1024
// The text as printed: escaped, then cut to `max` bytes. cut: what is shown is not the whole.
export const printed = (s: string, max: number): { text: string; cut: boolean } => capBytes(escBlock(s), max)

export const statusPage = (rows: readonly StatusRow[]): string => `${T['ui.status.head']({})}\n\n| | |\n|---|---|\n${rows.map((r) => T['ui.status.row'](r)).join('\n')}`

// ---- the lane table: /callboard lanes and lane_list ----
// sid and parentSid (a session id, PERSON, or null) order the table (see `tree`); the name is for display and is not unique. Neither is a column. The usage figures are the engine's own; a figure that is absent or not a number reads `-`.
export type LaneRow = { sid: Sid; name: string; role: Capability | 'conductor'; label?: string; state: UiState; parentSid: Sid | null; folder: string; context?: number; fiveHour?: number; sevenDay?: number; cost?: number; readAgeMin?: number }
const COLS: readonly UiColumn[] = ['name', 'role', 'state', 'folder', 'context', 'fiveHour', 'sevenDay', 'cost', 'read']
const line = (v: readonly string[]): string => `| ${v.map(escCell).join(' | ')} |`
const num = (n: number | undefined, f: (n: number) => string): string => (n !== undefined && Number.isFinite(n) ? f(n) : '-')

// The rows as a tree, joined by session id (two sessions can share a name): a row whose parent is not listed starts a branch, and each row's children follow it, one `↳` deeper. A glyph, not spaces, which a table collapses.
// Every row is placed once, so a parent that points back at its own child cannot loop; the rows of such a cycle come last.
function tree(rows: readonly LaneRow[]): { row: LaneRow; depth: number }[] {
  const out: { row: LaneRow; depth: number }[] = []
  const placed = new Set<LaneRow>()
  const place = (row: LaneRow, depth: number): void => {
    if (placed.has(row)) return
    placed.add(row)
    out.push({ row, depth })
    for (const c of rows) if (c.parentSid === row.sid) place(c, depth + 1)
  }
  for (const r of rows) if (!rows.some((p) => p.sid === r.parentSid)) place(r, 0)
  for (const r of rows) place(r, 0)
  return out
}
const folderName = (f: string): string => ((n) => (n === undefined ? '-' : `../${n}`))(f.split('/').filter((s) => s !== '').at(-1))

export function lanesTable(rows: readonly LaneRow[]): string {
  if (rows.length === 0) return T['ui.lanes.none']({})
  const cells = ({ row: r, depth }: { row: LaneRow; depth: number }): Record<UiColumn, string> => ({
    name: depth === 0 ? r.name : `${'↳'.repeat(depth)} ${r.name}`, role: r.label ?? T[`ui.role.${r.role}`]({}), state: T[`ui.state.${r.state}`]({}), folder: folderName(r.folder),
    context: num(r.context, (n) => `${Math.round(n / 1000)}k`), fiveHour: num(r.fiveHour, (n) => `${Math.round(n)}%`), sevenDay: num(r.sevenDay, (n) => `${Math.round(n)}%`),
    cost: num(r.cost, (n) => `$${n.toFixed(2)}`), read: num(r.readAgeMin, (n) => `${Math.round(n)}m`),
  })
  const body = tree(rows).map((r) => ((c) => line(COLS.map((k) => c[k])))(cells(r)))
  return [T['ui.lanes.head']({}), '', line(COLS.map((c) => T[`ui.col.${c}`]({}))), line(COLS.map(() => '---')), ...body, '', T['ui.usage.footnote']({})].join('\n')
}

// ---- prompt_list: the standing rules first, then the asks ----
// asker: the asker's name. An ask whose input had to be cut to print reads as cut.
export type AskView = { ask: Ask; asker: string; ageMin: number }
export function promptList(rules: string | null | undefined, asks: readonly AskView[]): string {
  const r = rules === null || rules === undefined ? undefined : printed(rules, RULES_CAP)
  const blocks = asks.map(({ ask: a, asker, ageMin }) => {
    const p = printed(a.input, PRINT_CAP)
    return T['ui.ask']({ id: a.id, asker, tool: a.tool, ageMin, raisedBy: a.raisedBy, input: p.text, cut: a.cut || p.cut, question: a.question })
  })
  const head = rules === undefined ? [] : [r === undefined ? T['ui.rules.none']({}) : T['ui.rules']({ rules: r.text, cut: r.cut })]
  return [...head, ...(blocks.length > 0 ? blocks : [T['ui.asks.none']({})])].join('\n\n')
}

// ---- the dialogs: a header, a question and buttons. The adapter maps a click by its label; only a dialog that offers Allow can allow, and anything else is a deny ----
export type DialogSpec = { header: string; question: string; options: { label: string }[] }
const yesNo = (): { label: string }[] => [{ label: T['dialog.yes']({}) }, { label: T['dialog.no']({}) }]
// end: passed only when it is sooner than the default, and always within 24 hours, so its clock time names one moment.
export const goDialog = (text: string, end?: number): DialogSpec => ({ header: T['dialog.go.header']({}), question: T['dialog.go.question']({ text, ...(end === undefined ? {} : { end: clock(end) }) }), options: yesNo() })
export const stopDialog = (name: string): DialogSpec => ({ header: T['dialog.stop.header']({}), question: T['dialog.stop.question']({ name }), options: yesNo() })
// The relay's dialogs for one tool ask, in plain text (the tool shows no markdown), in the order they are put: one line saying who wants what, then the body, which is the
// dialog's last text, so no line of it can pass for callboard's. Every dialog but the last leads on to the next (Show full, Next) or denies, and only the last offers Allow,
// so nobody allows before the whole body was shown, but for one case: the manager's note comes first and offers Allow itself when the body fits one dialog. A long body
// opens with its first lines, and one past DIALOG_CAP is then shown in parts, which joined are the whole body (but for the … at a cut inside a line). An ask that was cut (its own finding, or an input that is not
// JSON, such as an ask file written by hand) is one dialog with Deny alone, as `decide` refuses its allow.
const PREVIEW_LINES = 8
const PREVIEW_CHARS = 600
const WANT_CHARS = 80
const json = (s: string): unknown => { try { return JSON.parse(s) } catch { return undefined } }
const fields = (input: string): Record<string, unknown> => ((i) => (i !== null && typeof i === 'object' && !Array.isArray(i) ? (i as Record<string, unknown>) : {}))(json(input))
const clip = (s: string, max: number): string => ((cs) => (cs.length <= max ? s : `${cs.slice(0, max - 1).join('').trimEnd()}…`))(Array.from(s))
// What the ask wants, in one line: a Bash ask in the asker's own words (saidOf), any other from its input, each value on one line and cut short. The body below it is what counts.
type Value = (key: string, none?: string) => string
const edit = (v: Value): string => `edit ${v('file_path')}`
const WANTS: Record<string, (v: Value) => string> = {
  Read: (v) => `read ${v('file_path')}`, Write: (v) => `write ${v('file_path')}`, Edit: edit, MultiEdit: edit, NotebookEdit: (v) => `edit ${v('notebook_path')}`,
  Grep: (v) => `search ${v('path', '.')} for ${v('pattern')}`, Glob: (v) => `find files matching ${v('pattern')}`, WebFetch: (v) => `fetch ${v('url')}`, WebSearch: (v) => `search the web for ${v('query')}`,
}
function wantOf(tool: string, input: string, by: string | undefined): string {
  const f = fields(input)
  if (tool === 'Bash') return saidOf(f.description, by)?.replace(/\.$/, '').replace(/^[A-Z](?![A-Z])/, (c) => c.toLowerCase()) || 'run a command'
  const mcp = /^mcp__(.+?)__(.+)$/.exec(tool)
  const use = `use ${mcp ? `${mcp[2]} of ${mcp[1]}` : tool}`
  if (!Object.hasOwn(WANTS, tool)) return use
  let missing = false
  const line = WANTS[tool]!((key, none = '') => {
    const s = (typeof f[key] === 'string' ? clip((f[key] as string).replace(/\s+/g, ' ').trim(), WANT_CHARS) : '') || none
    missing ||= s === ''
    return s
  })
  return missing ? use : line
}
// What the person reads of the input: a Bash command as it is written when the input holds nothing else but its description, else the whole input, whose strings carry a line
// break as \n. A client may draw a line break as a space, so each one in the command is marked at the end of its line (a mark of its own in the command is an escape): no line
// joins the one before it unseen, and the dialog's own text has no mark. A command with two blank lines in a row, which could push a line out of sight,
// shows the whole input too. Escaped line by line (not escBlock, which would drop a carriage return unseen).
const BREAK = '\u21b5'
const BLANK_RE = /^[\s\p{Cf}\p{Default_Ignorable_Code_Point}\u2800]*$/u
function bodyOf(tool: string, input: string): string {
  const f = fields(input)
  const lines = tool === 'Bash' && typeof f.command === 'string' && Object.keys(f).every((k) => k === 'command' || k === 'description') ? f.command.split('\n') : undefined
  if (lines === undefined || lines.some((l, i) => i > 0 && BLANK_RE.test(l) && BLANK_RE.test(lines[i - 1]!))) return input.split('\n').map(esc).join('\n')
  return lines.map((l) => esc(l).replaceAll(BREAK, '\\u21b5')).join(` ${BREAK}\n`)
}
// The body in parts of at most DIALOG_CAP bytes, cut after the last line break in a part's second half, else at a character.
function partsOf(body: string): string[] {
  const b = new TextEncoder().encode(body)
  const out: string[] = []
  for (let i = 0, to = 0; i < b.length || out.length === 0; i = to) {
    to = Math.min(i + DIALOG_CAP, b.length)
    while (to < b.length && (b[to]! & 0xc0) === 0x80) to--
    const nl = to < b.length ? b.lastIndexOf(10, to - 1) : -1
    if (nl >= i + DIALOG_CAP / 2) to = nl + 1
    out.push(new TextDecoder().decode(b.slice(i, to)))
  }
  return out
}
// The first lines of a long or cut body and what it comes to in all (a cut one's size is not known), or undefined for a body short enough to show at once.
function previewOf(body: string, cut: boolean): string | undefined {
  const [lines, size] = [body.split('\n'), Array.from(body).length]
  if (!cut && lines.length <= PREVIEW_LINES && size <= PREVIEW_CHARS) return undefined
  const head = Array.from(lines.slice(0, PREVIEW_LINES).join('\n')).slice(0, PREVIEW_CHARS).join('')
  return `${head}\n…${cut ? '' : lines.length > PREVIEW_LINES ? ` (${lines.length} lines)` : ` (${size} characters)`}`
}
// note: the manager's own (at most 300 characters, noteOf); by: the manager's plain name. The note's dialog may be allowed with the command out of view, so it holds the
// asker's name and the note, and nothing of the ask's own input.
export function relayDialogs(asker: string, ask: { tool: string; input: string; cut: boolean }, by?: string, note?: string): DialogSpec[] {
  const cut = ask.cut || json(ask.input) === undefined
  const want = wantOf(ask.tool, ask.input, by)
  const body = bodyOf(ask.tool, ask.input)
  const dialog = (question: string, ...buttons: ('allow' | 'show' | 'next' | 'deny')[]): DialogSpec => ({ header: T['dialog.relay.header']({}), question, options: buttons.map((b) => ({ label: T[`dialog.${b}`]({}) })) })
  const preview = previewOf(body, cut)
  if (cut) return [dialog(T['dialog.relay.question']({ asker, want, body: preview! }), 'deny')]
  const parts = partsOf(body)
  const [n, one] = [parts.length, parts.length === 1]
  // A cut inside a line is marked on both sides, so the rest of that line does not read as a line of its own (a comment, say).
  const mid = (k: number): string => (parts[k]?.endsWith('\n') === false && k + 1 < n ? '…' : '')
  const full = parts.map((p, k) => dialog(T['dialog.relay.question']({ asker, want, body: `${mid(k - 1)}${p}${mid(k)}`, ...(one ? {} : { part: { k: k + 1, n } }) }), k + 1 < n ? 'next' : 'allow', 'deny'))
  if (note !== undefined) return [dialog(T['dialog.relay.note']({ asker, note: printed(note, DIALOG_CAP).text }), ...(one ? ['allow' as const] : []), 'show', 'deny'), ...full]
  return preview === undefined ? full : [dialog(T['dialog.relay.question']({ asker, want, body: preview }), 'show', 'deny'), ...full]
}

// The characters the asker's words may hold: printable ASCII, and typographic marks that spell no name (en and em dash, curly quotes, ellipsis, right arrow). Any other
// (a letter outside ASCII, which may be a look-alike, a combining mark, a wide glyph, a control) drops the words.
const TYPOGRAPHIC = [0x2013, 0x2014, 0x2018, 0x2019, 0x201c, 0x201d, 0x2026, 0x2192].map((c) => String.fromCodePoint(c))
const sayable = (c: string): boolean => (c >= ' ' && c <= '~') || TYPOGRAPHIC.includes(c)
// The asker's own description as its dialog's line shows it, or undefined: not a string, a character sayable() refuses (a line break included, so it stays on that line), or a
// plain mention of the manager ("manager" or the manager's plain name, by, read by its letters and digits with i, 1 and | as l and 0 as o): the words stand on callboard's own
// line, so one such as "approved by the manager" could pass for a word that the manager approved or checked the command. That last drop is a best-effort filter: no list on free
// text is complete. What attributes the words to the asker is its name before them.
const fold = (s: string): string => s.toLowerCase().replace(/[^a-z0-9|]/g, '').replace(/[i1|]/g, 'l').replace(/0/g, 'o')
const saidOf = (d: unknown, by: string | undefined): string | undefined => {
  if (typeof d !== 'string' || !Array.from(d).every(sayable)) return undefined
  const f = fold(d)
  return ['manager', ...(by === undefined ? [] : [fold(by)])].some((w) => f.includes(w)) ? undefined : clip(d.replace(/ +/g, ' ').trim(), WANT_CHARS)
}

// ---- what the relay puts to the person: the input of an AskUserQuestion it calls in the manager's session (engine/relay.ts) ----
export type AskQuestion = { question: string; header: string; options: { label: string; description: string }[]; multiSelect: false }
const HEADER_MAX = 12
// A dialog as one question. The tool takes 2 to 4 options, so a lone Deny gets Leave it beside it, which writes nothing.
export function askOf(spec: DialogSpec): AskQuestion[] {
  const options = spec.options.length < 2 ? [...spec.options, { label: T['dialog.leave']({}) }] : spec.options
  return [{ question: spec.question, header: spec.header, options: options.map((o) => ({ label: o.label, description: '' })), multiSelect: false }]
}
// The asker's own questions in one dialog, as the asker saw them: each question opens with the asker's name, and every text is escaped. A text whose escaped form is past what a
// dialog shows whole makes it undefined, and the ask then gets one dialog with Deny alone (relayDialogs). The answer maps back by position, so the escaped labels need not match the asker's; it
// is read by label and by question, so escaped labels of one question, or questions, that come out the same make it undefined too.
export function mirrorOf(asker: string, qs: readonly Question[]): AskQuestion[] | undefined {
  if (qs.some((q) => [q.header, q.question, ...q.options.flatMap((o) => [o.label, o.description ?? ''])].some((s) => printed(s, DIALOG_CAP).cut))) return undefined
  const sent = qs.map((q): AskQuestion => ({ question: T['dialog.relay.asks']({ asker, question: q.question }), header: esc(q.header).slice(0, HEADER_MAX), options: q.options.map((o) => ({ label: esc(o.label), description: esc(o.description ?? '') })), multiSelect: false }))
  const distinct = (xs: string[]) => new Set(xs).size === xs.length
  return distinct(sent.map((q) => q.question)) && sent.every((q) => distinct(q.options.map((o) => o.label))) ? sent : undefined
}
