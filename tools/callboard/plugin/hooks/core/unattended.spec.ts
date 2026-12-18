import { test } from 'node:test'
import assert from 'node:assert/strict'
import { parseSpan, readWindow } from './unattended.ts'
import type { WindowReading } from './model.ts'
import { NOW } from '../../test/gen.ts'

test('the span: Nm, Nh and HH:MM, between 30 minutes and 14 hours from now; anything else is refused', () => {
  assert.deepEqual(parseSpan('', NOW), { op: 'state' })
  assert.deepEqual(parseSpan('off', NOW), { op: 'off' })
  assert.deepEqual(parseSpan('8h', NOW), { op: 'on', end: NOW + 8 * 3_600_000 })
  assert.deepEqual(parseSpan('90m', NOW), { op: 'on', end: NOW + 90 * 60_000 })
  assert.deepEqual(parseSpan('1.5 h', NOW), { op: 'on', end: NOW + 90 * 60_000 })
  assert.equal(parseSpan('29m', NOW).op, 'short')
  assert.equal(parseSpan('15h', NOW).op, 'long')
  // Bounds of the caller's own: a go's, 30 minutes to 24 hours.
  const go = (s: string) => parseSpan(s, NOW, 30 * 60_000, 24 * 3_600_000)
  assert.deepEqual([go('29m').op, go('30m').op, go('24h'), go('1441m').op, go('40m').op], ['short', 'on', { op: 'on', end: NOW + 24 * 3_600_000 }, 'long', 'on'])
  assert.equal(parseSpan('40m', NOW, 45 * 60_000).op, 'short')
  for (const bad of ['8', 'tomorrow', '25:00', 'on', '-1h']) assert.deepEqual(parseSpan(bad, NOW), { op: 'bad' })
  // HH:MM is the next such local time, from a pinned local 22:00.
  const ten = new Date(NOW)
  ten.setHours(22, 0, 0, 0)
  const t = ten.getTime()
  const local = (h: number, m: number, day = 0) => new Date(ten.getFullYear(), ten.getMonth(), ten.getDate() + day, h, m).getTime()
  assert.deepEqual(parseSpan('23:30', t), { op: 'on', end: local(23, 30) })
  assert.deepEqual(parseSpan('06:15', t), { op: 'on', end: local(6, 15, 1) })
  assert.deepEqual(parseSpan('22:10', t), { op: 'short' })
  assert.deepEqual(parseSpan('21:00', t), { op: 'long' })
})

test('the window file: on only inside its span; no file is off; a failed read keeps the last good reading until it ends, and with none is unknown', () => {
  const w = { start: NOW - 1000, end: NOW + 3_600_000 }
  const on: WindowReading = { state: 'on', window: w }
  assert.deepEqual(readWindow({ ...w, readAt: 5 }, NOW), on, 'a field it does not know is left out')
  assert.deepEqual(readWindow(w, w.end), { state: 'off' })
  assert.deepEqual(readWindow(undefined, NOW), { state: 'off' })
  assert.deepEqual(readWindow('unreadable', NOW), { state: 'unknown' })
  assert.deepEqual(readWindow({ start: NOW, end: NOW + 20 * 3_600_000 }, NOW), { state: 'unknown' })
  assert.deepEqual(readWindow('unreadable', NOW, on), on)
  assert.deepEqual(readWindow('unreadable', w.end, on), { state: 'off' })
  assert.deepEqual(readWindow(null, NOW, { state: 'off' }), { state: 'off' })
})
