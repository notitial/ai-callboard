import { test } from 'node:test'
import assert from 'node:assert/strict'
import { HOME, MIN, T0, V2, as, peer, tiers } from '../../test/fake.ts'
import type { Ask } from '../core/model.ts'
import { permissionRequest } from './ask-hook.ts'
import { mem } from './mem.ts'
import { relayTick } from './relay.ts'
import { getView, readAnswer, readAsks, writeAsk, writeGo } from './store.ts'
import { postToolHook } from './tick.ts'
import { answerAsk, goRequestCall, goStatusCall, promptAnswerCall, promptListCall } from './tools-ask.ts'

type F = ReturnType<typeof tiers>
type R = { result?: string; deny?: string }
const noop = Object.assign(async () => ({}), { signal: undefined })
const call = (g: ReturnType<typeof peer>, fn: typeof promptListCall, input: object = {}, extra: object = {}) => as(() => fn(g.$, { ...input, ...extra }, noop)) as Promise<R>
const ID = 'ab12cd34ef'
const mk = (over: Partial<Ask> = {}): Ask => ({ id: ID, asker: 'sid-me', t0: T0 - 40_000, awake: 40_000, tool: 'Bash', raisedBy: 'unknown', input: '{"command":"make"}', cut: false, beat: T0, ...over })
const QUESTION = { header: 'Pick', question: 'Which branch?', options: [{ label: 'main' }, { label: 'dev' }] }
function world(over: Partial<Ask> = {}) {
  const f = tiers()
  f.h.sleepMoves = false
  const [lead, boss] = [peer(f, 'sid-lead'), peer(f, 'sid-boss')]
  return { f, lead, boss, put: () => writeAsk(f.$, mk(over)) }
}

