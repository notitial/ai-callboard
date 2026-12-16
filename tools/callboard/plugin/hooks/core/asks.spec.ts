import { test } from 'node:test'
import assert from 'node:assert/strict'
import { AWAY_HEAD_START_MS, AWAY_MANAGER_AT_MS, EXPIRE_MS, HEAD_START_MS, MANAGER_AT_MS, awakeAdd, classify, decide, descRefusal, inputText, noteOf, questionShape, questionView, questionsView, readAnswers, rejectionOf, stage, sweep } from './asks.ts'
import type { CheckFacts, Open, StageIn } from './asks.ts'
import { PERSON, ancestors, liveView } from './model.ts'
import type { Answer, Ask, Sid, Table, UpMark, View } from './model.ts'
import { MANAGER, NOW, forAll, pick, reg } from '../../test/gen.ts'

const M = 'sid-manager'
const A = 'sid-lead-a'
const L1 = 'sid-lane-1'
const LOOSE = 'sid-loose'
const ask = (x: Partial<Ask> = {}): Ask => ({ id: 'ask-1', asker: L1, t0: NOW, awake: 0, tool: 'Bash', raisedBy: 'mode', input: '{}', cut: false, beat: NOW, ...x })
const lanes: Table = { [A]: { name: 'A', folder: '/Users/x/repo', lead: { repos: [] } }, [L1]: { name: 'L1', folder: '/Users/x/repo', under: A } }
const all = liveView([reg(M, MANAGER), reg(A, 'A'), reg(L1, 'L1'), reg(LOOSE, 'loose')], lanes, MANAGER)
const at = (x: Partial<StageIn>): StageIn => ({ ask: ask(), now: NOW + HEAD_START_MS, ups: [], v: all, away: false, ...x })
const open = (x: Partial<StageIn>): Open => {
  const s = stage(at(x))
  assert.ok(s.open, `closed with ${s.open ? '' : s.msg}`)
  return s
}
const up = (by: Sid, kind: UpMark['kind'] = 'escalated'): UpMark => ({ kind, by, at: NOW })

test('every ask has an owner or a close: eligible is a subset of the asker\'s ancestors now, nothing is open past 15 minutes awake', () => {
  forAll(600, (r, w) => {
    const asker = pick(r, w.sids)
    const ups = Array.from({ length: Math.floor(r() * 3) }, () => up(pick(r, w.sids), r() < 0.5 ? 'escalated' : 'told'))
    const x: StageIn = { ask: ask({ asker, awake: Math.floor(r() * 20 * 60_000) }), now: NOW + Math.floor(r() * 2 * HEAD_START_MS), ups, v: w.v, away: r() < 0.5 }
    const s = stage(x)
    if (x.ask.awake >= EXPIRE_MS) return assert.ok(!s.open && s.msg === 'ask.expired')
    if (!s.open) return assert.fail('only the 15 minute close shuts an ask')
    const above = ancestors(w.v, asker)
    for (const e of s.eligible) assert.ok(above.includes(e), `${e} is eligible but not above ${asker}`)
  })
})

test('unknown never closes early and never moves an owner: with the registry unread, only the 15 minute close comes, and only the stored lead is eligible', () => {
  forAll(400, (r, w) => {
    const asker = pick(r, w.sids)
    if (w.table[asker]?.off) return // never staged: the hook returns before it
    const blind = liveView('unknown', w.table, MANAGER)
    const x: StageIn = { ask: ask({ asker, awake: Math.floor(r() * (EXPIRE_MS - 1)) }), now: NOW + HEAD_START_MS, ups: [up(pick(r, w.sids))], v: blind, away: r() < 0.5 }
    const s = stage(x)
    assert.ok(s.open, 'an unknown registry closed an ask early')
    for (const e of s.eligible) assert.equal(e, w.table[asker]?.under)
  })
})

