// Managed mode: callboard without the hooks an organization's guard skips (`classic.*`, `prompt.compose`). Pure: when the briefing rides on a prompt, and when a fall in the
// context reads as a compaction. The adapter is engine.ts beside it.

// The briefing last sent in this session, and when.
export type Sent = { body: string; at: number }

// The briefing goes on this prompt when the session has one and the prompt is not a slash command, and none was sent yet in this session, or the body changed since (a role,
// a parent, `/lead`, `/conductor`, the manager's rules), or a compaction was stamped after the last send. A session's start, a `/clear` and a `/resume` empty `last`.
export function briefDue(last: Sent | undefined, body: string | undefined, lastCompactMs: number | undefined, command: boolean): boolean {
  if (body === undefined || command) return false
  return last === undefined || last.body !== body || (lastCompactMs ?? 0) > last.at
}

// A compaction leaves the context at a fraction of what it was: a fall to half or less, from at least DROP_FROM tokens. No earlier reading is no fall.
export const DROP_FROM = 40_000
export function compactDrop(prev: number | undefined, now: number): boolean {
  return prev !== undefined && prev >= DROP_FROM && now <= prev / 2
}
