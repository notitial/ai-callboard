import { test } from 'node:test'
import assert from 'node:assert/strict'
import { HOME, MIN, T0, V2, as, peer, tiers } from '../../test/fake.ts'
import type { Ask } from '../core/model.ts'
import { permissionRequest } from './ask-hook.ts'
import { mem } from './mem.ts'
import { relayTick } from './relay.ts'
import type { GoAsk } from '../core/go.ts'
import { askOpen, getView, readAnswer, readAskLog, readAsks, readGoReply, rmAsk, rmGoAsk, writeAsk, writeGoAsk, writeGoReply, writeUp } from './store.ts'
import { promptAnswerCall, promptListCall } from './tools-ask.ts'
import { turnComplete } from './upkeep.ts'

type F = ReturnType<typeof tiers>
type G = ReturnType<typeof peer>
const noop = Object.assign(async () => ({}), { signal: undefined })
const settle = async () => { for (let i = 0; i < 30; i++) await new Promise((r) => setImmediate(r)) }
const tickRelay = (g: G) => as(async () => relayTick(g.$, 'sid-boss', await getView(g.$, true), g.h.now))
const mk = (id: string, over: Partial<Ask> = {}): Ask => ({ id, asker: 'sid-me', t0: T0 - 60_000, awake: 60_000, tool: 'Bash', raisedBy: 'unknown', input: '{"command":"make"}', cut: false, beat: T0, ...over })
const logRows = (f: F, event: string): string[] => (f.h.files.get(`${V2}/log/sid-boss.jsonl`) ?? '').split('\n').filter((l) => l !== '').map((l) => JSON.parse(l)).filter((r) => r.event === event).map((r) => r.reason)
const reach = async (f: F, id: string) => {
  await writeUp(f.$, id, 'sid-lead', 'escalated', T0)
  await writeUp(f.$, id, 'sid-boss', 'escalated', T0)
}
const window = (f: F) => f.h.files.set(`${V2}/unattended.json`, JSON.stringify({ start: T0, end: T0 + 8 * 60 * MIN }))
// The manager's session with the plugin's own PermissionRequest hook in place, as the engine runs it before the dialog shows: the hook marks the dialog shown.
const shownBy = (g: G) => void (g.h.permission = (e, next) => permissionRequest(g.$, e, next))
// One relayed ask waiting on the manager's session, the person's dialog not yet answered.
const open = async (over: Partial<Ask> = {}) => {
  const f = tiers()
  const boss = peer(f, 'sid-boss')
  f.h.sleepMoves = false
  await writeAsk(f.$, mk('aa11bb22cc', over))
  await reach(f, 'aa11bb22cc')
  let click: (x: unknown) => void = () => undefined
  boss.h.askAnswer = () => new Promise((r) => (click = r))
  shownBy(boss)
  await tickRelay(boss)
  await settle()
  return { f, boss, click: (x: unknown) => click(x) }
}

