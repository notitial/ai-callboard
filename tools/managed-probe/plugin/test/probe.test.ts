import { expect, mock, test } from 'claude-code/testing'

// The engine beneath the probe: a clock the test moves and a file system that keeps what is written.
function engine(on: any) {
  const files = new Map<string, string>()
  const clock = mock.clock(on, { now: 1_700_000_000_000 })
  on('session.start', (_: any, e: any) => ({ cwd: e.cwd }))
  on('state.get', () => ({ value: { value: [{ name: 'sec-default', scope: 'builtin', state: 'enabled' }], version: 1 } }))
  on('command.register', (_: any, e: any) => ({ value: { command: e.name } }))
  on('fs.write', (_: any, e: any) => (files.set(e.path, e.text ?? e.data), { value: undefined }))
  on('tool.check', (_: any, e: any) => ({ decision: e.tool_use_id === undefined ? 'ask' : 'allow', reason: 'default mode' }))
  on('tool.call', () => ({ result: 'ran', text: 'ran' }))
  return { files, clock }
}
const rows = (files: Map<string, string>) => JSON.parse(files.get('/tmp/mgprobe/results.json')!).entries as { kind: string; [k: string]: unknown }[]

test('a marked Bash call is answered in place; one without a marker passes through', async ($, on) => {
  const { files } = engine(on)
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  expect((await $.tool.call({ tool: 'Bash', command: 'echo MGPROBE-p2-result' } as any)).result).toContain('answered in place')
  expect((await $.tool.call({ tool: 'Bash', command: 'echo MGPROBE-p2-deny' } as any)).deny).toContain('denied by the tool.call hook')
  expect((await $.tool.call({ tool: 'Bash', command: 'echo plain' } as any)).result).toBe('ran')
  expect(rows(files).filter((r) => r.kind === 'session-plugins')[0]!.guardNames).toEqual(['sec-default:builtin'])
})
test('P1: a call that would ask is held 2 minutes, with its verdict logged, then goes on', async ($, on) => {
  const { files, clock } = engine(on)
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  let done = false
  const call = $.tool.call({ tool: 'Bash', command: 'touch /tmp/mgprobe/MGPROBE-p1-hold' } as any).then((r) => ((done = true), r))
  await clock.advance(119_000)
  expect(done).toBe(false)
  await clock.advance(2_000)
  expect((await call).result).toBe('ran')
  const r = rows(files)
  expect(r.find((x) => x.kind === 'p1-start')!.check).toMatchObject({ decision: 'ask' })
  expect(r.find((x) => x.kind === 'p1-held')!.heldMs).toBeGreaterThanOrEqual(120_000)
})
test('/probe report asks for the guard control before it judges the guard', async ($, on) => {
  engine(on)
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  expect((await $.command.run({ command: 'probe', args: 'report' } as any)).text).toContain('Guard control not run yet')
})
