// Throwaway probe mod, part 7 (P7): a catch-all tool.call hook that only passes every call on and logs it.
// Load it alone in a session and compare Bash live output, a WebFetch and an MCP tool with a session that has no mod.
// Writes /tmp/mgprobe/p7.json: tool names and timings only.
import type { Register } from 'claude-code'

const FILE = '/tmp/mgprobe/p7.json'
const rows: Record<string, unknown>[] = []
let queue: Promise<unknown> = Promise.resolve()

async function log($: any, row: Record<string, unknown>): Promise<void> {
  rows.push({ at: await $.clock.now(), ...row })
  const text = JSON.stringify({ note: 'p7: at is epoch ms', rows }, null, 1)
  queue = queue.then(() => $.fs.write(FILE, text)).catch(() => undefined)
  await queue
}

export const register: Register = (on) => {
  on('tool.call', async ($: any, e: any, next: any) => {
    const a = await $.clock.now()
    await log($, { kind: 'start', tool: e.tool, agent: e.agentId ?? null })
    const out = await next(e)
    const b = await $.clock.now()
    await log($, { kind: 'end', tool: e.tool, ms: b - a, deny: out?.deny, isError: out?.isError, textLength: typeof out?.text === 'string' ? out.text.length : null })
    return out
  }).catch(($: any, e: any, next: any) => next(e))
}