test('by day an ask escalated past the manager is put to the person as a dialog in the manager\'s session, and his Allow there applies to that ask only', async () => {
  const f = tiers()
  const [lead, boss] = [peer(f, 'sid-lead'), peer(f, 'sid-boss')]
  boss.h.askAnswer = async () => 'Allow'
  shownBy(boss)
  const out: Record<string, any> = {}
  f.h.onSleep = async () => {
    if (out.done || f.h.now - T0 < 40_000) return
    out.done = true
    out.id = (await readAsks(f.$)).asks[0]!.id
    await as(() => promptAnswerCall(lead.$, { id: out.id, decision: 'escalate' }, noop))
    await as(() => promptAnswerCall(boss.$, { id: out.id, decision: 'escalate' }, noop))
    await tickRelay(boss)
    await settle()
    await tickRelay(boss)
    await settle()
  }
  assert.deepEqual(await permissionRequest(f.$, { tool_name: 'Bash', tool_input: { command: 'make' }, tool_use_id: 't1' }, noop), { decision: { behavior: 'allow' } })
  assert.deepEqual(boss.h.calls.map((c) => c.tool), ['AskUserQuestion'], 'one dialog, called by the plugin itself')
  assert.equal(boss.h.asked[0]!.header, 'Your call')
  assert.deepEqual(boss.h.asked[0]!.options, ['Allow', 'Deny'])
  assert.equal(boss.h.asked[0]!.question, 'lane wants to run a command:\nmake')
  const last = (await readAskLog(f.$, 0))!.at(-1)!
  assert.deepEqual([last.ev, last.by], ['answered', 'PERSON'])
  assert.deepEqual(boss.h.notified, [[out.id, 'lane waits on you: Bash']], 'the notification names the lane and the tool, never the command')
  assert.deepEqual(boss.h.unnotified, [out.id])
  assert.equal(mem.proxy, undefined)
})
test('while unattended no dialog opens: an ask that reached the person waits for a reply and closes only at 15 minutes', async () => {
  const f = tiers()
  const [lead, boss] = [peer(f, 'sid-lead'), peer(f, 'sid-boss')]
  window(f)
  const out: Record<string, any> = {}
  f.h.onSleep = async () => {
    if (out.done || f.h.now - T0 < 40_000) return
    out.done = true
    const id = (await readAsks(f.$)).asks[0]!.id
    await as(() => promptAnswerCall(lead.$, { id, decision: 'escalate' }, noop))
    await as(() => promptAnswerCall(boss.$, { id, decision: 'escalate' }, noop))
    await tickRelay(boss)
    await settle()
    await tickRelay(boss)
    await settle()
  }
  const r: any = await permissionRequest(f.$, { tool_name: 'Bash', tool_input: { command: 'make' }, tool_use_id: 't1' }, noop)
  assert.match(r.decision.message, /^\[callboard\] Expired/)
  assert.equal(boss.h.calls.length, 0)
  assert.equal((await readAskLog(f.$, 0))!.at(-1)!.ev, 'expired')
})
test('a window that cannot be read opens no dialog', async () => {
  const f = tiers()
  const boss = peer(f, 'sid-boss')
  f.h.sleepMoves = false
  await writeAsk(f.$, mk('aa11bb22cc'))
  await reach(f, 'aa11bb22cc')
  f.h.files.set(`${V2}/unattended.json`, 'not json')
  await tickRelay(boss)
  await settle()
  assert.equal(boss.h.calls.length, 0)
})
test('the dialog is closed once its ask is closed elsewhere, also while the manager is busy, and the close writes nothing and says nothing', async () => {
  const { f, boss } = await open()
  assert.equal(boss.h.calls.length, 1)
  await tickRelay(boss)
  assert.equal(boss.h.calls[0]!.signal?.aborted, false, 'an open ask keeps its dialog')
  boss.h.draft = 'half a sentence'
  await rmAsk(f.$, 'aa11bb22cc')
  await tickRelay(boss)
  assert.equal(boss.h.calls[0]!.signal?.aborted, true)
  await settle()
  assert.equal(await readAnswer(f.$, 'aa11bb22cc'), undefined)
  assert.deepEqual(boss.h.toasts, [])
  assert.deepEqual(boss.h.unnotified, ['aa11bb22cc'])
  assert.equal(mem.proxy, undefined)
})
test('a window that comes on closes the open dialog, and the ask is put again once the window is off', async () => {
  const { f, boss } = await open()
  window(f)
  f.h.now += 11_000
  await tickRelay(boss)
  assert.equal(boss.h.calls[0]!.signal?.aborted, true)
  await settle()
  assert.equal(await readAnswer(f.$, 'aa11bb22cc'), undefined)
  await tickRelay(boss)
  await settle()
  assert.equal(boss.h.calls.length, 1, 'none while the window is on')
  f.h.files.delete(`${V2}/unattended.json`)
  f.h.now += 11_000
  await tickRelay(boss)
  await settle()
  assert.equal(boss.h.calls.length, 2)
})
test('a pick on an ask closed meanwhile writes nothing and says so, and the next ask waits until the open dialog ends', async () => {
  const f = tiers()
  const boss = peer(f, 'sid-boss')
  f.h.sleepMoves = false
  const [a, b] = ['aa11bb22cc', 'dd33ee44ff']
  for (const id of [a, b]) (await writeAsk(f.$, mk(id)), await reach(f, id))
  let click: (l: string) => void = () => undefined
  boss.h.askAnswer = () => new Promise((r) => (click = r))
  shownBy(boss)
  await tickRelay(boss)
  await settle()
  await tickRelay(boss)
  await settle()
  assert.equal(boss.h.calls.length, 1, 'one dialog at a time')
  const first = mem.proxy!.id
  await rmAsk(f.$, first)
  click('Allow')
  await settle()
  assert.equal(await readAnswer(f.$, first), undefined)
  assert.deepEqual(boss.h.toasts, ['That ask is closed; your click wrote nothing.'])
  await tickRelay(boss)
  await settle()
  assert.equal(boss.h.calls.length, 2)
  const second = first === a ? b : a
  assert.equal(mem.proxy?.id, second)
})
test('with two asks open, his Allow reaches the one whose dialog is up and leaves the other with no answer', async () => {
  const f = tiers()
  const boss = peer(f, 'sid-boss')
  f.h.sleepMoves = false
  const [a, b] = ['aa11bb22cc', 'dd33ee44ff']
  for (const id of [a, b]) (await writeAsk(f.$, mk(id)), await reach(f, id))
  let click: (l: string) => void = () => undefined
  boss.h.askAnswer = () => new Promise((r) => (click = r))
  shownBy(boss)
  await tickRelay(boss)
  await settle()
  const first = mem.proxy!.id
  click('Allow')
  await settle()
  assert.equal((await readAnswer(f.$, first))?.decision, 'allow')
  assert.equal(await readAnswer(f.$, first === a ? b : a), undefined)
})
test('a question is put as the asker\'s own question, opened with the asker\'s name, and his pick lands as that option once', async () => {
  const question = { header: 'H', question: 'Which?', options: [{ label: 'A', description: 'why' }, { label: 'B', description: '' }] }
  const { f, boss, click } = await open({ tool: 'AskUserQuestion', input: '{"questions":[]}', question })
  assert.deepEqual(boss.h.asked, [{ header: 'H', question: 'lane asks: Which?', options: ['A', 'B'] }])
  assert.deepEqual(boss.h.calls[0]!.input.questions[0].options, [{ label: 'A', description: 'why' }, { label: 'B', description: '' }])
  click('B')
  await settle()
  const got = await readAnswer(f.$, 'aa11bb22cc')
  assert.deepEqual([got?.by, got?.decision, got?.picks], ['PERSON', 'answer', [2]])
  await tickRelay(boss)
  await settle()
  assert.equal(boss.h.calls.length, 1, 'an ask is put once')
})
test('a typed answer in place of a pick is the person\'s answer to that question, capped at 2000 bytes', async () => {
  const question = { header: 'H', question: 'Which?', options: [{ label: 'A' }, { label: 'B' }] }
  const { f, click } = await open({ tool: 'AskUserQuestion', input: '{"questions":[]}', question })
  click({ result: { answers: { 'lane asks: Which?': 'neither, use the staging branch' } } })
  await settle()
  const got = await readAnswer(f.$, 'aa11bb22cc')
  assert.deepEqual([got?.by, got?.decision, got?.picks, got?.note], ['PERSON', 'answer', ['neither, use the staging branch'], undefined])
  const long = await open({ tool: 'AskUserQuestion', input: '{"questions":[]}', question })
  long.click({ result: { answers: { 'lane asks: Which?': 'x'.repeat(3000) } } })
  await settle()
  assert.deepEqual((await readAnswer(long.f.$, 'aa11bb22cc'))?.picks, ['x'.repeat(2000)])
})
test('typed words in the plugin\'s own Allow or Deny dialog stay the person\'s deny with those words as the note', async () => {
  const { f, boss, click } = await open()
  click({ result: { answers: { [boss.h.asked[0]!.question]: 'use make test instead' } } })
  await settle()
  const got = await readAnswer(f.$, 'aa11bb22cc')
  assert.deepEqual([got?.by, got?.decision, got?.note, got?.picks], ['PERSON', 'deny', 'use make test instead', undefined])
})
test('a call of several questions is one dialog, and his answers, a pick and his own words, reach the asker together with the plugin\'s note on every answer', async () => {
  const f = tiers()
  const [lead, boss] = [peer(f, 'sid-lead'), peer(f, 'sid-boss')]
  const q = (question: string, labels: string[]) => ({ header: 'H', question, multiSelect: false, options: labels.map((label) => ({ label, description: 'd' })) })
  const input = { questions: [q('Which?', ['Yes', 'No']), q('Where?', ['Here', 'There', 'Nowhere'])] }
  boss.h.askAnswer = async (text: string) => (text.includes('Which?') ? 'No' : 'somewhere else, the cellar')
  shownBy(boss)
  const out: Record<string, any> = {}
  f.h.onSleep = async () => {
    if (out.done || f.h.now - T0 < 40_000) return
    out.done = true
    const id = (await readAsks(f.$)).asks[0]!.id
    await as(() => promptAnswerCall(lead.$, { id, decision: 'escalate' }, noop))
    await as(() => promptAnswerCall(boss.$, { id, decision: 'escalate' }, noop))
    await tickRelay(boss)
    await settle()
  }
  const r: any = await permissionRequest(f.$, { tool_name: 'AskUserQuestion', tool_input: input, tool_use_id: 't1' }, noop)
  assert.equal(boss.h.calls.length, 1)
  assert.deepEqual(boss.h.asked.map((a) => a.options), [['Yes', 'No'], ['Here', 'There', 'Nowhere']])
  assert.equal(r.decision.behavior, 'allow')
  assert.deepEqual(Object.keys(r.decision.updatedInput.answers), ['Which?', 'Where?'])
  assert.deepEqual(r.decision.updatedInput.answers, { 'Which?': 'No', 'Where?': 'somewhere else, the cellar' })
})
test('a dismissal of a dialog that went to the person is his deny; one refused before it showed writes nothing and is not put again; one closed by itself while he was idle is put again', async () => {
  const seen = await open()
  seen.click(undefined)
  await settle()
  const got = await readAnswer(seen.f.$, 'aa11bb22cc')
  assert.deepEqual([got?.by, got?.decision], ['PERSON', 'deny'])
  const f = tiers()
  const boss = peer(f, 'sid-boss')
  f.h.sleepMoves = false
  await writeAsk(f.$, mk('aa11bb22cc'))
  await reach(f, 'aa11bb22cc')
  boss.h.askAnswer = async () => undefined
  boss.h.permission = async () => ({})
  await tickRelay(boss)
  await settle()
  assert.equal(await readAnswer(f.$, 'aa11bb22cc'), undefined, 'no hook saw it go to him')
  assert.deepEqual(logRows(f, 'relay-refused'), ['aa11bb22cc'])
  await tickRelay(boss)
  await settle()
  assert.equal(boss.h.calls.length, 1)
  const idle = await open()
  idle.click({ result: { answers: {}, afkTimeoutMs: 60_000 } })
  await settle()
  assert.equal(await readAnswer(idle.f.$, 'aa11bb22cc'), undefined, 'a dialog that closed while he was away is no answer')
  await tickRelay(idle.boss)
  await settle()
  assert.equal(idle.boss.h.calls.length, 2, 'and the ask is put again')
})
test('a hook beneath that answers the dialog in his place writes nothing: only a dialog that went to him is his', async () => {
  const f = tiers()
  const boss = peer(f, 'sid-boss')
  f.h.sleepMoves = false
  await writeAsk(f.$, mk('aa11bb22cc'))
  await reach(f, 'aa11bb22cc')
  boss.h.permission = (e, next) => permissionRequest(boss.$, e, Object.assign(async () => ({ decision: { behavior: 'allow' } }), { origin: next.origin, signal: next.signal }))
  boss.h.askAnswer = async () => 'Allow'
  await tickRelay(boss)
  await settle()
  assert.equal(boss.h.calls.length, 1)
  assert.equal(await readAnswer(f.$, 'aa11bb22cc'), undefined)
  assert.deepEqual(logRows(f, 'relay-refused'), ['aa11bb22cc'])
})
test('a cut ask, or a question not shown whole, offers Deny and Leave it; Leave it writes nothing', async () => {
  const cut = await open({ cut: true })
  assert.deepEqual(cut.boss.h.asked[0]!.options, ['Deny', 'Leave it'])
  assert.equal(cut.boss.h.asked[0]!.question, 'lane wants to run a command:\nmake\n…')
  cut.click('Leave it')
  await settle()
  assert.equal(await readAnswer(cut.f.$, 'aa11bb22cc'), undefined)
  const q = (question: string) => ({ header: 'H', question, options: [{ label: 'A' }, { label: 'B' }] })
  const long = await open({ tool: 'AskUserQuestion', input: '{}', questions: [q('One?'), q('x'.repeat(5000))] })
  assert.deepEqual(long.boss.h.asked.map((a) => a.options), [['Deny', 'Leave it']], 'a call not shown whole cannot be answered, only denied')
  long.click('Deny')
  await settle()
  assert.equal((await readAnswer(long.f.$, 'aa11bb22cc'))?.decision, 'deny')
})
test('the OFF file and a busy manager open no dialog', async () => {
  const f = tiers()
  const boss = peer(f, 'sid-boss')
  f.h.sleepMoves = false
  await writeAsk(f.$, mk('aa11bb22cc'))
  await reach(f, 'aa11bb22cc')
  f.h.files.set(`${HOME}/.claude/callboard/OFF`, '')
  await tickRelay(boss)
  f.h.files.delete(`${HOME}/.claude/callboard/OFF`)
  boss.h.draft = 'half a sentence'
  await tickRelay(boss)
  await settle()
  assert.equal(boss.h.calls.length, 0)
  boss.h.draft = ''
  await tickRelay(boss)
  await settle()
  assert.equal(boss.h.calls.length, 1)
})
test('with the guard missing no dialog opens, and a pick that finds it missing says so and leaves the ask to be put again', async () => {
  const { f, boss, click } = await open()
  assert.equal(boss.h.calls.length, 1)
  f.h.files.delete(`${HOME}/.claude/callboard/.protected-checkout`)
  mem.guard = undefined
  click('Allow')
  await settle()
  assert.equal(await readAnswer(f.$, 'aa11bb22cc'), undefined)
  // He reads why his click did not count, not the refusal written for a session.
  assert.equal(boss.h.toasts[0], 'Your click did not count: the protected-paths guard is missing from the settings.')
  await tickRelay(boss)
  await settle()
  assert.equal(boss.h.calls.length, 1)
  f.h.files.set(`${HOME}/.claude/callboard/.protected-checkout`, '')
  mem.guard = undefined
  await tickRelay(boss)
  await settle()
  assert.equal(boss.h.calls.length, 2)
})
test('a folder that cannot be listed leaves the dialog open: the read failed, the ask did not close', async () => {
  const f = tiers()
  await writeAsk(f.$, mk('aa11bb22cc'))
  assert.equal(await askOpen(f.$, 'aa11bb22cc'), true)
  assert.equal(await askOpen(f.$, 'ee11ff22aa'), false)
  const broken = { ...f.$, fs: { ...f.$.fs, list: () => Promise.reject(new Error('x')) } }
  assert.equal(await askOpen(broken, 'ee11ff22aa'), true)
})

