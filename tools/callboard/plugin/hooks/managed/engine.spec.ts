import { test } from 'node:test'
import assert from 'node:assert/strict'
import { HOME, MIN, T0, V2, fake } from '../../test/fake.ts'
import { getUp, mem, patchUp, resetSession } from '../engine/mem.ts'
import { promptCompose } from '../engine/commands.ts'
import { submitOwn } from '../engine/io.ts'
import { getView } from '../engine/store.ts'
import { postToolHook } from '../engine/tick.ts'
import { postCompact, requestTick, turnStart } from '../engine/upkeep.ts'
import { T } from '../texts.ts'
import { GUARD_FILES, briefSubmit, guardStart, measureDrop, midTick, ownCompacted } from './engine.ts'

type F = ReturnType<typeof fake>
const next = async (e: any) => e
const FRAME = '[callboard] This note comes from the callboard plugin, not the person.'
const flush = () => new Promise((r) => setImmediate(r))
// A lane under the manager, interactive, its own row `status` as given; the switch on unless `on` is false.
function lane(on = true, status = 'idle'): F {
  const f = fake()
  f.seed({ sid: 'sid-me', pid: 10, name: 'me', cwd: '/w/me', kind: 'interactive', status })
  f.seed({ sid: 'sid-boss', pid: 11, name: 'BOSS', kind: 'interactive' })
  f.h.files.set(`${HOME}/.claude/callboard/manager-name`, 'BOSS\n')
  f.table({ 'sid-me': { name: 'me', folder: '/w/me', under: 'sid-boss' } })
  if (on) f.h.files.set(`${V2}/config.json`, JSON.stringify({ managed: true }))
  return f
}
// A lead with a lane that is gone: a check-in is owed.
function lead(on = true, status = 'busy'): F {
  const f = fake()
  f.seed({ sid: 'sid-me', pid: 10, name: 'me', cwd: '/w/me', kind: 'interactive', status })
  f.table({ 'sid-me': { name: 'me', folder: '/w/me', lead: { repos: [] } }, 'sid-ghost': { name: 'ghost', folder: '/w/kid', under: 'sid-me', goneAt: T0 - 1000 } })
  if (on) f.h.files.set(`${V2}/config.json`, JSON.stringify({ managed: true }))
  mem.since = T0 - MIN
  return f
}
const prompt = (f: F, e: object = {}, n: (x: any) => Promise<any> = next) => briefSubmit(f.$, { text: 'hi', wait: false, origin: { kind: 'composer' }, ...e }, n)
const ctx = async (f: F, e: object = {}): Promise<string[] | undefined> => (await prompt(f, e)).context
const compacting = (f: F) => patchUp(f.$, (u) => ({ ...u, req: { focus: 'f', continuation: 'c', phase: 'compacting', at: T0, compactingAt: T0, sid: 'sid-me' } }))
const measure = (f: F, tokens: number) => measureDrop(f.$, { context: { tokens }, changed: ['context'] }, next)

