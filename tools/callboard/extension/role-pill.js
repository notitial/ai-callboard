'use strict'
// The `callboard role pill` command: the host side of the role pill that the Claude patch (tools/callboard/patch-claude.py, the "role pill" piece) puts before the folder pill.
// The host sends the session id it holds for the panel; the answer is the session's role in capitals, an empty string when there is nothing to show (the field is off, or
// the session has no callboard role), or null when it is not known (no id yet, before the panel's session has started; a read in doubt; an error): the page then keeps
// what it shows and asks again. The role is the sidebar group's tier (groups.js), so the pill and the groups never disagree. The setting is the plugin's `rolepill`
// field in config.json, on unless the file holds exactly false. Nothing here writes anything.
const ROLE = Object.assign(Object.create(null), { Manager: 'MANAGER', Conductor: 'CONDUCTOR', Lead: 'LEAD', Lanes: 'LANE' })

// `tierOfSession`: groups.js's lookup. `readConfig`: the config file's text, throwing when it cannot be read.
function createRolePill({ tierOfSession, readConfig }) {
  const enabled = async () => {
    try {
      return JSON.parse(await readConfig())?.rolepill !== false
    } catch {
      return true
    }
  }
  return {
    async role(sid) {
      try {
        if (!(await enabled())) return ''
        if (typeof sid !== 'string') return null
        return ROLE[await tierOfSession(sid)] ?? ''
      } catch {
        return null
      }
    },
  }
}

module.exports = { createRolePill }