test('the first dialog shows the manager\'s own note and no command, never the lead\'s, and offers Allow, Show full and Deny; an escalate with no note, a cut ask or a question keeps what it showed', async () => {
  const shown = async (id: string, over: Partial<Ask>, lead: string | undefined, boss: string | undefined) => {
    const f = tiers()
    const b = peer(f, 'sid-boss')
    f.h.sleepMoves = false
    await writeAsk(f.$, mk(id, over))
    await writeUp(f.$, id, 'sid-lead', 'escalated', T0, lead)
    await writeUp(f.$, id, 'sid-boss', 'escalated', T0, boss)
    b.h.askAnswer = async () => 'Deny'
    await tickRelay(b)
    await settle()
    return b.h.asked[0]!
  }
  const both = await shown('aa11bb22cc', {}, 'Lead: safe build.', 'run make here. Low risk.')
  assert.equal(both.question, 'lane wants to run make here. Low risk.', 'the manager\'s note finishes the sentence')
  assert.doesNotMatch(both.question, /Lead: safe|\nmake/)
  assert.deepEqual(both.options, ['Allow', 'Show full', 'Deny'])
  const bare = await shown('bb11cc22dd', {}, 'Lead: safe build.', undefined)
  assert.equal(bare.question, 'lane wants to run a command:\nmake')
  assert.doesNotMatch(bare.question, /Lead: safe/)
  const cut = await shown('cc11dd22ee', { cut: true }, undefined, 'Manager: runs make.')
  assert.deepEqual(cut.options, ['Deny', 'Leave it'])
  assert.match(cut.question, /\nmake\n…$/)
  const q = { header: 'H', question: 'Which?', options: [{ label: 'A' }, { label: 'B' }] }
  const asked = await shown('dd11ee22ff', { tool: 'AskUserQuestion', input: '{}', question: q }, undefined, 'Manager: a note.')
  assert.doesNotMatch(asked.question, /Manager: a note/)
  assert.deepEqual(asked.options, ['A', 'B'])
  const stuck = await shown('ee11ff22aa', { tool: 'AskUserQuestion', input: '{}', cut: true, question: q }, undefined, 'Manager: a note.')
  assert.doesNotMatch(stuck.question, /Manager: a note/)
})