test('prompt_list: the manager gets its rules file first, a lead only its asks, and a session with no capability, a subagent or an off session is refused', async () => {
  const { f, lead, boss, put } = world({ t0: T0 - 6 * MIN, awake: 6 * MIN })
  const stranger = peer(f, 'sid-x')
  f.seed({ sid: 'sid-x', pid: 13, name: 'x', kind: 'interactive' })
  f.h.files.set(`${HOME}/.claude/callboard/manager-rules.md`, 'Never allow a merge.')
  await put()
  const m = (await call(boss, promptListCall)).result!
  assert.ok(m.startsWith("**The person's standing rules**"))
  assert.match(m, /Never allow a merge\.[\s\S]*Ask ab12cd34ef/)
  const l = (await call(lead, promptListCall)).result!
  assert.ok(l.startsWith('**Ask ab12cd34ef**'))
  assert.match((await call(stranger, promptListCall)).deny!, /lead or the manager/)
  assert.match((await call(lead, promptListCall, {}, { agentId: 'sub1' })).deny!, /a subagent may not call this/)
  f.table({ 'sid-lead': { name: 'lead', folder: '/w/lead', lead: { repos: [] }, off: true } })
  mem.view = undefined
  assert.match((await call(lead, promptListCall)).deny!, /off/)
})
test('prompt_list: an unattended window brings the manager in at 30 s awake instead of 5 minutes', async () => {
  const { f, boss, put } = world()
  await put()
  assert.doesNotMatch((await call(boss, promptListCall)).result ?? '', /Ask ab12cd34ef/)
  f.h.files.set(`${V2}/unattended.json`, JSON.stringify({ start: T0, end: T0 + 60 * MIN }))
  mem.win = undefined
  assert.match((await call(boss, promptListCall)).result!, /Ask ab12cd34ef/)
})
test('prompt_answer: the author is the caller\'s own id whatever the input says, and the first answer wins', async () => {
  const { f, lead, boss, put } = world()
  await put()
  const first = await call(lead, promptAnswerCall, { id: ID, decision: 'allow' }, { by: 'sid-boss', agentId: undefined })
  assert.match(first.result!, /allowed/)
  assert.equal((await readAnswer(f.$, ID))!.by, 'sid-lead')
  const second = await call(lead, promptAnswerCall, { id: ID, decision: 'deny' })
  assert.match(second.deny!, /closed/)
  assert.equal((await readAnswer(f.$, ID))!.decision, 'allow')
  void boss
})
test('prompt_answer: with the protected-paths guard missing the answer is refused and nothing is written', async () => {
  const { f, lead, put } = world()
  await put()
  f.h.files.delete(`${HOME}/.claude/callboard/.protected-checkout`)
  mem.guard = undefined
  assert.match((await call(lead, promptAnswerCall, { id: ID, decision: 'allow' })).deny!, /guard/)
  assert.equal(await readAnswer(f.$, ID), undefined)
})
test('prompt_answer: eligibility is checked at the write, not at the list; an input not shown whole cannot be allowed; a bad id and a bad option are refused', async () => {
  const { f, lead, boss, put } = world()
  await put()
  const other = peer(f, 'sid-x')
  f.seed({ sid: 'sid-x', pid: 13, name: 'x', kind: 'interactive' })
  f.table({ 'sid-me': { name: 'lane', folder: '/w/me', under: 'sid-lead' }, 'sid-lead': { name: 'lead', folder: '/w/lead', lead: { repos: [] } }, 'sid-x': { name: 'x', folder: '/w/x', lead: { repos: [] } } })
  mem.view = undefined
  assert.match((await call(other, promptAnswerCall, { id: ID, decision: 'allow' })).deny!, /not.*(eligible|yours)|may not/i)
  assert.match((await call(other, promptAnswerCall, { id: ID, decision: 'escalate' })).deny!, /not.*(eligible|yours)|may not/i)
  assert.equal(await readAnswer(f.$, ID), undefined)
  assert.match((await call(lead, promptAnswerCall, { id: '../x', decision: 'allow' })).deny!, /no ask|not found|no such/i)
  assert.match((await call(lead, promptAnswerCall, { id: ID, decision: 'nope' })).deny!, /decision is one of allow, deny, answer or escalate/)
  await writeAsk(f.$, mk({ cut: true }))
  assert.match((await call(lead, promptAnswerCall, { id: ID, decision: 'allow' })).deny!, /not shown all/)
  assert.equal(await readAnswer(f.$, ID), undefined)
  assert.match((await call(lead, promptAnswerCall, { id: ID, decision: 'deny', note: 'x'.repeat(1000) })).result!, /denied/)
  assert.equal((await readAnswer(f.$, ID))!.note!.length, 300)
  void boss
})
test('prompt_answer: a question is answered by an option of the live question; an allow or a bad option is refused', async () => {
  const { f, lead, put } = world({ tool: 'AskUserQuestion', input: '{}', question: QUESTION })
  await put()
  assert.ok((await call(lead, promptAnswerCall, { id: ID, decision: 'allow' })).deny)
  assert.ok((await call(lead, promptAnswerCall, { id: ID, decision: 'answer', option: 3 })).deny)
  assert.equal(await readAnswer(f.$, ID), undefined)
  assert.match((await call(lead, promptAnswerCall, { id: ID, decision: 'answer', option: 2 })).result!, /answered/)
  assert.equal((await readAnswer(f.$, ID))!.option, 2)
})
test('typed words are the person\'s alone: a lead cannot carry them, through prompt_answer or straight to answerAsk', async () => {
  const { f, lead, put } = world({ tool: 'AskUserQuestion', input: '{}', question: QUESTION })
  await put()
  assert.ok((await call(lead, promptAnswerCall, { id: ID, decision: 'answer', picks: ['use staging'] })).deny)
  assert.equal((await answerAsk(f.$, await getView(f.$, true), ID, { decision: 'answer', picks: ['use staging'] }, 'sid-lead')).act, 'ignore')
  assert.equal(await readAnswer(f.$, ID), undefined)
})
test('an ask already answered is not told again', async () => {
  const { f, lead, boss, put } = world()
  await put()
  await call(lead, promptAnswerCall, { id: ID, decision: 'allow' })
  const said = async (g: typeof lead) => JSON.stringify(await as(() => postToolHook(g.$, { tool_name: 'Read' }, noop)))
  assert.doesNotMatch(await said(lead), /yours to decide/)
  assert.deepEqual((await readAsks(f.$)).answered, new Set([ID]))
})
test('go_request with until opens a dialog that names the sooner end, and Yes writes that end; a whole 24 hours reads as the default; any other until is refused before a dialog', async () => {
  const { f, lead } = world()
  const settle = async () => { for (let i = 0; i < 20; i++) await new Promise((r) => setImmediate(r)) }
  for (const until of ['', 'off', 'soon', '29m', '24.01h', '48h', 5, null, ['2h']]) assert.match((await call(lead, goRequestCall, { text: 'Build it', until })).deny!, /until must be `Nm`, `Nh` or `HH:MM`, 30 minutes to 24 hours/, String(until))
  await settle()
  assert.equal(lead.h.asked.length, 0)
  lead.h.askAnswer = async () => 'Yes'
  const ends = []
  for (const until of ['90m', '24h', undefined]) {
    await call(lead, goRequestCall, { text: 'Build it', until })
    await settle()
    const [file] = [...f.h.files.keys()].filter((k) => k.startsWith(`${V2}/go/`))
    ends.push(JSON.parse(f.h.files.get(file!)!).end)
    f.h.files.delete(file!)
  }
  assert.deepEqual(ends, [T0 + 90 * MIN, T0 + 24 * 60 * MIN, T0 + 24 * 60 * MIN])
  assert.match(lead.h.asked[0]!.question, /^GO until \d\d:\d\d: Build it$/)
  assert.deepEqual(lead.h.asked.slice(1).map((a) => a.question), ['GO: Build it', 'GO: Build it'])
})
test('go_request refuses a text that opens like an end of the go, in any case and after marks or a leading GO; a time later in the text is fine', async () => {
  const { lead } = world()
  for (const text of ['until 15:00: fix the login', 'UNTIL 15:00 fix it', '(until 15:00) fix it', ': Until 15:00', 'GO until 15:00: fix it', 'go: until 15:00: fix it', '- GO, go \u2014 until_15:00']) assert.match((await call(lead, goRequestCall, { text })).deny!, /may not open with "until"/, text)
  assert.equal(lead.h.asked.length, 0)
  lead.h.askAnswer = async () => 'No'
  for (const text of ['Fix the login, done until 15:00', 'untilted frames: fix', 'Go on with it until done']) {
    assert.match((await call(lead, goRequestCall, { text })).result ?? '', /go dialog is open/, text)
    for (let i = 0; i < 20; i++) await new Promise((r) => setImmediate(r))
  }
})
test('go_request opens one dialog and its Yes writes a go for 24 h; No, a bad text, a window and an open dialog write nothing', async () => {
  const { f, lead } = world()
  const goes = () => [...f.h.files.keys()].filter((k) => k.startsWith(`${V2}/go/`))
  const settle = async () => { for (let i = 0; i < 20; i++) await new Promise((r) => setImmediate(r)) }
  assert.match((await call(lead, goRequestCall, { text: ' padded ' })).deny!, /1 to 3 plain lines/)
  lead.h.askAnswer = async () => 'No'
  assert.match((await call(lead, goRequestCall, { text: 'Build the ask tools' })).result!, /go dialog is open/)
  await settle()
  assert.equal(lead.h.asked.length, 1)
  assert.deepEqual(goes(), [])
  lead.h.askAnswer = async () => 'Yes'
  await call(lead, goRequestCall, { text: 'Build the ask tools' })
  await settle()
  const [file] = goes()
  const g = JSON.parse(f.h.files.get(file!)!)
  assert.deepEqual([g.giver, g.text, g.end], ['sid-lead', 'Build the ask tools', T0 + 24 * 60 * MIN])
  for (const [open, said] of [[{ kind: 'go', ends: T0 + 9 * MIN }, /a go dialog is open in the person's session until \d{4}-\d\d-\d\d \d\d:\d\d, so they were not asked\. Wait, then request the go again after that\./], [{ kind: 'stop', ends: T0 + 9 * MIN }, /a force-stop dialog is open .* until /], [{ kind: 'relay' }, /a question for the person is open in the person's session, so they were not asked\. Wait, then request the go again once it is answered\./]] as const) {
    mem.proxy = { id: 'open', ...open, ctrl: new AbortController(), shown: true }
    const busy = (await call(lead, goRequestCall, { text: 'Another go' })).deny!
    assert.match(busy, said)
    assert.doesNotMatch(busy, /declined/)
  }
  mem.proxy = undefined
  f.h.files.set(`${V2}/unattended.json`, JSON.stringify({ start: T0, end: T0 + 60 * MIN }))
  mem.win = undefined
  const away = (await call(lead, goRequestCall, { text: 'Another go' })).deny!
  assert.match(away, /no go can be requested/)
  assert.doesNotMatch(away, /force stop/)
  assert.equal(lead.h.asked.length, 2)
})
test('go_request below the top tier: a lane and a lead a conductor made are sent to their lead before any dialog, also in an unattended window and with the conductor not live', async () => {
  const { f, lead } = world()
  const lane = peer(f, 'sid-me')
  const goes = () => [...f.h.files.keys()].filter((k) => k.startsWith(`${V2}/go/`))
  const settle = async () => { for (let i = 0; i < 20; i++) await new Promise((r) => setImmediate(r)) }
  lane.h.askAnswer = async () => 'Yes'
  assert.match((await call(lane, goRequestCall, { text: 'Build the ask tools' })).deny!, /Message `lead` with what the go must name/)
  await settle()
  assert.equal(lane.h.asked.length, 0)
  assert.deepEqual(goes(), [])
  f.h.files.set(`${V2}/unattended.json`, JSON.stringify({ start: T0, end: T0 + 60 * MIN }))
  mem.win = undefined
  assert.match((await call(lane, goRequestCall, { text: 'Build the ask tools' })).deny!, /Message `lead`/)
  assert.match((await call(lane, goRequestCall, { text: ' padded ' })).deny!, /Message `lead`/)
  f.h.files.delete(`${V2}/unattended.json`)
  mem.win = undefined
  f.table({ 'sid-lead': { name: 'MINT', folder: '/w/lead', lead: { repos: [], minted: true }, under: 'sid-cond' }, 'sid-cond': { name: 'COND', folder: '/w/cond', lead: { repos: [], conductor: true } } })
  mem.view = undefined
  lead.h.askAnswer = async () => 'Yes'
  assert.match((await call(lead, goRequestCall, { text: 'Build the ask tools' })).deny!, /Message `COND`/)
  f.seed({ sid: 'sid-cond', pid: 14, name: 'COND', cwd: '/w/cond', kind: 'interactive' })
  mem.view = undefined
  assert.match((await call(lead, goRequestCall, { text: 'Build the ask tools' })).deny!, /Message `COND`/)
  await settle()
  assert.equal(lead.h.asked.length, 0)
  assert.deepEqual(goes(), [])
})
test('go_status reports a go only while the protected-paths guard is in place, and only to the giver and the sessions under it', async () => {
  const { f, lead, boss } = world()
  f.h.files.delete(`${HOME}/.claude/settings.json`)
  f.h.files.delete(`${HOME}/.claude/callboard/.protected-checkout`)
  await writeGo(f.$, { id: 'g0ab12', giver: 'sid-lead', text: 'Build the ask tools', end: T0 + 60 * MIN })
  assert.match((await call(lead, goStatusCall)).result!, /guard/)
  f.h.files.set(`${HOME}/.claude/settings.json`, JSON.stringify({ hooks: { PreToolUse: [{ matcher: '', hooks: [{ type: 'command', command: 'bash ~/guards/protected-paths-guard.sh' }] }] } }))
  mem.guard = undefined
  assert.match((await call(lead, goStatusCall)).result!, /guard/)
  f.h.files.set(`${HOME}/.claude/callboard/.protected-checkout`, '')
  mem.guard = undefined
  assert.match((await call(lead, goStatusCall)).result!, /Build the ask tools/)
  assert.match((await call(boss, goStatusCall)).result!, /No go of the person/)
  const lane = peer(f, 'sid-me')
  assert.match((await call(lane, goStatusCall)).result!, /Build the ask tools/)
  f.h.files.set(`${HOME}/.claude/settings.json`, JSON.stringify({ disableAllHooks: true, hooks: { PreToolUse: [{ hooks: [{ type: 'command', command: 'protected-paths-guard.sh' }] }] } }))
  mem.guard = undefined
  assert.match((await call(lead, goStatusCall)).result!, /guard/)
})