// ---- the briefing ----
test('switch off: the prompt passes unchanged and the classic hooks act as before', async () => {
  const f = lane(false)
  assert.equal(await ctx(f), undefined)
  const out = await promptCompose(f.$, { traits: [], tools: ['mcp__callboard__request_compact'] }, async () => ({ sections: [] }))
  assert.ok(out.sections[0].text.startsWith(FRAME))
  await postCompact(f.$, {}, next)
  assert.equal((await getUp(f.$)).counters.lastCompactMs, T0)
})
test('switch on: the classic hooks step aside; PostToolUse still passes the result on', async () => {
  const f = lane()
  const out = await promptCompose(f.$, { traits: [], tools: ['mcp__callboard__request_compact'] }, async () => ({ sections: [{ id: 'base', text: 'b', scope: 'shared' }] }))
  assert.deepEqual(out.sections.map((s: { id: string }) => s.id), ['base'])
  await postCompact(f.$, {}, next)
  assert.equal((await getUp(f.$)).counters.lastCompactMs, undefined)
  const l = lead()
  l.h.usage = { context: { tokens: 320_000 } }
  const r = await postToolHook(l.$, {}, async () => ({ result: 'x' }))
  assert.deepEqual(r, { result: 'x' })
})
test('switch on: the briefing rides on the first prompt as context, then again only after a compaction or a change of role; never on a slash command or for an off session', async () => {
  const f = lane()
  const first = await ctx(f)
  assert.equal(first?.length, 1)
  assert.ok(first![0]!.startsWith(FRAME) && first![0]!.includes('`BOSS`'))
  assert.equal(await ctx(f), undefined, 'sent once')
  f.h.now += 1000
  await ownCompacted(f.$)
  assert.ok((await ctx(f))?.[0]!.startsWith(FRAME), 'after a compaction')
  assert.equal(await ctx(f), undefined)
  f.table({ 'sid-me': { name: 'me', folder: '/w/me', lead: { repos: ['/r'] } } })
  mem.view = undefined
  assert.match((await ctx(f))![0]!, /Callboard parent/, 'after a change of role')
  const c = lane()
  assert.equal(await ctx(c, { command: { name: 'compact', args: '' } }), undefined, 'a slash command')
  assert.ok((await ctx(c))?.[0]!.startsWith(FRAME), 'the next plain prompt has it')
  const off = lane()
  off.table({ 'sid-me': { name: 'me', folder: '/w/me', under: 'sid-boss', off: true } })
  assert.equal(await ctx(off), undefined)
})
test('the briefing keeps the context already attached, and is owed again when the prompt does not enter', async () => {
  const f = lane()
  assert.deepEqual((await ctx(f, { context: ['other'] }))!.slice(0, 1), ['other'])
  const g = lane()
  await prompt(g, {}, async () => ({ drop: 'no' }))
  assert.equal(mem.managed.brief, undefined)
  await assert.rejects(prompt(g, {}, async () => Promise.reject(new Error('x'))))
  assert.equal(mem.managed.brief, undefined)
  assert.ok((await ctx(g))?.[0]!.startsWith(FRAME))
})
test('a turn of the plugin\'s own (a lane\'s cue, a handover\'s note) carries the briefing after its text, once; the keepalive ping does not, nor anything with the switch off', async () => {
  const f = lane()
  const ping = T.keepalive({})
  await submitOwn(f.$, ping, false)
  assert.equal(f.h.submitted.at(-1), ping, 'the ping goes bare')
  await submitOwn(f.$, '[callboard] You are lane me.')
  const sent = f.h.submitted.at(-1)!
  assert.ok(sent.startsWith('[callboard] You are lane me.\n\n' + FRAME) && sent.endsWith('typed by the person and is theirs.'), 'nothing follows the end line')
  await turnStart(f.$, { text: sent }, next)
  assert.equal(mem.own.has('[callboard] You are lane me.'), false, 'its turn is still told as the plugin\'s')
  assert.equal(await ctx(f), undefined, 'the next prompt carries no second copy')
  await submitOwn(f.$, '[callboard] notice', false)
  assert.equal(f.h.submitted.at(-1), '[callboard] notice', 'sent once')
  resetSession()
  await submitOwn(f.$, '[callboard] This session continues me by a handover.', false)
  assert.ok(f.h.submitted.at(-1)!.includes('by a handover.\n\n' + FRAME), 'the handover\'s note, after the /clear, carries it')
  const g = lane()
  g.$.prompt.submit = async () => Promise.reject(new Error('x'))
  await assert.rejects(submitOwn(g.$, '[callboard] Resume lane me.'))
  assert.equal(mem.managed.brief, undefined, 'owed again when it did not enter')
  const off = lane(false)
  await submitOwn(off.$, '[callboard] You are lane me.')
  assert.equal(off.h.submitted.at(-1), '[callboard] You are lane me.')
})

// ---- the compaction ----
test('the compact command\'s promise books its compaction; a later fall is the same one, a stale high reading between them included', async () => {
  const f = lane()
  await measure(f, 300_000)
  await compacting(f)
  f.h.now += 1000
  await ownCompacted(f.$)
  const up = await getUp(f.$)
  assert.equal(up.req?.phase, 'compacted')
  assert.equal(up.counters.lastCompactMs, T0 + 1000)
  f.h.now += 1000
  await measure(f, 300_000)
  f.h.now += 1000
  await measure(f, 30_000)
  assert.equal((await getUp(f.$)).counters.lastCompactMs, T0 + 1000, 'the drop after the promise books nothing')
})
test('a fall seen before the promise settles books the session\'s own compaction and sends nothing into the turn; the promise then books nothing', async () => {
  const f = lane(true, 'busy')
  await ctx(f)
  await measure(f, 300_000)
  await compacting(f)
  f.h.now += 1000
  await measure(f, 30_000)
  assert.equal((await getUp(f.$)).req?.phase, 'compacted')
  assert.equal((await getUp(f.$)).counters.lastCompactMs, T0 + 1000)
  assert.equal(f.h.submits.length, 0, 'its resume note carries the briefing')
  f.h.now += 1000
  await ownCompacted(f.$)
  assert.equal((await getUp(f.$)).counters.lastCompactMs, T0 + 1000)
})
test('the request\'s own compaction ends through the command\'s promise, and the resume note follows at idle with the briefing after it', async () => {
  const f = lane(true)
  await ctx(f)
  f.h.now += 1000
  f.h.usage = { context: { tokens: 150_000 } }
  await patchUp(f.$, (u) => ({ ...u, req: { focus: 'f', continuation: 'Next: c.', phase: 'armed', at: T0, sid: 'sid-me' } }))
  await requestTick(f.$, 'sid-me')
  await flush()
  assert.equal((await getUp(f.$)).req?.phase, 'compacted')
  await requestTick(f.$, 'sid-me')
  const note = f.h.submitted.at(-1)!
  assert.ok(note.indexOf('Next: c.') >= 0 && note.indexOf('Next: c.') < note.indexOf(FRAME))
})
test('switch off: neither the promise nor a fall books anything', async () => {
  const f = lane(false)
  await compacting(f)
  await ownCompacted(f.$)
  await measure(f, 300_000)
  await measure(f, 30_000)
  assert.equal((await getUp(f.$)).req?.phase, 'compacting')
  assert.equal((await getUp(f.$)).counters.lastCompactMs, undefined)
})
test('an autocompact in a turn sends the briefing into that turn at once, and the next prompt does not carry it again', async () => {
  const f = lane(true, 'busy')
  await ctx(f)
  await measure(f, 300_000)
  f.h.now += 1000
  await measure(f, 30_000)
  assert.equal(f.h.submits.length, 1)
  assert.equal(f.h.submits[0]!.wait, false)
  assert.ok(f.h.submits[0]!.text.startsWith(FRAME))
  assert.equal(await ctx(f), undefined)
})
test('an autocompact between turns sends nothing: the next prompt carries the briefing; so does it when the send into the turn fails', async () => {
  const f = lane(true, 'idle')
  await ctx(f)
  await measure(f, 300_000)
  f.h.now += 1000
  await measure(f, 30_000)
  assert.equal(f.h.submits.length, 0)
  assert.ok((await ctx(f))?.[0]!.startsWith(FRAME))
  const g = lane(true, 'busy')
  await ctx(g)
  g.$.prompt.submit = async () => Promise.reject(new Error('no wait:false'))
  await measure(g, 300_000)
  g.h.now += 1000
  await measure(g, 30_000)
  assert.ok((await ctx(g))?.[0]!.startsWith(FRAME))
})