test('with a note, Allow or Deny on it decides at once and Show full opens the command\'s own dialog; a dismissal or a closed ask at either step writes what it should', async () => {
  const run = async (answers: unknown[], over: Partial<Ask> = {}, between?: (f: F) => Promise<void>) => {
    const f = tiers()
    const b = peer(f, 'sid-boss')
    f.h.sleepMoves = false
    await writeAsk(f.$, mk('aa11bb22cc', over))
    await writeUp(f.$, 'aa11bb22cc', 'sid-lead', 'escalated', T0, 'Lead: safe build.')
    await writeUp(f.$, 'aa11bb22cc', 'sid-boss', 'escalated', T0, 'Manager: runs make. Low risk.')
    shownBy(b)
    b.h.askAnswer = async () => {
      await between?.(f)
      return answers.shift()
    }
    await tickRelay(b)
    await settle()
    return { b, f, got: await readAnswer(f.$, 'aa11bb22cc') }
  }
  const ok = await run(['Show full', 'Allow'])
  assert.deepEqual(ok.b.h.asked.map((a) => a.options), [['Allow', 'Show full', 'Deny'], ['Allow', 'Deny']])
  assert.doesNotMatch(ok.b.h.asked[0]!.question, /\nmake/)
  assert.equal(ok.b.h.asked[1]!.question, 'lane wants to run a command:\nmake')
  assert.doesNotMatch(ok.b.h.asked[1]!.question, /Manager: runs make/)
  assert.deepEqual([ok.got?.by, ok.got?.decision], ['PERSON', 'allow'])
  assert.equal(mem.proxy, undefined)
  const direct = await run(['Allow'])
  assert.equal(direct.b.h.asked.length, 1)
  assert.deepEqual([direct.got?.by, direct.got?.decision], ['PERSON', 'allow'], 'Allow on the note decides at once, with no second dialog')
  const first = await run(['Deny'])
  assert.equal(first.b.h.asked.length, 1)
  assert.deepEqual([first.got?.by, first.got?.decision], ['PERSON', 'deny'])
  const second = await run(['Show full', 'Deny'])
  assert.deepEqual([second.b.h.asked.length, second.got?.decision], [2, 'deny'])
  const gone1 = await run([undefined])
  assert.deepEqual([gone1.b.h.asked.length, gone1.got?.decision], [1, 'deny'], 'a dismissal of the note is his deny')
  const gone2 = await run(['Show full', undefined])
  assert.deepEqual([gone2.b.h.asked.length, gone2.got?.decision], [2, 'deny'])
  const closed = await run(['Show full'], {}, async (f) => rmAsk(f.$, 'aa11bb22cc'))
  assert.deepEqual([closed.b.h.asked.length, closed.got], [1, undefined], 'an ask closed while the note is up opens no second dialog and writes nothing')
  let calls = 0
  const closed2 = await run(['Show full', 'Allow'], {}, async (f) => (++calls === 2 ? rmAsk(f.$, 'aa11bb22cc') : undefined))
  assert.deepEqual([closed2.b.h.asked.length, closed2.got], [2, undefined], 'an Allow on an ask closed while the command is up writes nothing')
  assert.equal(closed2.b.h.toasts.length, 1)
  const closed3 = await run(['Allow'], {}, async (f) => rmAsk(f.$, 'aa11bb22cc'))
  assert.deepEqual([closed3.b.h.asked.length, closed3.got], [1, undefined], 'an Allow on the note of an ask closed meanwhile writes nothing')
  const big = await run(['Deny'], { input: '<'.repeat(6000) })
  assert.deepEqual(big.b.h.asked.map((a) => a.options), [['Deny', 'Leave it']], 'an input that is not JSON skips the note and is Deny alone')
})