test('his click on the go dialog owes the session that asked one notice: given (read go_status) or declined; a dialog closed with no answer owes one too', async () => {
  const { f, lead } = world()
  const settle = async () => { for (let i = 0; i < 20; i++) await new Promise((r) => setImmediate(r)) }
  lead.h.askAnswer = async () => 'No'
  await call(lead, goRequestCall, { text: 'Build the ask tools' })
  await settle()
  lead.h.askAnswer = async () => 'Yes'
  await call(lead, goRequestCall, { text: 'Build the ask tools' })
  await settle()
  assert.equal(mem.owed.length, 2)
  assert.match(mem.owed[0]!, /^\[callboard\] The person declined the go you asked for\. Sent by callboard/)
  assert.match(mem.owed[1]!, /^\[callboard\] The person clicked Yes on your go request; the go is what go_status lists\./)
  lead.h.askAnswer = async () => undefined
  await call(lead, goRequestCall, { text: 'Build the ask tools' })
  await settle()
  assert.equal(mem.owed.length, 3)
  assert.match(mem.owed[2]!, /^\[callboard\] The person declined the go you asked for\. Sent by callboard/, 'a dismissal is a decline')
  // Never shown to the person (a hook beneath decided it): his pick would be no answer, so there is no go and the session is told it closed with none.
  const decided = Object.assign(async () => ({ decision: { behavior: 'allow' } }), { origin: { plugin: 'callboard', tier: 'user' } })
  lead.h.permission = (e) => permissionRequest(lead.$, e, decided)
  lead.h.askAnswer = async () => 'Yes'
  await call(lead, goRequestCall, { text: 'Build the ask tools' })
  await settle()
  assert.equal(mem.owed.length, 4)
  assert.match(mem.owed[3]!, /^\[callboard\] The go dialog you opened ended with no answer from the person \(callboard closed it, or it was never shown to them\), so there is no go; ask again only if the work still needs one, and only after the person has written in this session since\. Sent by callboard/)
  assert.equal([...f.h.files.keys()].filter((k) => k.startsWith(`${V2}/go/`)).length, 1, 'only the earlier Yes wrote a go')
})
test('two go_request calls at the same moment open one dialog: the second is refused at once and told the first one is open', async () => {
  const { lead } = world()
  lead.h.askAnswer = () => new Promise(() => undefined)
  const [a, b] = await Promise.all([call(lead, goRequestCall, { text: 'First go' }), call(lead, goRequestCall, { text: 'Second go' })])
  assert.match(a.result ?? '', /go dialog is open/)
  assert.match(b.deny ?? '', /a go dialog is open in the person's session/)
  for (let i = 0; i < 20; i++) await new Promise((r) => setImmediate(r))
  assert.equal(lead.h.asked.length, 1)
  assert.match(lead.h.asked[0]!.question, /First go/)
})
test('a go dialog that nobody answers is closed by callboard at its time: the question is gone, there is no go, and the session is told it ended with no answer', async () => {
  const { f, lead } = world()
  const settle = async () => { for (let i = 0; i < 20; i++) await new Promise((r) => setImmediate(r)) }
  lead.h.askAnswer = () => new Promise(() => undefined)
  await call(lead, goRequestCall, { text: 'Build the ask tools' })
  await settle()
  assert.equal(mem.proxy?.kind, 'go')
  assert.equal(mem.proxy?.ends, T0 + 15 * MIN)
  f.h.now = T0 + 15 * MIN
  await as(async () => relayTick(lead.$, 'sid-lead', await getView(lead.$, true), f.h.now))
  await settle()
  assert.equal(mem.proxy, undefined)
  assert.equal(mem.owed.length, 1)
  assert.match(mem.owed[0]!, /ended with no answer from the person/)
  assert.equal([...f.h.files.keys()].filter((k) => k.startsWith(`${V2}/go/`)).length, 0)
  assert.match((await call(lead, goRequestCall, { text: 'Build the ask tools' })).result!, /go dialog is open/, 'a new request opens a new dialog')
})

test('prompt_answer escalate: the manager\'s note is stored on its own mark, cut at 300 characters, kept out of the log; a lead\'s is not stored; no note, a blank or a non-string one stores nothing', async () => {
  const { f, lead, boss, put } = world({ t0: T0 - 6 * MIN, awake: 6 * MIN })
  await put()
  const mark = async (sid: string) => (await readAsks(f.$)).ups.get(ID)!.find((u) => u.by === sid)
  assert.match((await call(lead, promptAnswerCall, { id: ID, decision: 'escalate', note: 'x'.repeat(500) })).result!, /passed up/)
  assert.equal((await mark('sid-lead'))!.note, undefined)
  await call(boss, promptAnswerCall, { id: ID, decision: 'escalate', note: 'y'.repeat(500) })
  assert.equal((await mark('sid-boss'))!.note!.length, 300)
  for (const note of [undefined, '  ', 7]) {
    await call(boss, promptAnswerCall, { id: ID, decision: 'escalate', note })
    assert.equal((await mark('sid-boss'))!.kind, 'escalated')
    assert.equal((await mark('sid-boss'))!.note, undefined)
  }
  await call(boss, promptAnswerCall, { id: ID, decision: 'escalate', note: ' Builds it.\nLow risk. ' })
  assert.equal((await mark('sid-boss'))!.note, 'Builds it. Low risk.')
  const logs = [...f.h.files].filter(([k]) => k.includes('asks-'))
  assert.ok(logs.length > 0 && logs.every(([, v]) => !v.includes('Builds it')), 'the ask log holds no note')
})
