// The hooks the plugin registers, in the order the engine sees them: the bodies are in engine/, one area to a file. This file only wires: it decides nothing and
// holds no state. It names every hook and tool the plugin has.
import type { Register } from 'claude-code'
import { CUE_VERBS, STOP_VERBS } from './core/model.ts'
import { sessionStart, sessionEnd, postToolHook } from './engine/tick.ts'
import { commandHeard, commandComplete, promptCompose } from './engine/commands.ts'
import { presetRun } from './engine/preset.ts'
import { toolCheck, permissionRequest, doneHook, proxyRun, proxyJudge } from './engine/ask-hook.ts'
import { requestCompactCall, requestHandoverCall, turnComplete, promptSubmit, turnStart, postCompact } from './engine/upkeep.ts'
import { cueVerbCall, stopVerbCall, laneCreateCall, laneOpenCall, laneUnparkCall, laneAdoptCall, laneListCall, laneRemoteCall } from './engine/tools-child.ts'
import { promptListCall, promptAnswerCall, goRequestCall, goStatusCall } from './engine/tools-ask.ts'
import { restCall } from './engine/tools-any.ts'
import { prWatchCall } from './engine/pr.ts'
import { usageMeasure } from './engine/usage.ts'
import { briefSubmit, guardStart, measureDrop } from './managed/engine.ts'


const argsOf = (e: { args?: unknown }): string => (typeof e.args === 'string' ? e.args : '')

export const register: Register = (on) => {
  // An event takes one hook of a plugin, so a managed-mode hook (managed/engine.ts) runs as the `next` of the general one. It passes on while `/callboard config managed` is off.
  on('session.start', ($, e, next) => sessionStart($, e, (x: unknown) => guardStart($, x, next))).catch(($, e, next) => next(e))
  on('session.end', sessionEnd).catch(($, e, next) => next(e))
  on('session.measure', ($, e, next) => usageMeasure($, e, (x: unknown) => measureDrop($, x, next))).catch(($, e, next) => next(e))

  on('command.run', { command: 'callboard' }, ($, e, next) => commandHeard($, e, next)).catch(() => ({ text: 'Callboard hit an error. Run /callboard status.' }))
  on('command.run', { command: 'rest' }, ($, e, next) => commandHeard($, e, next, 'rest')).catch(() => ({ text: 'Callboard hit an error. Run /callboard status.' }))
  on('command.run', { command: 'unattended' }, ($, e, next) => commandHeard($, e, next, `unattended ${argsOf(e)}`)).catch(() => ({ text: 'Callboard hit an error. Run /callboard status.' }))
  // `/lead` and `/conductor` are `/callboard lead` and `/callboard conductor`: the same run, so the same origin check.
  on('command.run', { command: 'lead' }, ($, e, next) => commandHeard($, e, next, `lead ${argsOf(e)}`)).catch(() => ({ text: 'Callboard hit an error. Run /callboard status.' }))
  on('command.run', { command: 'conductor' }, ($, e, next) => commandHeard($, e, next, `conductor ${argsOf(e)}`)).catch(() => ({ text: 'Callboard hit an error. Run /callboard status.' }))
  on('command.run', presetRun)
  on('prompt.autocomplete', commandComplete).catch(($, e, next) => next(e))
  on('prompt.compose', promptCompose).catch(($, e, next) => next(e))
  on('prompt.submit', ($, e, next) => promptSubmit($, e, (x: unknown) => briefSubmit($, x, next))).catch(($, e, next) => next(e))
  on('turn.start', turnStart).catch(($, e, next) => next(e))
  on('turn.complete', turnComplete).catch(($, e, next) => next(e))

  for (const verb of CUE_VERBS) on('tool.call', { tool: `mcp__callboard__lane_${verb}` }, ($, e, next) => cueVerbCall($, e, next, verb)).catch(() => ({ deny: `lane_${verb} failed closed.` }))
  for (const verb of STOP_VERBS) on('tool.call', { tool: `mcp__callboard__lane_${verb}` }, ($, e, next) => stopVerbCall($, e, next, verb)).catch(() => ({ deny: `lane_${verb} failed closed.` }))
  on('tool.call', { tool: 'mcp__callboard__lane_create' }, laneCreateCall).catch(() => ({ deny: 'lane_create failed closed.' }))
  on('tool.call', { tool: 'mcp__callboard__lane_open' }, laneOpenCall).catch(() => ({ deny: 'lane_open failed closed.' }))
  on('tool.call', { tool: 'mcp__callboard__lane_unpark' }, laneUnparkCall).catch(() => ({ deny: 'lane_unpark failed closed.' }))
  on('tool.call', { tool: 'mcp__callboard__lane_adopt' }, laneAdoptCall).catch(() => ({ deny: 'lane_adopt failed closed.' }))
  on('tool.call', { tool: 'mcp__callboard__lane_remote' }, laneRemoteCall).catch(() => ({ deny: 'lane_remote failed closed.' }))
  on('tool.call', { tool: 'mcp__callboard__lane_list' }, laneListCall).catch(() => ({ deny: 'lane_list failed closed.' }))
  on('tool.call', { tool: 'mcp__callboard__prompt_list' }, promptListCall).catch(() => ({ deny: 'prompt_list failed closed.' }))
  on('tool.call', { tool: 'mcp__callboard__prompt_answer' }, promptAnswerCall).catch(() => ({ deny: 'prompt_answer failed closed.' }))
  on('tool.call', { tool: 'mcp__callboard__go_request' }, goRequestCall).catch(() => ({ deny: 'go_request failed closed.' }))
  on('tool.call', { tool: 'mcp__callboard__go_status' }, goStatusCall).catch(() => ({ deny: 'go_status failed closed.' }))
  on('tool.call', { tool: 'mcp__callboard__pr_watch' }, prWatchCall).catch(() => ({ deny: 'pr_watch failed closed.' }))
  on('tool.call', { tool: 'mcp__callboard__request_compact' }, requestCompactCall).catch(() => ({ deny: 'request_compact failed closed.' }))
  on('tool.call', { tool: 'mcp__callboard__request_handover' }, requestHandoverCall).catch(() => ({ deny: 'request_handover failed closed.' }))
  on('tool.call', { tool: 'mcp__callboard__rest' }, restCall).catch(() => ({ deny: 'rest failed closed.' }))

  on('tool.check', toolCheck).catch(($, e, next) => next(e))
  on('tool.judge', { tool: 'Bash' }, proxyJudge).catch(($, e, next) => next(e))
  // Only the relay's own commands: a hook that may match a tool's run turns off its move to the background and its live output.
  on('tool.run', { tool: 'Bash', description: /^Relayed from / }, proxyRun).catch(() => ({ deny: 'The relay failed closed.' }))
  on('classic.PermissionRequest', permissionRequest).catch(($, e, next) => next(e))
  on('classic.PostToolUse', postToolHook).catch(($, e, next) => next(e))
  on('classic.PostToolUseFailure', postToolHook).catch(($, e, next) => next(e))
  on('classic.PermissionDenied', doneHook).catch(($, e, next) => next(e))
  on('classic.PostCompact', postCompact).catch(($, e, next) => next(e))
}