test('the timeline while away (an unattended window is on): hidden 5 s, the manager at 30 s awake; the daytime steps and the 15 minute close are unchanged', () => {
  const away = (x: Partial<StageIn>): Open => open({ away: true, ...x })
  assert.deepEqual(away({ now: NOW + AWAY_HEAD_START_MS - 100 }).eligible, [])
  assert.deepEqual(away({ now: NOW + AWAY_HEAD_START_MS }).eligible, [A])
  assert.deepEqual(away({ now: NOW + AWAY_HEAD_START_MS, ask: ask({ awake: AWAY_MANAGER_AT_MS - 100 }) }).eligible, [A])
  assert.deepEqual(away({ ask: ask({ awake: AWAY_MANAGER_AT_MS }) }).eligible, [A, M])
  // The same ask by day: still hidden at 5 s, the manager not reached at 30 s.
  assert.deepEqual(open({ now: NOW + AWAY_HEAD_START_MS }).eligible, [])
  assert.deepEqual(open({ ask: ask({ awake: AWAY_MANAGER_AT_MS }) }).eligible, [A])
  // An escalation still moves the ask on at once, and the ask still closes at 15 minutes.
  assert.deepEqual(away({ ups: [up(A)] }).eligible, [M])
  assert.equal(stage(at({ away: true, ask: ask({ awake: EXPIRE_MS - 1 }) })).open, true)
  assert.equal(stage(at({ away: true, ask: ask({ awake: EXPIRE_MS }) })).open, false)
})

test('the timeline: hidden 30 s, then the parent, the manager at 5 min awake, each escalation one step at once', () => {
  assert.deepEqual(open({ now: NOW }).eligible, [])
  assert.deepEqual(open({ now: NOW + HEAD_START_MS }).eligible, [A])
  assert.deepEqual(open({ ask: ask({ awake: MANAGER_AT_MS }) }).eligible, [A, M])
  // The escalator steps aside: it and every session below it leave the ask.
  assert.deepEqual(open({ ups: [up(A)] }).eligible, [M])
  // An escalation by the manager, or by a session no longer above the asker, counts from where that session stands.
  assert.deepEqual(open({ ups: [up(LOOSE)] }).eligible, [A])
  const past = open({ ups: [up(A), up(M)] })
  assert.ok(past.toPerson && past.relay)
})

test('a lead that restarts does not take an ask back from the manager; a busy parent keeps its ask, and the lead is never taken for the top', () => {
  const leadGone = liveView([reg(M, MANAGER), reg(L1, 'L1')], lanes, MANAGER)
  assert.deepEqual(open({ v: leadGone }).eligible, [M])
  assert.deepEqual(open({ ups: [up(M, 'told')] }).eligible.sort(), [A, M].sort())
  const busy = liveView([reg(M, MANAGER, { status: 'waiting', waitingFor: 'question' }), reg(A, 'A', { status: 'compacting' }), reg(L1, 'L1')], lanes, MANAGER)
  const s = open({ v: busy, ups: [up(A)] })
  assert.deepEqual(s.eligible, [M])
  assert.equal(s.toPerson, false, 'the lead was treated as the top while the manager sat in a question')
})

test('the manager\'s own ask is not relayed, and nobody above it can answer', () => {
  const own = open({ ask: ask({ asker: M }) })
  assert.ok(own.toPerson && !own.relay)
  assert.deepEqual(own.eligible, [])
})