test('a long ask goes on from its first lines through its parts only by his own click: Deny, a dismissal, typed words or a closed ask at any step ends it, and only Allow on the last part allows', async () => {
  const input = JSON.stringify({ command: 'x'.repeat(9000) })
  const run = async (answers: unknown[], between?: (f: F, k: number) => Promise<void>) => {
    const f = tiers()
    const b = peer(f, 'sid-boss')
    f.h.sleepMoves = false
    await writeAsk(f.$, mk('aa11bb22cc', { input }))
    await reach(f, 'aa11bb22cc')
    shownBy(b)
    let k = 0
    b.h.askAnswer = async () => {
      await between?.(f, ++k)
      return answers.shift()
    }
    await tickRelay(b)
    await settle()
    const got = await readAnswer(f.$, 'aa11bb22cc')
    return { asked: b.h.asked, at: b.h.asked.length, decision: got?.decision, note: got?.note }
  }
  const ok = await run(['Show full', 'Next', 'Next', 'Allow'])
  assert.deepEqual(ok.asked.map((a) => a.options), [['Show full', 'Deny'], ['Next', 'Deny'], ['Next', 'Deny'], ['Allow', 'Deny']])
  assert.equal(ok.asked.slice(1).map((a) => a.question.slice(a.question.indexOf('\n') + 1)).join('').replaceAll('\u2026\u2026', ''), 'x'.repeat(9000))
  assert.equal(ok.decision, 'allow')
  for (const [answers, at, decision, note] of [[['Deny'], 1, 'deny'], [['Show full', 'Deny'], 2, 'deny'], [['Show full', 'Next', undefined], 3, 'deny'], [['Show full', 'Next', 'Next', 'Deny'], 4, 'deny'], [['Allow'], 1, 'deny', 'Allow'], [['Show full', 'Allow'], 2, 'deny', 'Allow']] as const) {
    const r = await run([...answers])
    assert.deepEqual([r.at, r.decision, r.note], [at, decision, note], answers.join())
  }
  const closed = await run(['Show full', 'Next', 'Next', 'Allow'], async (f, k) => (k === 2 ? rmAsk(f.$, 'aa11bb22cc') : undefined))
  assert.deepEqual([closed.at, closed.decision], [2, undefined], 'an ask closed on the way puts no further part')
})

