// The message ids, and the parameters each text takes. The core returns `{ act, msg, p }`; a text of `texts.ts` states its own parameters, and `Fixed` is read off them, so an unknown id or a
// wrong parameter fails a type check. A family written `${...}` is one id per member of the named union. Types only: nothing of `texts.ts` runs here.
import type { Fixed } from '../texts.ts'
import type { Capability, ToolName } from './model.ts'

// The codes a refusal carries. One id per code: `refuse.<code>`.
export type RefuseCode =
  | 'bad-input'
  | 'bad-origin' // a command that widens what a session may do, run by anything but his own typed turn
  | 'no-capability' // the caller is neither a lead nor the manager
  | 'not-a-parent' // the target is not a descendant of the caller now
  | 'not-lead'
  | 'not-conductor' // lane_create role lead by a lead that is not a conductor
  | 'folder-outside' // the folder is not inside the lead's allowlist
  | 'name-taken'
  | 'name-reserved'
  | 'name-bad'
  | 'cap' // MAX_LIVE_CHILDREN
  | 'no-such-lane'
  | 'has-live-session'
  | 'no-live-session'
  | 'ambiguous' // more than one session has that name
  | 'is-lead'
  | 'is-manager'
  | 'is-off'
  | 'unknown-liveness' // a doubtful read: try again
  | 'not-idle'
  | 'report-unsigned'
  | 'unattended' // a force stop or go_request while a window is on
  | 'no-such-ask'
  | 'not-eligible'
  | 'ask-closed'
  | 'no-guard' // an answer while the protected-paths guard is not in place
  | 'input-cut' // an allow of an ask whose input a reader has not seen whole
  | 'compact-rate'
  | 'compact-floor'
  | 'compact-busy'
  | 'go-bad-text'
  | 'dialog-open' // go_request or a force stop while a question for the person is open (target: go or stop, detail: when it closes): the person was not asked
  | 'go-ask-parent' // go_request from a session under a lead: it asks that lead
  | 'stop-declined' // a force stop the person did not confirm
  | 'signal-failed' // the signal to the session's process did not go
  | 'table-unwritten' // the lane table could not be written
  | 'not-saved' // a command or tool could not save what it changes; the detail says what
  | 'window-refused' // the window answered a spool request with a refusal code
  | 'cue-held'
  | 'cue-refused'

// The command forms. One help row each: `help.<name>`.
export type CommandName = 'status' | 'lanes' | 'help' | 'lead' | 'lead-off' | 'conductor' | 'off' | 'on' | 'go' | 'go-off' | 'unattended' | 'config' | 'rest' | 'handover' | 'archive' | 'remote'

// The lane list's columns and states (`/callboard lanes`, `lane_list`).
export type UiColumn = 'name' | 'role' | 'state' | 'folder' | 'context' | 'fiveHour' | 'sevenDay' | 'cost' | 'read'
export type UiState = 'live' | 'busy' | 'parked' | 'gone' | 'done' | 'off' | 'notOpened' | 'unknown'
// On a lane's create and start: whether a go covers it (for the work its text names only), and whom the caller asks for one: the person (no parent) or its parent by name.
export type GoHint = { covered: boolean; parent?: string }

// One row of /callboard status: what is shown and its value, as the person reads it (a name, `PERSON` or `unknown` for a parent; whole minutes left of a window, or null).
export type StatusRow =
  | { field: 'role'; value: 'manager' | 'lead' | 'conductor' | 'lane' | 'session' }
  | { field: 'parent' | 'manager'; value: string | null }
  | { field: 'off' | 'keepalive'; value: boolean }
  | { field: 'unattended'; value: number | null }
  | { field: 'goes'; value: number }
  // A lane's Remote Control wish that could not be applied: the wish, and the code the lane gave up on (core/remote.ts).
  | { field: 'remote'; value: { on: boolean; code: string } }
  | { field: 'taken'; value: string[] }

export type E = Record<never, never>
export type RefuseP = { tool: string; target?: string; detail?: string; op?: 'open' | 'reopen' }

// The families: a refusal per code, a tool description per tool, a help row per command, a column heading per column, a state label per state.
export type Params = Fixed &
  { [K in `refuse.${RefuseCode}`]: RefuseP } &
  { [K in `tool.${ToolName}`]: E } &
  { [K in `help.${CommandName}`]: E } &
  { [K in `ui.col.${UiColumn}`]: E } &
  { [K in `ui.role.${Capability | 'conductor'}`]: E } &
  { [K in `ui.state.${UiState}`]: E }

export type MsgId = keyof Params

// What a decision says: a message id and its parameters, as one value the compiler keeps in step.
export type Say<K extends MsgId = MsgId> = { [I in K]: { msg: I; p: Params[I] } }[K]