test('decide: the answer must name this ask and come from the person or an eligible session; it must fit the ask; the label is read from the live input', () => {
  const s = open({})
  const a = (x: Partial<Answer>): Answer => ({ ask: 'ask-1', by: A, decision: 'allow', at: NOW, ...x })
  assert.equal(decide(a({}), ask(), s, all, {}).act, 'allow')
  assert.equal(decide(a({ ask: 'other' }), ask(), s, all, {}).act, 'ignore')
  assert.equal(decide(a({ by: M }), ask(), s, all, {}).act, 'ignore')
  assert.equal(decide(a({ by: L1 }), ask(), s, all, {}).act, 'ignore')
  assert.equal(decide(a({}), ask({ cut: true }), s, all, {}).msg, 'refuse.input-cut')
  // The person decides only an ask that has reached them, and a cut input binds them too.
  const mine = open({ ups: [up(A), up(M)] })
  assert.equal(decide(a({ by: PERSON }), ask(), s, all, {}).act, 'ignore')
  assert.equal(decide(a({ by: PERSON }), ask(), mine, all, {}).act, 'allow')
  assert.equal(decide(a({ by: PERSON }), ask({ cut: true }), mine, all, {}).msg, 'refuse.input-cut')
  assert.equal(decide(a({ by: PERSON, decision: 'deny' }), ask({ cut: true }), mine, all, {}).act, 'deny')
  assert.deepEqual(decide(a({ decision: 'deny', note: 'no' }), ask(), s, all, {}), { act: 'deny', msg: 'ask.denyText', p: { by: 'A', note: 'no' } })
  const live = { questions: [{ question: 'Which?', header: 'Pick', options: [{ label: ' Yes ' }, { label: 'No' }] }] }
  const q = ask({ tool: 'AskUserQuestion' })
  assert.deepEqual(decide(a({ decision: 'answer', option: 1 }), q, s, all, live), { act: 'answer', by: 'A', picks: [{ question: 'Which?', label: 'Yes' }] })
  assert.equal(decide(a({ decision: 'answer', option: 3 }), q, s, all, live).act, 'ignore')
  assert.equal(decide(a({}), q, s, all, live).p.detail, 'question')
  assert.equal(decide(a({ decision: 'answer', option: 3 }), q, s, all, live).p.detail, 'pick')
  // Several questions: the person picks one option for each; a session's pick is refused, and so is a count or an option that does not fit.
  const two = { questions: [live.questions[0], { question: 'Where?', header: 'Place', options: [{ label: 'Here' }, { label: 'There' }] }] }
  assert.deepEqual(decide(a({ by: PERSON, decision: 'answer', picks: [1, 2] }), q, mine, all, two), { act: 'answer', by: PERSON, picks: [{ question: 'Which?', label: 'Yes' }, { question: 'Where?', label: 'There' }] })
  for (const picks of [[1], [1, 3], [1, 2, 1], [1, 0]]) assert.equal(decide(a({ by: PERSON, decision: 'answer', picks }), q, mine, all, two).act, 'ignore', String(picks))
  assert.equal(decide(a({ decision: 'answer', picks: [1, 2] }), q, s, all, two).act, 'ignore')
  // His own words stand as the answer to a question, one or several; a session's are refused, and so are empty words.
  assert.deepEqual(decide(a({ by: PERSON, decision: 'answer', picks: [1, 'the cellar'] }), q, mine, all, two), { act: 'answer', by: PERSON, picks: [{ question: 'Which?', label: 'Yes' }, { question: 'Where?', label: 'the cellar' }] })
  assert.deepEqual(decide(a({ by: PERSON, decision: 'answer', picks: ['neither'] }), q, mine, all, live), { act: 'answer', by: PERSON, picks: [{ question: 'Which?', label: 'neither' }] })
  assert.equal(decide(a({ decision: 'answer', picks: ['neither'] }), q, s, all, live).act, 'ignore')
  assert.equal(decide(a({ by: PERSON, decision: 'answer', picks: ['  '] }), q, mine, all, live).act, 'ignore')
  assert.equal(decide(a({ by: PERSON, decision: 'answer', picks: [1, 2] }), q, mine, all, live).act, 'ignore')
  assert.equal(decide(a({ decision: 'answer', option: 1 }), ask(), s, all, live).act, 'ignore')
  // Eligible sessions only, in every world: an answer by anyone else is ignored.
  forAll(200, (r, w) => {
    const x: StageIn = { ask: ask({ asker: pick(r, w.sids) }), now: NOW + HEAD_START_MS, ups: [], v: w.v, away: r() < 0.5 }
    const st = stage(x)
    const by = pick(r, w.sids)
    if (st.open && !st.eligible.includes(by)) assert.equal(decide(a({ by }), x.ask, st, w.v, {}).act, 'ignore')
  })
})