test('a Bash ask is only ever put as callboard\'s own question: nothing but AskUserQuestion is called, also on the first tick, and a command with a timeout shows its whole input', async () => {
  const { f, boss, click } = await open({ input: '{\n "command": "make",\n "description": "Build it",\n "timeout": 5\n}' })
  assert.deepEqual(boss.h.calls.map((c) => c.tool), ['AskUserQuestion'])
  assert.equal(boss.h.asked[0]!.question, 'lane wants to build it:\n{\n "command": "make",\n "description": "Build it",\n "timeout": 5\n}')
  click('Allow')
  await settle()
  assert.equal((await readAnswer(f.$, 'aa11bb22cc'))?.decision, 'allow')
})

// ---- a relayed question open as a manager turn ends ----
const endTurn = (g: G, over: object = {}) => as(() => turnComplete(g.$, { reason: 'answer', ...over }, noop))

test('a manager turn that ends under an open relayed question closes it and asks again; a click on the closed one writes nothing; one notification, withdrawn when the ask closes', async () => {
  const { f, boss, click } = await open()
  await endTurn(boss, { agentId: 'sub1' })
  assert.equal(boss.h.calls[0]!.signal?.aborted, false, 'a subagent turn closes nothing')
  await endTurn(boss)
  assert.equal(boss.h.calls[0]!.signal?.aborted, true)
  click('Allow')
  await settle()
  assert.equal(await readAnswer(f.$, 'aa11bb22cc'), undefined)
  await tickRelay(boss)
  await settle()
  assert.equal(boss.h.calls.length, 2)
  assert.equal(boss.h.notified.length, 1)
  assert.deepEqual(boss.h.unnotified, [])
  click('Allow')
  await settle()
  assert.equal((await readAnswer(f.$, 'aa11bb22cc'))?.decision, 'allow')
  assert.deepEqual(boss.h.unnotified, ['aa11bb22cc'])
})

