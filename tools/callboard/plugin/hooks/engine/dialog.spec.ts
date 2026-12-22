import { test } from 'node:test'
import assert from 'node:assert/strict'
import { MIN, T0, V2, fake } from '../../test/fake.ts'
import { goDialog, stopDialog } from '../ui.ts'
import { permissionRequest } from './ask-hook.ts'
import { busyRefusal, personDialog } from './dialog.ts'
import { mem } from './mem.ts'
import { getView } from './store.ts'
import { relayTick } from './relay.ts'

const yes = goDialog('work').options[0]!.label
type F = ReturnType<typeof fake>
// The tick that closes an open dialog (the first lines of relayTick, before every gate).
const tick = async (f: F) => relayTick(f.$, 'sid-me', await getView(f.$, true), f.h.now)
const never = (f: F) => void (f.h.askAnswer = () => new Promise(() => undefined))
const tick0 = () => new Promise((r) => setImmediate(r))

test('personDialog opens only while the window reads off, and an answer is only a label it offered', async () => {
  const f = fake()
  const spec = goDialog('work')
  f.h.askAnswer = async () => yes
  assert.deepEqual(await personDialog(f.$, 'go', spec), { label: yes })
  assert.equal(mem.proxy, undefined)
  f.h.askAnswer = async () => 'not a button'
  assert.deepEqual(await personDialog(f.$, 'go', spec), { no: 'declined' }, 'any other text is his own words, which are no Yes')
  f.h.askAnswer = async () => undefined
  assert.deepEqual(await personDialog(f.$, 'go', spec), { no: 'declined' }, 'a dismissal is a decline, not an answer')
  f.h.askAnswer = async () => ({ result: { questions: [], answers: { [spec.question]: 'yes, but later' } } })
  assert.deepEqual(await personDialog(f.$, 'go', spec), { no: 'declined' }, 'his own words are a decline')
  f.h.files.set(`${V2}/unattended.json`, JSON.stringify({ start: T0 - MIN, end: T0 + 60 * MIN }))
  mem.win = undefined
  const asked = f.h.asked.length
  assert.deepEqual(await personDialog(f.$, 'go', spec), { no: 'unattended' })
  assert.equal(f.h.asked.length, asked, 'a window on opens no dialog')
})

test('personDialog reads the window anew: a window turned on within the 10 s a reading is kept still refuses', async () => {
  const f = fake()
  await personDialog(f.$, 'go', goDialog('work'))
  f.h.files.set(`${V2}/unattended.json`, JSON.stringify({ start: T0, end: T0 + 60 * MIN }))
  const asked = f.h.asked.length
  assert.deepEqual(await personDialog(f.$, 'go', goDialog('work')), { no: 'unattended' })
  assert.equal(f.h.asked.length, asked)
})

test('a pick counts only for a dialog the hook saw go to the person: with a hook beneath deciding it, the pick is no answer', async () => {
  const f = fake()
  const decided = Object.assign(async () => ({ decision: { behavior: 'allow' } }), { origin: { plugin: 'callboard', tier: 'user' } })
  f.h.permission = (e) => permissionRequest(f.$, e, decided)
  f.h.askAnswer = async () => yes
  assert.deepEqual(await personDialog(f.$, 'go', goDialog('work')), { no: 'error' })
  assert.equal(mem.proxy, undefined)
})

test('a go or a force stop is closed by callboard when its time is up: no question is left to click, and the result is a timeout', async () => {
  for (const [kind, spec] of [['go', goDialog('work')], ['stop', stopDialog('kid')]] as const) {
    const f = fake()
    never(f)
    const done = personDialog(f.$, kind, spec, 5 * MIN)
    await tick0()
    assert.equal(mem.proxy?.kind, kind)
    assert.equal(mem.proxy?.shown, true, 'the plugin\'s own hook saw it go to the person')
    assert.equal(mem.proxy?.ends, T0 + 5 * MIN)
    f.h.now = T0 + 5 * MIN - 1
    await tick(f)
    assert.equal(mem.proxy?.ctrl.signal.aborted, false, 'still open before its time')
    f.h.now = T0 + 5 * MIN
    await tick(f)
    assert.equal(mem.proxy?.ctrl.signal.aborted, true)
    assert.deepEqual(await done, { no: 'timeout' })
    assert.equal(mem.proxy, undefined)
  }
})

test('a Yes that lands after the limit, before the tick closed the dialog, is no answer', async () => {
  const f = fake()
  let click: (s: string) => void = () => undefined
  f.h.askAnswer = () => new Promise((r) => (click = r as (s: string) => void))
  const done = personDialog(f.$, 'go', goDialog('work'), 5 * MIN)
  await tick0()
  f.h.now = T0 + 5 * MIN + 1
  click(yes)
  assert.deepEqual(await done, { no: 'timeout' })
})

test('a question the engine closed by itself while the person was away is put again, and answered the second time; at the limit it is not put again', async () => {
  const f = fake()
  const away = { result: { questions: [], answers: {}, afkTimeoutMs: 60_000 } }
  let n = 0
  f.h.askAnswer = async () => (++n === 1 ? away : yes)
  assert.deepEqual(await personDialog(f.$, 'go', goDialog('work')), { label: yes })
  assert.equal(n, 2)
  n = 0
  f.h.askAnswer = async () => {
    n++
    f.h.now = T0 + 20 * MIN
    return away
  }
  assert.deepEqual(await personDialog(f.$, 'go', goDialog('work'), 15 * MIN), { no: 'timeout' })
  assert.equal(n, 1)
  assert.equal(mem.proxy, undefined)
})

test('a window that turns on closes an open go dialog at the next tick, and nothing was answered', async () => {
  const f = fake()
  never(f)
  const done = personDialog(f.$, 'go', goDialog('work'), 15 * MIN)
  await tick0()
  f.h.files.set(`${V2}/unattended.json`, JSON.stringify({ start: T0, end: T0 + 60 * MIN }))
  mem.win = undefined
  await tick(f)
  assert.deepEqual(await done, { no: 'error' })
  assert.equal(mem.proxy, undefined)
})

test('the slot is taken before any wait: two dialogs started in the same moment open one, and the tick leaves a dialog with no end yet alone', async () => {
  const f = fake()
  never(f)
  const first = personDialog(f.$, 'go', goDialog('work'), 15 * MIN)
  const second = personDialog(f.$, 'stop', stopDialog('kid'))
  assert.deepEqual(await second, { no: 'busy' })
  assert.equal(mem.proxy?.kind, 'go')
  assert.equal(mem.proxy?.ends, undefined, 'taken, and not yet given its end')
  await tick(f)
  assert.equal(mem.proxy?.ctrl.signal.aborted, false)
  await tick0()
  mem.proxy!.ctrl.abort()
  await first
})

test('one question at a time: a second dialog is busy, and the refusal names the open one and when it closes', async () => {
  const f = fake()
  never(f)
  const first = personDialog(f.$, 'go', goDialog('work'), 15 * MIN)
  await tick0()
  assert.deepEqual(await personDialog(f.$, 'stop', stopDialog('kid')), { no: 'busy' })
  assert.match(((): string => { const r = busyRefusal('go_request'); return `${r.msg} ${r.p.target} ${r.p.detail}` })(), /refuse\.dialog-open go \d{4}-\d\d-\d\d \d\d:\d\d/)
  mem.proxy!.ctrl.abort()
  await first
  assert.equal(mem.proxy, undefined)
})