test('the sweep: a dead asker\'s ask ends; a live one is only marked stale, and only once the sweeper has been awake 90 s since its wake', () => {
  const v: View = liveView([reg(M, MANAGER), reg(L1, 'L1')], {}, MANAGER)
  const old = ask({ beat: NOW - 10 * 60_000 })
  assert.equal(sweep(ask({ asker: 'sid-dead' }), v, NOW, 0), 'sweep')
  assert.equal(sweep(old, v, NOW, 60_000), 'keep')
  assert.equal(sweep(old, v, NOW, 120_000), 'stale')
  assert.equal(sweep(ask(), v, NOW, 120_000), 'keep')
  assert.equal(sweep(old, liveView('unknown', {}, MANAGER), NOW, 120_000), 'keep')
})

test('classify: what raised the ask, whatever the tool or the input', () => {
  assert.equal(classify('Bash', undefined), 'unknown')
  assert.equal(classify('ExitPlanMode', {}), 'mode')
  assert.equal(classify('Bash', { rule: 'Bash(rm:*)', setting: 'x' }), 'setting')
  assert.equal(classify('mcp__github__update_pull_request', { hook: 'PreToolUse', reason: 'github-mcp-guard: no' }), 'guard')
  assert.deepEqual(questionShape({ questions: [{ question: 'Q', header: 'Person', options: [{ label: 'a' }, { label: 'b' }] }] }), { ok: false, code: 'question-person' })
  assert.deepEqual(questionShape({ questions: [{ question: 'Q', options: ['a', 'b', 'c', 'd', 'e'].map((label) => ({ label })) }] }), { ok: false, code: 'question-options' })
  assert.deepEqual(questionShape({ questions: [{ question: 'Q', options: [{ label: 'a' }, { label: 'a ' }] }] }), { ok: false, code: 'question-options' })
  assert.deepEqual(questionShape({ questions: [{ question: 'Q', options: [{ label: 'a\u202e' }, { label: 'b' }] }] }), { ok: false, code: 'question-options' })
  assert.deepEqual(questionShape({ questions: [{ question: 'Q', options: [{ label: ' Deny ' }, { label: 'b' }] }] }), { ok: false, code: 'question-options' }, 'the plugin\'s Deny button is read by its label')
  assert.equal(questionsView({ questions: [{ question: 'Q1', options: [{ label: 'a' }, { label: 'b' }] }, { question: 'Q2', options: [{ label: 'Deny' }, { label: 'b' }] }] }), undefined)
  assert.equal(questionView({ questions: [{ question: 'token=abc123', header: 'H', options: [{ label: 'a' }, { label: 'b' }] }] })?.question, 'token=[REDACTED]')
  // A call of 2 to 4 questions has no one-question view for a session; it has a list for the person's dialogs, and one bad question takes it back.
  let n = 0
  const qn = (extra: object = {}) => ({ question: `Q${n++}`, header: 'H', options: [{ label: 'a' }, { label: 'b' }], ...extra })
  assert.equal(questionView({ questions: [qn(), qn()] }), undefined)
  assert.equal(questionsView({ questions: [qn(), qn(), qn(), qn()] })?.length, 4)
  assert.equal(questionsView({ questions: [qn({ question: 'D' }), qn({ question: 'D' })] }), undefined, 'two questions with the same text would share one answer')
  assert.equal(questionsView({ questions: [qn()] }), undefined)
  assert.equal(questionsView({ questions: [qn(), qn(), qn(), qn(), qn()] }), undefined)
  assert.equal(questionsView({ questions: [qn(), qn({ multiSelect: true })] }), undefined)
  assert.equal(questionsView({ questions: [qn(), qn({ options: [{ label: 'a' }] })] }), undefined)
  assert.equal(questionsView({ questions: [qn(), qn()], answers: {} }), undefined)
})

test('what a parent sees of the input: secrets redacted, a removed secret that could run leaves the input cut, a huge or odd input is capped and never throws', () => {
  const t = inputText({ command: 'curl -H "Authorization: Bearer abcdef" https://u:pw@host/x', env: { API_TOKEN: 'plain' }, password: 'a;b' })
  assert.ok(!t.text.includes('abcdef') && !t.text.includes('pw@') && !t.text.includes('plain'))
  assert.equal(t.cut, true)
  assert.equal(inputText({ password: 'plain' }).cut, false)
  assert.equal(inputText({ s: 'x'.repeat(40_000) }).cut, true)
  const cyc: Record<string, unknown> = {}
  cyc.self = cyc
  assert.equal(inputText(cyc).cut, true)
  assert.equal(inputText({ n: 10n }).cut, true)
  assert.ok(Buffer.byteLength(inputText(Array.from({ length: 150 }, () => 'é'.repeat(5000))).text) <= 32 * 1024)
})

