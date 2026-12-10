'use strict'
const test = require('node:test')
const assert = require('node:assert/strict')
const { createRolePill } = require('./role-pill.js')
const { createGroups, tierOf } = require('./groups.js')

const S = (n) => `${String(n).padStart(8, '0')}-0000-4000-8000-000000000000`
const pill = (tier, config = '{}') => createRolePill({ tierOfSession: async () => tier, readConfig: async () => config })

test('each tier gives its role in capitals, a conductor CONDUCTOR and a lane LANE; no tier gives nothing', async () => {
  assert.equal(await pill('Manager').role(S(1)), 'MANAGER')
  assert.equal(await pill('Conductor').role(S(1)), 'CONDUCTOR')
  assert.equal(await pill('Lead').role(S(1)), 'LEAD')
  assert.equal(await pill('Lanes').role(S(1)), 'LANE')
  assert.equal(await pill(undefined).role(S(1)), '')
  assert.equal(await pill('Constructor').role(S(1)), '', 'a name that is not a tier is no role')
  assert.equal(await pill('toString').role(S(1)), '', 'nor one the object prototype holds')
})

test('the pill is on unless the config file holds exactly rolepill false; a missing, broken or odd file leaves it on', async () => {
  assert.equal(await pill('Lead', '{"rolepill":false}').role(S(1)), '')
  assert.equal(await pill('Lead', '{"rolepill":true}').role(S(1)), 'LEAD')
  assert.equal(await pill('Lead', '{"keepalive":false}').role(S(1)), 'LEAD')
  assert.equal(await pill('Lead', '{"rolepill":"off"}').role(S(1)), 'LEAD')
  assert.equal(await pill('Lead', 'not json').role(S(1)), 'LEAD')
  assert.equal(await pill('Lead', 'null').role(S(1)), 'LEAD')
  const missing = createRolePill({ tierOfSession: async () => 'Lead', readConfig: async () => { throw Object.assign(new Error('no file'), { code: 'ENOENT' }) } })
  assert.equal(await missing.role(S(1)), 'LEAD')
})

test('no session id yet, or a lookup that throws, gives unknown (null), which is not "no role"', async () => {
  for (const sid of [undefined, null, 5, {}, ['x']]) assert.equal(await pill('Lead').role(sid), null, 'a panel whose session has not started yet is asked again')
  assert.equal(await pill('Lead', '{"rolepill":false}').role(undefined), '', 'off is nothing to show, with or without an id')
  const boom = createRolePill({ tierOfSession: async () => { throw new Error('bad table') }, readConfig: async () => '{}' })
  assert.equal(await boom.role(S(1)), null)
  const off = createRolePill({ tierOfSession: async () => { throw new Error('bad table') }, readConfig: async () => '{"rolepill":false}' })
  assert.equal(await off.role(S(1)), '', 'off is answered before any read')
})

test('tierOf is the sidebar groups rule: the manager, a conductor, a lead, a lane; a loose or off row has none', () => {
  const table = { [S(1)]: { lead: {} }, [S(2)]: { under: S(1) }, [S(3)]: {}, [S(4)]: { under: S(1), off: true }, [S(6)]: { lead: { conductor: true } }, [S(7)]: { lead: { conductor: true, minted: true }, under: S(6) } }
  const got = (n) => tierOf(table, S(8), S(n))
  assert.deepEqual([1, 2, 3, 4, 6, 7, 8].map(got), ['Lead', 'Lanes', undefined, undefined, 'Conductor', 'Lead', 'Manager'])
})

test('tierOfSession reads the table, the registry and the manager-name file: the oldest proven row with the name is the manager; a read in doubt throws', async () => {
  const rows = [{ sessionId: S(1), cwd: '/w/a', pid: 101, name: 'BOSS', procStart: '2026-11-21T09:00:00Z' }, { sessionId: S(2), cwd: '/w/a', pid: 102, procStart: '2026-11-21T09:00:00Z' }]
  const make = (complete, table) => createGroups({
    vscode: {}, state: {}, workspaceFolders: () => ['/w/a'], alive: () => true, startOf: async (pid) => rows.find((r) => r.pid === pid)?.procStart,
    registry: { list: async () => Object.defineProperty([...rows], 'complete', { value: complete }) }, loadTable: async () => table, managerName: async () => 'BOSS',
  })
  const g = make(true, { [S(2)]: { under: S(1) } })
  assert.equal(await g.tierOfSession(S(1)), 'Manager')
  assert.equal(await g.tierOfSession(S(2)), 'Lanes')
  assert.equal(await g.tierOfSession(S(3)), undefined)
  await assert.rejects(make(false, {}).tierOfSession(S(1)), /doubt/, 'an incomplete registry read is in doubt, not "no tier"')
  assert.equal(await make(true, null).tierOfSession(S(1)), 'Manager', 'a missing table is the empty table')
})