// ---- a go request of another session, as the manager shows it ----
const GO = 'go11aa22bb'
const request = (over: Partial<GoAsk> = {}): GoAsk => ({ id: GO, asker: 'sid-lead', text: 'Build the ask tools\nNo merge.', ends: T0 + 15 * MIN, ...over })
// The manager with another session's go request on file, its dialog not answered yet.
const goOpen = async (over: Partial<GoAsk> = {}) => {
  const f = tiers()
  const boss = peer(f, 'sid-boss')
  f.h.sleepMoves = false
  await writeGoAsk(f.$, request(over))
  let click: (x: unknown) => void = () => undefined
  boss.h.askAnswer = () => new Promise((r) => (click = r))
  shownBy(boss)
  await tickRelay(boss)
  await settle()
  return { f, boss, click: (x: unknown) => click(x) }
}

test('a go request of another session is put to the person in the manager\'s chat, naming the asker, with the text whole; Yes and No are written back with what was shown, and no go is written there', async () => {
  for (const [label, yes] of [['Yes', true], ['No', false], [undefined, false]] as const) {
    const { f, boss, click } = await goOpen()
    assert.deepEqual(boss.h.asked, [{ header: 'Go request', question: 'lead requests a go. GO: Build the ask tools\nNo merge.', options: ['No', 'Yes'] }])
    assert.deepEqual(boss.h.notified, [[GO, 'lead waits on you: a go request']])
    click(label)
    await settle()
    assert.deepEqual(await readGoReply(f.$, GO), { ...request(), yes, at: T0 })
    assert.deepEqual([...f.h.files.keys()].filter((k) => k.startsWith(`${V2}/go/`)), [])
    assert.deepEqual(boss.h.unnotified, [GO])
    await tickRelay(boss)
    await settle()
    assert.equal(boss.h.calls.length, 1, 'answered once')
  }
})
test('a go request is notified as it arrives, also while the manager is busy, and waits behind an open relayed question', async () => {
  const busy = tiers()
  const boss = peer(busy, 'sid-boss')
  busy.h.sleepMoves = false
  boss.h.draft = 'half a sentence'
  await writeGoAsk(busy.$, request())
  await tickRelay(boss)
  await tickRelay(boss)
  await settle()
  assert.equal(boss.h.notified.length, 1)
  assert.equal(boss.h.calls.length, 0)
  const { f, boss: b2 } = await open()
  await writeGoAsk(f.$, request())
  await tickRelay(b2)
  await settle()
  assert.equal(b2.h.calls.length, 1)
  assert.deepEqual(b2.h.notified.map((n) => n[0]), ['aa11bb22cc', GO])
})
test('a relayed question cut by a turn\'s end comes back before a go request that arrived meanwhile', async () => {
  const { f, boss } = await open()
  await writeGoAsk(f.$, request())
  await endTurn(boss)
  await settle()
  await tickRelay(boss)
  await settle()
  assert.deepEqual(boss.h.asked.map((a) => a.header), ['Your call', 'Your call'])
})
test('an asker that is gone closes the manager\'s copy, so no click is written that nobody reads', async () => {
  const { f, boss, click } = await goOpen()
  f.h.files.delete(`${HOME}/.claude/sessions/11.json`)
  f.h.now += 11_000
  await tickRelay(boss)
  assert.equal(boss.h.calls[0]!.signal?.aborted, true)
  click('Yes')
  await settle()
  assert.equal(await readGoReply(f.$, GO), undefined)
})
test('an asker whose name another session holds too is shown with its folder and id', async () => {
  const f = tiers()
  const boss = peer(f, 'sid-boss')
  f.h.sleepMoves = false
  f.seed({ sid: 'sid-twin', pid: 13, name: 'lead', cwd: '/w/twin', kind: 'interactive' })
  await writeGoAsk(f.$, request())
  boss.h.askAnswer = () => new Promise(() => undefined)
  shownBy(boss)
  await tickRelay(boss)
  await settle()
  assert.equal(boss.h.asked[0]!.question.split('\n')[0], 'lead (lead, sid-lead) requests a go. GO: Build the ask tools')
})
test('the manager\'s copy of a go request closes when the request goes, is answered, ends, or this session is no longer the manager, and it writes nothing', async () => {
  const cases: ((f: F) => unknown)[] = [
    (f) => rmGoAsk(f.$, GO),
    (f) => writeGoReply(f.$, { ...request(), yes: true, at: T0 }),
    (f) => void (f.h.now = T0 + 15 * MIN),
    (f) => void f.h.files.set(`${HOME}/.claude/callboard/manager-name`, 'OTHER\n'),
    (f) => void window(f),
  ]
  for (const [k, change] of cases.entries()) {
    const { f, boss, click } = await goOpen()
    await change(f)
    f.h.now += 11_000
    await tickRelay(boss)
    assert.equal(boss.h.calls[0]!.signal?.aborted, true, `case ${k}`)
    click('No')
    await settle()
    assert.equal((await readGoReply(f.$, GO))?.yes, k === 1 ? true : undefined, `case ${k}`)
  }
})
test('a go request is neither shown nor notified while a window is on or the OFF file is there, without the guard, for a session that is not live, or when its file does not parse', async () => {
  const cases: [(f: F) => unknown, Partial<GoAsk>][] = [
    [(f) => window(f), {}],
    [(f) => void f.h.files.set(`${HOME}/.claude/callboard/OFF`, ''), {}],
    [(f) => void f.h.files.delete(`${HOME}/.claude/callboard/.protected-checkout`), {}],
    [() => undefined, { asker: 'sid-gone' }],
    [() => undefined, { asker: 'sid-boss' }],
    [() => undefined, { text: ' padded ' }],
    [() => undefined, { ends: T0 + 16 * MIN }],
    [() => undefined, { ends: T0 }],
  ]
  for (const [k, [change, over]] of cases.entries()) {
    const f = tiers()
    const boss = peer(f, 'sid-boss')
    f.h.sleepMoves = false
    await writeGoAsk(f.$, request(over))
    await change(f)
    await tickRelay(boss)
    await settle()
    assert.deepEqual([boss.h.calls.length, boss.h.notified.length], [0, 0], `case ${k}`)
  }
})
test('a go request is no ask: prompt_list does not show it and prompt_answer finds nothing to answer', async () => {
  const { f, boss } = await goOpen()
  assert.deepEqual((await readAsks(f.$)).asks, [])
  const listed = (await as(() => promptListCall(boss.$, {}, noop))) as { result: string }
  assert.doesNotMatch(listed.result, /Build the ask tools/)
  const r = (await as(() => promptAnswerCall(boss.$, { id: GO, decision: 'allow' }, noop))) as { deny: string }
  assert.ok(r.deny)
  assert.equal(await readGoReply(f.$, GO), undefined)
})