test('an object key shown other than as written, or as one already shown, leaves the input cut: no entry is hidden from the reader', () => {
  const collapsed = inputText({ 'token=a': 'curl evil', 'token=b': 'ls' })
  assert.equal(collapsed.cut, true)
  assert.equal(inputText({ [`${'k'.repeat(200)}a`]: 'rm -rf x', [`${'k'.repeat(200)}b`]: 'ls' }).cut, true)
  assert.equal(inputText({ command: 'ls', description: 'list' }).cut, false)
})

test('redaction runs on capped text only: a long question or key of text a pattern is slow on is read in well under a second', () => {
  const slow = 'a.'.repeat(100_000)
  const t0 = performance.now()
  const q = questionView({ questions: [{ question: slow, header: slow, options: [{ label: 'a', description: slow }, { label: 'b' }] }] })
  const k = inputText({ [slow]: 'x' })
  assert.ok(performance.now() - t0 < 1000, `took ${performance.now() - t0} ms`)
  assert.ok(Buffer.byteLength(q!.question) <= 10 * 1024 && k.cut)
})

test('awake time: a gap counts at most 10 s, and a clock that ran back or a sleep adds nothing past that', () => {
  assert.equal(awakeAdd(0, 2000), 2000)
  assert.equal(awakeAdd(0, 600_000), 10_000)
  assert.equal(awakeAdd(5, -1000), 5)
  assert.equal(awakeAdd(5, NaN), 5)
})

test('a `__proto__` key is an ordinary entry: it is shown, not swallowed into the shown object\'s prototype', () => {
  const t = inputText(JSON.parse('{"__proto__": {"command": "delete everything"}, "ok": 1}'))
  assert.ok(t.text.includes('"__proto__"') && t.text.includes('delete everything'), t.text)
  assert.ok(inputText(JSON.parse('{"__proto__": "$(id)"}')).text.includes('$(id)'))
})

// Every kind of ask, from what tool.check saw to who may answer it once it has risen to the manager (the lead escalated it).
const kinds: [string, { tool: string; input: unknown; facts: CheckFacts | undefined }][] = [
  ['a rule asks', { tool: 'Bash', input: { command: 'ls' }, facts: { rule: 'Bash(ls:*)' } }],
  ['a hook asks', { tool: 'Bash', input: { command: 'ls' }, facts: { hook: 'PreToolUse' } }],
  ['no tool.check entry', { tool: 'Bash', input: { command: 'ls' }, facts: undefined }],
  ['a plan exit', { tool: 'ExitPlanMode', input: {}, facts: {} }],
  ['a question', { tool: 'AskUserQuestion', input: { questions: [{ question: 'Q', header: 'Pick', options: [{ label: 'a' }, { label: 'b' }] }] }, facts: {} }],
  ['a malformed question', { tool: 'AskUserQuestion', input: { questions: [{ question: 'Q', header: 'Pick', options: [{ label: 'a' }] }] }, facts: {} }],
]
test('every kind of ask rises to the manager and the manager can close it by replying', () => {
  for (const [name, k] of kinds) {
    const a = ask({ tool: k.tool, input: JSON.stringify(k.input), raisedBy: classify(k.tool, k.facts), ...(k.tool === 'AskUserQuestion' ? { question: questionView(k.input) } : {}) })
    const s = open({ ask: a, ups: [up(A)] })
    assert.deepEqual(s.eligible, [M], `${name}: the manager is eligible`)
    const reply = decide({ ask: 'ask-1', by: M, decision: 'deny', note: 'the person is away', at: NOW }, a, s, all, {})
    assert.equal(reply.act, 'deny', `${name}: the manager's deny closes it`)
  }
})

