import { test } from 'node:test'
import assert from 'node:assert/strict'
import { CUE_VERBS, STOP_VERBS, TOOLS } from './core/model.ts'
import { TOOL_SCHEMAS } from './tool-schemas.ts'

test('the tool list and the schemas name the same tools, and every lane verb is among them', () => {
  assert.deepEqual(Object.keys(TOOL_SCHEMAS).sort(), [...TOOLS].sort())
  for (const verb of [...CUE_VERBS, ...STOP_VERBS]) assert.ok((TOOLS as readonly string[]).includes(`lane_${verb}`), `lane_${verb} is not a tool`)
})
