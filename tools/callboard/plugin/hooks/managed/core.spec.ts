import { test } from 'node:test'
import assert from 'node:assert/strict'
import { DROP_FROM, SAME_MS, briefDue, compactDrop, sameCompaction } from './core.ts'

test('briefDue: on the first prompt, after the body changed and after a compaction stamped since; never with no body or on a slash command', () => {
  const sent = { body: 'b', at: 100 }
  assert.equal(briefDue(undefined, 'b', undefined, false), true, 'first prompt of the session')
  assert.equal(briefDue(sent, 'b', undefined, false), false, 'sent, nothing since')
  assert.equal(briefDue(sent, 'b', 50, false), false, 'a compaction before the send')
  assert.equal(briefDue(sent, 'b', 100, false), false, 'a compaction stamped at the send itself')
  assert.equal(briefDue(sent, 'b', 101, false), true, 'a compaction after the send')
  assert.equal(briefDue(sent, 'c', undefined, false), true, 'the role, parent or rules changed')
  assert.equal(briefDue(undefined, undefined, 101, false), false, 'a session with no briefing')
  assert.equal(briefDue(undefined, 'b', 101, true), false, 'a slash command')
})

test('compactDrop: a fall to half or less from at least DROP_FROM tokens; a rise, a small fall, a small context or no earlier reading is none', () => {
  assert.equal(compactDrop(300_000, 30_000), true)
  assert.equal(compactDrop(300_000, 150_000), true, 'exactly half')
  assert.equal(compactDrop(300_000, 150_001), false, 'just over half')
  assert.equal(compactDrop(DROP_FROM, DROP_FROM / 2), true, 'at the floor')
  assert.equal(compactDrop(DROP_FROM - 1, 0), false, 'under the floor')
  assert.equal(compactDrop(100_000, 120_000), false, 'a rise')
  assert.equal(compactDrop(undefined, 10_000), false, 'no earlier reading')
})

test('sameCompaction: a report within SAME_MS of a booking is the booked one; none booked, or one SAME_MS ago, is not', () => {
  assert.equal(sameCompaction(undefined, 1_000), false)
  assert.equal(sameCompaction(1_000, 1_000), true, 'at the booking itself')
  assert.equal(sameCompaction(1_000, 1_000 + SAME_MS - 1), true)
  assert.equal(sameCompaction(1_000, 1_000 + SAME_MS), false)
})