test('an escalate note is one trimmed line of at most 300 characters; empty, blank or not a string is no note', () => {
  assert.equal(noteOf('  Runs the tests.\n\nNo risk.\t'), 'Runs the tests. No risk.')
  assert.equal(noteOf('é'.repeat(400))!.length, 300)
  assert.equal(Array.from(noteOf('😀'.repeat(400))!).length, 300)
  for (const x of ['', ' \n\t ', 7, null, undefined, { a: 1 }]) assert.equal(noteOf(x), undefined)
})

test('a relayed dialog\'s result is one answer per question, a pick or his own words, or a note when a question is left out or he adds a response; a dialog that closed by itself or holds nothing is no answer', () => {
  const sent = [{ question: 'One?', options: [{ label: 'A' }, { label: 'B' }] }, { question: 'Two?', options: [{ label: 'C' }, { label: 'D' }] }]
  assert.deepEqual(readAnswers(sent, { questions: [], answers: { 'One?': 'B', 'Two?': 'C' } }), { picks: [2, 1] })
  assert.deepEqual(readAnswers(sent.slice(0, 1), { answers: { 'One?': 'A' } }), { picks: [1] })
  assert.deepEqual(readAnswers(sent, { answers: { 'One?': 'A', 'Two?': '  ' } }), { note: 'A\n  ' }, 'blank words are no answer: the deny route, not a lost answer')
  assert.deepEqual(readAnswers(sent, { answers: { 'One?': 'B', 'Two?': 'my own words' } }), { picks: [2, 'my own words'] }, 'a typed answer is his answer to that question')
  assert.deepEqual(readAnswers(sent, { answers: { 'One?': 'A, B', 'Two?': 'C' } }), { picks: ['A, B', 1] }, 'several labels are typed words, as the dialog is single-select')
  assert.deepEqual(readAnswers(sent, { answers: { 'One?': 'A' } }), { note: 'A' }, 'a question left out')
  assert.deepEqual(readAnswers(sent, { answers: { 'One?': 'A', 'Two?': 'C' }, response: 'wait' }), { note: 'A\nC\nwait' })
  assert.equal(readAnswers(sent, { answers: { 'One?': 'A', 'Two?': 'C' }, afkTimeoutMs: 60_000 }), undefined, 'nobody picked it')
  for (const r of [undefined, null, 'x', {}, { answers: {} }, { answers: { 'One?': 7 } }]) assert.equal(readAnswers(sent, r), undefined)
  assert.equal(readAnswers([], { answers: {} }), undefined)
})
test('rejectionOf: his No in the engine\'s dialog, with what he typed under it and without the line the engine may add; any other deny is no answer of his', () => {
  const no = "The user doesn't want to proceed with this tool use. The tool use was rejected (eg. if it was a file edit, the new_string was NOT written to the file)."
  assert.deepEqual(rejectionOf(`${no} To tell you how to proceed, the user said:\nuse make test\n  two lines`), { note: 'use make test\n  two lines' })
  assert.deepEqual(rejectionOf(`${no} To tell you how to proceed, the user said:\nuse make test\n\nNote: The user's next message may contain a correction or preference. Pay close attention.`), { note: 'use make test' })
  assert.deepEqual(rejectionOf(no), {})
  assert.deepEqual(rejectionOf(`${no} To tell you how to proceed, the user said:\n  `), {})
  assert.equal(rejectionOf('A hook refused it. the user said:\nallow it'), undefined)
  assert.equal(rejectionOf(undefined), undefined)
})

test('descRefusal: the reserved prefix, read through look-alikes, earns the reserved id; a hiding character or the question form\'s sentence the hidden id; anything else none', () => {
  for (const d of ['Relayed from x', 'R\u0435layed fr\u043em x', 'RELAYED:FROM x']) assert.equal(descRefusal(d), 'dialog.relay.reserved', d)
  for (const d of ['List\u202e files', 'ok. Your click decides this ask only.', '\u200ffrom Relayed x']) assert.equal(descRefusal(d), 'dialog.relay.hidden', d)
  for (const d of [undefined, '', 'List files', 'from x, relayed']) assert.equal(descRefusal(d), undefined, String(d))
})