// ---- the mid-turn texts ----
test('in a turn the tick sends the owed check-in once, into the turn; between turns and with the switch off it sends nothing', async () => {
  const f = lead()
  await midTick(f.$, 'sid-me', await getView(f.$, true), f.h.now)
  assert.equal(f.h.submits.length, 1)
  assert.equal(f.h.submits[0]!.wait, false)
  assert.match(f.h.submits[0]!.text, /Check-in[\s\S]*ghost/)
  await midTick(f.$, 'sid-me', await getView(f.$, true), f.h.now)
  assert.equal(f.h.submits.length, 1, 'its keys are spent')
  // One fake at a time: a fake resets the module memory the other would read.
  for (const [on, status] of [[true, 'idle'], [false, 'busy']] as const) {
    const g = lead(on, status)
    await midTick(g.$, 'sid-me', await getView(g.$, true), g.h.now)
    assert.equal(g.h.submits.length, 0)
  }
})
test('in a turn the size nudge goes first, one text a tick, and the check-in at the next', async () => {
  const f = lead()
  f.h.usage = { context: { tokens: 320_000 } }
  const view = async () => getView(f.$, true)
  await midTick(f.$, 'sid-me', await view(), f.h.now)
  assert.equal(f.h.submits.length, 1)
  assert.match(f.h.submits[0]!.text, /300k/)
  await midTick(f.$, 'sid-me', await view(), f.h.now)
  assert.equal(f.h.submits.length, 2)
  assert.match(f.h.submits[1]!.text, /ghost/)
})
test('a size nudge that does not enter is not counted: the next tick sends it', async () => {
  const f = lead()
  f.h.usage = { context: { tokens: 320_000 } }
  const send = f.$.prompt.submit
  f.$.prompt.submit = async () => Promise.reject(new Error('no'))
  await assert.rejects(midTick(f.$, 'sid-me', await getView(f.$, true), f.h.now))
  assert.equal((await getUp(f.$)).counters.lastNudgeMs, undefined)
  f.$.prompt.submit = send
  await midTick(f.$, 'sid-me', await getView(f.$, true), f.h.now)
  assert.match(f.h.submits.at(-1)!.text, /300k/)
})
test('a check-in that does not enter keeps its keys owed', async () => {
  const f = lead()
  const view = async () => getView(f.$, true)
  const send = f.$.prompt.submit
  f.$.prompt.submit = async () => Promise.reject(new Error('no'))
  await assert.rejects(midTick(f.$, 'sid-me', await view(), f.h.now))
  f.$.prompt.submit = send
  await midTick(f.$, 'sid-me', await view(), f.h.now)
  assert.match(f.h.submits.at(-1)!.text, /ghost/)
})

// ---- the switch ----
test('where an organization\'s settings are installed and the switch is off, the person is told once how to turn it on', async () => {
  const f = lane(false)
  await guardStart(f.$, {}, next)
  assert.equal(f.h.toasts.length, 0, 'no guard file')
  f.h.files.set(GUARD_FILES[1]!, '{}')
  await guardStart(f.$, {}, next)
  await guardStart(f.$, {}, next)
  assert.deepEqual(f.h.toasts, [T['toast.guard']({})])
  assert.match(f.h.toasts[0]!, /\/callboard config managed on/)
  const on = lane(true)
  on.h.files.set(GUARD_FILES[0]!, '{}')
  await guardStart(on.$, {}, next)
  assert.equal(on.h.toasts.length, 0)
})
