"""Tests for patch-claude.py. Run: /usr/bin/python3 -I tools/callboard/test_patch_claude.py

Each case builds a small stand-in for the Claude Code extension's minified file in a temporary folder (one variant with the
names of 2.1.327, one with other minified names, as in 2.1.328) and runs the script on it, so nothing outside the
temporary folder is touched."""
import contextlib
import glob
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "patch-claude.py")
PY = "/usr/bin/python3"
# The installed extensions some cases copy from, found before a case gets a home folder of its own.
EXTENSIONS = os.path.expanduser("~/.vscode/extensions")

TEMPLATE = (
    'var q="é";function {nc}(e){{return e[0]}}class W{{async createPanel(e,t,n,r,o,s,i,a=!1){{if(e){{return 1}}let d=1,p=2,l=!1,u;'
    'if(n!==void 0)u=n;else{{let h=this.groups,_=h[0];if(!_){{_=await this.startClaudeGroup()}}u=_?.viewColumn??9,l=_?.startsClaudeGroup??!1}}'
    'if(this.setupPanel(d,e,t,p,s===!0,a),e)this.sessionPanels.set(e,d);return{{startedInNewColumn:l,column:u}}}}'
    'startClaudeGroup(){{this.splits++;return{{viewColumn:2,startsClaudeGroup:!0}}}}'
    'async spawnClaude(o,{f}){{let T=o||this.cwd,C=await this.others(T),F={{cwd:T,additionalDirectories:C,...{f}!==void 0&&{{cwd:{f},additionalDirectories:[]}},settings:1}};return F}}'
    'sdkOptions(E,y,O){{return{{abortController:E,additionalDirectories:y,cwd:O}}}}'
    'setupPanel(e,t,n,r,o,s=!1){{this.panelFullEditor.set(e,!!r);let i={vs}.workspace.workspaceFolders?.map((h)=>h.uri.fsPath)||[],'
    'a={nc}(i);return a}}'
    'sessionListOptions(){{return{{dir:this.cwd,includeWorktrees:!1}}}}async listSdkSessions(e=this.sessionListOptions()){{let t={gd}();return t===void 0?await {la}(e):await {lb}(e,void 0,t)}}}}'
    'function Act(c){{{vs}.window.registerWebviewPanelSerializer("claudeVSCodePanel",{{deserializeWebviewPanel:(w,T)=>nL(()=>{{c.notePanelRevived();'
    'let C=T,A=c.restoredTabSetup(C??{{}},w.title),k=A.fullEditor,x=sw(A.openSession)?A.openSession:void 0;c.setupPanel(w,x,void 0,k);'
    'let R=typeof C?.sessionID==="string"?C.sessionID:x;if(sw(R)&&ice(R,C?.sessionUpdatedAt))c.registerPanelSession(R,w)}})}})}}'
    'x.push(Wp("claude-vscode.editor.open",async({a},{b},{c},{d},{e},{f})=>{{let O=F({{programmatic:{f}?.programmatic}});'
    'if(O.target==="sidebar"){{let M=c.activateInSidebar({a},{b});try{{await rl("claude-vscode.sidebar.focus")}}catch(V){{throw c.clearPendingSidebarActivation(M),V}}return}}'
    'let{{startedInNewColumn:L,shownInSidebar:N}}=await c.createPanel({a},{b},{c},{d},{e},O.focusInput);if(L)await kS();'
    'if(O.updatePreferredLocationToPanel&&N!==!0)as(n.setPreferredLocation("panel"))}}));'
    'x.push(Wp("claude-vscode.editor.openLast",async()=>{{await rl("claude-vscode.editor.open")}}));'
    'class P{{async processRequest({rq},t){{switch({rq}.request.type){{case"get_asset_uris":return 1;case"open_url":return await this.openURL({rq}.request.url),{{type:"open_url_response"}};case"x":return 2}}}}}}'
    '{grp}'
    # The provider's members the commands at the groups anchor call, which the script checks are there.
    'class Pv{{m(){{this.settings.getSessionGroups();this.settings.getArchivedSessionIds();this.settings.archiveSessions();this.broadcastSessionArchiveChanged();'
    'this.persistGroupsFromHost();for(let c of this.allComms)c.channels;this.toggleRemoteControl();this.remoteControlState}}}}'
    '{html}'
)
# The registration of the stock add-to-group command, inside a push call of the activation, with the provider's name `pv`.
GROUP = (
    'x.push({vs}.commands.registerCommand("claude-vscode.addSessionTabToGroup",async()=>{{if(!await {pv}.addActiveSessionTabToGroup())'
    '{vs}.window.showInformationMessage("No active Claude Code session tab to add to a group.")}}),{vs}.commands.registerCommand("claude-vscode.toggleFocusView",()=>1));'
)
# The webview page builder, as the extension's host writes it: the stylesheet link, then the font configuration style tag, inside a template literal.
HTML = (
    'function Hp(u,S){{return`<!DOCTYPE html>\n      <head>\n        <link href="${{u}}" rel="stylesheet">\n        <style id="claude-font-configuration">\n'
    '          :root {{\n            --vscode-editor-font-family: ${{S}} !important;\n          }}\n        </style>\n      </head>`}}'
)
# Runs a patched stand-in under a fake vscode and prints what the folder rule and the open command did.
RUNNER = r"""
const vm = require('vm'), fs = require('fs')
const code = fs.readFileSync(process.argv[1], 'utf8')
function run(folders, pickResult, target = 'panel') {
  const calls = [], H = {}, picks = []
  const fake = { workspace: { workspaceFolders: folders.map((f) => ({ name: f.split('/').pop(), uri: { fsPath: f } })) },
    commands: { registerCommand: (id, fn) => { H[id] = fn; return {} } },
    window: { showQuickPick: async (items) => { picks.push(items.map((i) => i.fsPath)); return pickResult } } }
  const ctx = vm.createContext({ x: [], Wp: (id, fn) => { H[id] = fn }, F: () => ({ target, focusInput: 1 }),
    c: { createPanel: async (...a) => { calls.push(a); return { startedInNewColumn: false } }, activateInSidebar: () => 1, clearPendingSidebarActivation: () => {} }, kS: async () => {}, rl: async () => {},
    $e: fake, Pe: fake, require: (m) => { if (m !== 'vscode') throw new Error(m); return fake } })
  vm.runInContext(code + ';globalThis.W=W', ctx)
  return { H, calls, picks, ctx }
}
const open = async (folders, pickResult, target, ...args) => {
  const q = run(folders, pickResult, target)
  await q.H['claude-vscode.editor.open'](...args)
  return { last: q.calls.map((a) => a[a.length - 1] ?? null), n: q.calls.length, picks: q.picks.length }
}
;(async () => {
  const r = run(['/a', '/b'])
  const sp = (cwd) => r.ctx.W.prototype.setupPanel.call(Object.assign(Object.create(r.ctx.W.prototype), { panelFullEditor: new Map() }), 1, 2, 3, 4, 5, false, cwd)
  const out = { setup: [sp('/b'), sp('/x'), sp(undefined)] }
  out.cwdGiven = await open(['/a', '/b'], undefined, 'panel', undefined, undefined, undefined, undefined, true, { cwd: '/b' })
  out.picked = await open(['/a', '/b'], { fsPath: '/b' }, 'panel', undefined, undefined, undefined, undefined, true, {})
  out.cancel = await open(['/a', '/b'], undefined, 'panel', undefined, undefined, undefined, undefined, true, {})
  out.single = await open(['/a'], { fsPath: '/z' }, 'panel', undefined, undefined, undefined, undefined, true)
  out.resume = await open(['/a', '/b'], { fsPath: '/z' }, 'panel', 'sid', undefined, undefined, undefined, true)
  out.bare = await open(['/a', '/b'], { fsPath: '/z' }, 'panel')
  out.sidebar = await open(['/a', '/b'], { fsPath: '/z' }, 'sidebar', undefined, undefined, undefined, undefined, true, {})
  console.log(JSON.stringify(out))
})()
"""
V327 = dict(nc="nC", vs="$e", a="w", b="A", c="C", d="T", e="R", f="x", pv="G", rq="e", gd="gd", la="c$e", lb="RHe")
V328 = dict(nc="$v", vs="Pe", a="w", b="T", c="C", d="A", e="k", f="z", pv="Gq", rq="$n", gd="Gd", la="d$e", lb="RHf")
PKG = {"name": "claude-code", "publisher": "Anthropic", "version": "2.1.328"}


def build(variant, html=HTML, grp=GROUP):
    return TEMPLATE.format(html=html.format(), grp=grp.format(**variant), **variant).encode("utf-8")


def slurp(path):
    with open(path, "rb") as f:
        return f.read()


def snap(root):
    out = {}
    for d, dirs, files in os.walk(root):
        for n in dirs + files:
            p = os.path.join(d, n)
            out[p] = ("link", os.readlink(p)) if os.path.islink(p) else ("file", slurp(p)) if os.path.isfile(p) else ("dir",)
    return out


def mod_pill(js, run=False):
    """The stand-in webview script with only the pieces that need no page block put in (the pill and the auth banner, and the run button too, with run=True; no pie), as the script builds it."""
    mod = load_module()
    mod.PIECES = tuple(p for p in mod.PIECES if p[0] in ("pill", "authbanner", "run" if run else "pill"))
    return mod.patched(build(V327), (WEB["index.css"].encode(), js.encode()))[2]


def load_module():
    spec = importlib.util.spec_from_file_location("patch_claude", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# The pie's and the pill's code in the shipped webview script, in the shape of the stock composer footer (ring, pie component, the bar that passes the window, and the
# footer's model pill and list); the names are minified and differ by version (sv: the ring, pc: the pie component, tf: the threshold function, st: the fit stage,
# mp: the model pill).
PIE_JS = (
    'function {sv}({{percentage:e,className:t}}){{let n=PBn(e),i=e/100,[o,r]=e<50?[Gap(0,i),Gap(i+Gt,1-Gt)]:[Arc[n],Cap[n]];return k("svg",{{width:"20",height:"20",viewBox:"0 0 20 20",fill:"none",'
    'xmlns:"http://www.w3.org/2000/svg",className:t,style:{{display:"block"}},children:[r&&m("path",{{d:r,stroke:"currentColor",strokeOpacity:"0.15",strokeWidth:"1.5",'
    'strokeLinecap:"round"}}),m("path",{{d:o,stroke:"var(--app-claude-clay-button-orange)",strokeWidth:"1.5",strokeLinecap:"round"}})]}})}}'
    'function {pc}({{usedTokens:e,contextWindow:t,threshold:n,onCompact:i,buttonClassName:o}}){{let r=t>0?Math.min(e/t*100,100):0;if(t===0||r<=n)return null;'
    'return m({fb},{{percentageUsed:r,onCompact:i,buttonClassName:o}})}}'
    'function {fb}({{percentageUsed:e,onCompact:t,buttonClassName:n}}){{let[i,o]=B(!1),r=100-e;return k("div",{{className:lv.host,children:[m("button",{{type:"button",className:`${{TAe.usage}} ${{n??""}}`,"aria-label":`${{Math.round(e)}}% context used — click to compact`,'
    'onClick:t,onMouseEnter:()=>o(!0),onMouseLeave:()=>o(!1),children:m({sv},{{percentage:e,className:TAe.pie}})}}),i&&m(VA,{{text:`${{Math.round(r)}}% of context remaining until auto-compact.`,hint:"Click to compact now."}})]}})}}'
    'function Bar(e,t){{return k("div",{{children:[m("button",{{}}),m({pc},{{usedTokens:e.usageData.value.totalTokens,'
    'contextWindow:{tf}(e.usageData.value.contextWindow,e.usageData.value.maxOutputTokens),threshold:t,onCompact:a,buttonClassName:ia.usageButtonV2}}),m(BFt,{{session:e}})]}})}}'
    'function Foot(e){{let Ft={{}},p={{isOpen:!1,onClose:0}},f=e.cwd.value,{st}=e.stage;return k("div",{{children:[m(BFt,{{session:e}}),{st}!==2&&m({mp},{{...Ft}}),'
    'm($Ft,{{isOpen:p.isOpen,onClose:p.onClose,availableModels:e.drawnClaudeConfig.value?.models,anchor:f}})]}})}}'
    'class Conn{{sendRequest(e,t){{return 1}}}}function Ask(e){{return e.getConnection().then((c)=>c.sendRequest(1))}}'
    # The code block component (the wrapper with the copy button and the block's ref) and the app's wiring of the session manager `c`, for the run button
    # (cb: the component, ly: the class names object, rj: the element function).
    'function {cb}({{children:e}}){{let t=Ref(null);return k("div",{{className:{ly}.codeBlockWrapper,children:[{rj}(Q5,{{getText:()=>{{let n=t.current?.textContent??"";return n.trimEnd()}},className:{ly}.copyButton}}),'
    'm("pre",{{ref:t,children:e}})]}})}}'
    'function App(c,a){{return r.add(()=>{{x}}),a.activateSessionEvents.add(({{sessionId:D,initialPrompt:q}})=>{{fUn(c,D,q,x,y)}}),s.add(c.activeSession.value)}}'
    'class Sess{{async send(e,t,n,i,o){{return 1}}getConnection(){{return 1}}}}var claudeChannelId;'
    # The session's auth conflict state (X: the signal constructor, je: the computed): the dismissed key, the warning computed and the dismiss method.
    'class Auth{{dismissedAuthConflictKey=X(null);authConflictWarning=je(()=>{{let e=this.claudeConfig.value?.auth_conflict;'
    'if(e===void 0||JSON.stringify(e)===this.dismissedAuthConflictKey.value)return null;return"warning "+JSON.stringify(e)}});'
    'dismissAuthConflictWarning(){{let e=this.claudeConfig.value?.auth_conflict;if(e===void 0)return;this.dismissedAuthConflictKey.value=JSON.stringify(e)}}}}'
)
JS330 = dict(sv="$Bt", pc="jBt", tf="_Bt", fb="jzn", st="_", mp="fAe", cb="F8n", ly="Ly", rj="m")
JSB = dict(sv="SFt", pc="kFt", tf="tFt", fb="dBn", st="U$", mp="Rr", cb="Xk", ly="Zq", rj="mm")
# The class names the run button's style needs the shipped stylesheet to carry.
RUN_CSS_TOKENS = ".codeBlockWrapper_d4{position:relative}.copyButton_e5{opacity:0}"
# The attribute the shipped webview script puts on the title over what a plugin draws.
TITLE_TOKEN = 'var cbMark={"data-engine-mark":""};'
# A stand-in for the shipped webview, carrying the tokens the width piece checks and the pie's code, and what a stock extension folder then holds.
WEB = {"index.css": ".inputWrapper_a1,.permissionsContainer_b2,.inputContainer_c3{max-width:680px}" + RUN_CSS_TOKENS, "index.js": PIE_JS.format(**JS330) + TITLE_TOKEN}
STOCK = ["extension.js", "package.json", "webview"]


class Case(unittest.TestCase):
    def setUp(self):
        self.t = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.t, True)
        # The script reads callboard's settings from the home folder: every case has an empty one of its own, never the person's.
        env = mock.patch.dict(os.environ, {"HOME": os.path.join(self.t, "home")})
        env.start()
        self.addCleanup(env.stop)
        self.ext = self.make(V327)

    def make(self, variant, name="ext", raw=None, pkg=PKG, web=WEB):
        d = os.path.join(self.t, name)
        os.makedirs(os.path.join(d, "webview"))
        for n, text in web.items():
            with open(os.path.join(d, "webview", n), "w") as f:
                f.write(text)
        with open(os.path.join(d, "extension.js"), "wb") as f:
            f.write(raw if raw is not None else build(variant))
        with open(os.path.join(d, "package.json"), "w") as f:
            json.dump(pkg, f)
        return d

    def settings(self, text):
        """Writes callboard's settings file, as the plugin's `/callboard config` does; None removes it."""
        path = os.path.join(self.t, "home", ".claude", "callboard", "v2", "config.json")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if os.path.lexists(path):
            os.unlink(path)
        if text is not None:
            with open(path, "w") as f:
                f.write(text)
        return path

    def run_script(self, *args):
        p = subprocess.run([PY, "-I", SCRIPT, *args], capture_output=True, text=True)
        self.out, self.err, self.rc = p.stdout, p.stderr, p.returncode
        return p

    def js(self, ext=None):
        return slurp(os.path.join(ext or self.ext, "extension.js"))

    def older(self, ext, **attrs):
        """Patches ext in this process with a stand-in for an older script: the module's own apply, with some of its constants changed."""
        mod = load_module()
        for k, v in attrs.items():
            setattr(mod, k, v)
        with contextlib.redirect_stdout(io.StringIO()):
            mod.apply(ext)

    def marker(self, ext=None):
        return json.loads(slurp(os.path.join(ext or self.ext, "callboard-cwd-patch.json")))

    def applied(self, raw=None, variant=V327, name=None, web=WEB):
        """Patches a new stand-in with --apply; returns (its folder, its marker)."""
        ext = self.make(variant, name=name or "applied%d" % len(os.listdir(self.t)), raw=raw, web=web)
        self.run_script(ext, "--apply")
        return ext, self.marker(ext)

    def reads_patched(self, ext):
        self.run_script(ext)
        self.assertEqual((self.rc, self.out), (0, "patched 2.1.328\n"))

    def reads_outdated_then_updates(self, ext, why):
        """An install an older script built reads outdated (the first line is `outdated <version>: why`) and changes nothing; --update then rebuilds it."""
        self.assertUnchanged(ext)
        self.assertEqual((self.rc, self.out.splitlines()[0]), (1, "outdated 2.1.328: " + why))
        self.run_script(ext, "--update")
        self.assertEqual((self.rc, self.out.splitlines()[0]), (0, "updated 2.1.328"))

    def assertUnchanged(self, ext, *args):
        before = snap(ext)
        self.run_script(ext, *args)
        self.assertEqual(snap(ext), before)


class Check(Case):
    def test_patchable_with_both_naming_variants(self):
        for variant in (V327, V328):
            ext = self.make(variant, name="v%s" % variant["nc"].strip("$"))
            before = snap(ext)
            self.run_script(ext)
            self.assertEqual((self.rc, self.out), (0, "unpatched-patchable 2.1.328\n"))
            self.assertEqual(snap(ext), before)

    def test_the_shapes_of_2_1_331_are_patchable(self):
        """setupPanel takes its folders from a helper after another declaration, the open command passes a literal, the code block spreads a prop."""
        raw = build(V328).decode("utf-8")
        for old, new in (
            ("let i=Pe.workspace.workspaceFolders?.map((h)=>h.uri.fsPath)||[],", "let j=o&&Pe.env.remoteName===void 0?Date.now()+GQ:0,i=_r().map((h)=>h.uri.fsPath),"),
            ("O.focusInput)", "!0)"),
        ):
            self.assertEqual(raw.count(old), 1, old)
            raw = raw.replace(old, new)
        old = "codeBlockWrapper,children:["
        self.assertEqual(WEB["index.js"].count(old), 1)
        web = dict(WEB, **{"index.js": WEB["index.js"].replace(old, "codeBlockWrapper,...void 0,children:[")})
        ext = self.make(V328, name="v331", raw=raw.encode("utf-8"), pkg=dict(PKG, version="2.1.331"), web=web)
        self.run_script(ext)
        self.assertEqual((self.rc, self.out), (0, "unpatched-patchable 2.1.331\n"))
        self.run_script(ext, "--apply")
        self.assertEqual((self.rc, self.out.splitlines()[0]), (0, "patched 2.1.331"))
        self.assertNotIn("warning", self.out)
        new = slurp(os.path.join(ext, "extension.js"))
        for part in (b"a=$v(i.includes(cbCwd)?[cbCwd]:i)", b"createPanel(w,T,C,A,k,!0,void 0,!1,cbqC)"):
            self.assertIn(part, new)
        self.assertIn(b'title:"Run"', slurp(os.path.join(ext, "webview", "index.js")))

    def test_the_shapes_of_2_1_336_are_patchable(self):
        """createPanel and setupPanel each take one more trailing flag, setupPanel starts with one more statement, and the session options spread one more cwd
        before the untrusted branch: every call that passes the folder fills the new flag, so the folder still lands in cbCwd."""
        raw = build(V328).decode("utf-8")
        for old, new in (
            ("async createPanel(e,t,n,r,o,s,i,a=!1){", "async createPanel(e,t,n,r,o,s,i,a=!1,g=!1){"),
            ("this.setupPanel(d,e,t,p,s===!0,a)", "this.setupPanel(d,e,t,p,s===!0,a,g)"),
            ("setupPanel(e,t,n,r,o,s=!1){this.panelFullEditor.set(e,!!r);let i=",
             "setupPanel(e,t,n,r,o,s=!1,j=!1){this.panelFullEditor.set(e,!!r);let m=e.active?this.onAwaited:void 0;if(m)this.onAwaited=void 0,o=!0;let i="),
            ("additionalDirectories:C,...", "additionalDirectories:C,...se!==void 0&&{cwd:se},..."),
        ):
            self.assertEqual(raw.count(old), 1, old)
            raw = raw.replace(old, new)
        ext = self.make(V328, name="v336", raw=raw.encode("utf-8"), pkg=dict(PKG, version="2.1.336"))
        self.run_script(ext)
        self.assertEqual((self.rc, self.out), (0, "unpatched-patchable 2.1.336\n"))
        self.run_script(ext, "--apply")
        self.assertEqual((self.rc, self.out.splitlines()[0]), (0, "patched 2.1.336"))
        self.assertNotIn("warning", self.out)
        new = self.js(ext)
        for part in (b"async createPanel(e,t,n,r,o,s,i,a=!1,g=!1,cbCwd){", b"this.setupPanel(d,e,t,p,s===!0,a,g,cbCwd)",
                     b"}setupPanel(e,t,n,r,o,s=!1,j=!1,cbCwd){cbCwd??=this.cbFolderOf(t);",
                     b'c.setupPanel(w,x,void 0,k,void 0,!1,void 0,c.cbFolderOf(typeof C?.sessionID==="string"?C.sessionID:x));',
                     b".createPanel(w,T,C,A,k,O.focusInput,void 0,!1,void 0,cbqC)", b"additionalDirectories:[],...se!==void 0&&{cwd:se},"):
            self.assertIn(part, new)
        self.assertTrue(parses(new))

    def test_the_shapes_of_2_1_340_are_patchable(self):
        """The panel serializer's setupPanel call sits inside an if(...) that also focuses the restored panel, openURL takes a second argument object, the
        model list takes a fourth prop between onClose and availableModels, and the code block wrapper takes a plain (non-spread) prop before children."""
        raw = build(V327)
        for old, new in (
            (b"c.setupPanel(w,x,void 0,k);", b"if(c.setupPanel(w,x,void 0,k),c.isInFront())c.focusLoadingPanel(w);"),
            (b'case"open_url":return await this.openURL(e.request.url),',
             b'case"open_url":return await this.openURL(e.request.url,{signIn:e.request.signIn,plainLink:e.request.plainLink}),'),
        ):
            self.assertEqual(raw.count(old), 1, old)
            raw = raw.replace(old, new)
        js = WEB["index.js"]
        for old, new in (
            ("onClose:p.onClose,availableModels:", "onClose:p.onClose,busy:1,holdsCards:2,onClosedWhileBusy:3,onTypedNameUsed:4,availableModels:"),
            ('className:Ly.codeBlockWrapper,children:[', 'className:Ly.codeBlockWrapper,"data-drawing":1,children:['),
        ):
            self.assertEqual(js.count(old), 1, old)
            js = js.replace(old, new)
        ext = self.make(V327, name="v340", raw=raw, web=dict(WEB, **{"index.js": js}), pkg=dict(PKG, version="2.1.340"))
        self.run_script(ext)
        self.assertEqual((self.rc, self.out), (0, "unpatched-patchable 2.1.340\n"))
        self.run_script(ext, "--apply")
        self.assertEqual((self.rc, self.out.splitlines()[0]), (0, "patched 2.1.340"))
        self.assertNotIn("warning", self.out)
        new_ext, new_web = self.js(ext), slurp(os.path.join(ext, "webview", "index.js"))
        self.assertIn(b'c.setupPanel(w,x,void 0,k,void 0,!1,c.cbFolderOf(typeof C?.sessionID==="string"?C.sessionID:x)),c.isInFront())c.focusLoadingPanel(w);', new_ext)
        self.assertIn(b'case"open_url":return await this.openURL(e.request.url,{signIn:e.request.signIn,plainLink:e.request.plainLink}),', new_ext)
        self.assertEqual(new_web.count(b'"span"'), 2, "the pills still go in with the fourth prop present")
        self.assertEqual(new_web.count(b'className:"cbRun "'), 1, "the run button still goes in with the plain prop present")
        self.assertTrue(parses(new_ext) and parses(new_web))

    def folder_patch_left_out(self, ext, why, raw):
        """The check warns that the folder patch and the restore fix (which needs it) would be left out; --apply puts every other piece in and the
        marker's cwd says false; --undo puts the file back."""
        self.run_script(ext)
        self.assertEqual((self.rc, self.out.splitlines()[0]), (0, "unpatched-patchable 2.1.328"))
        self.assertIn("warning: the folder patch would be left out (%s" % why, self.out)
        self.assertIn("warning: the restore fix would be left out (it needs the folder patch)", self.out)
        self.run_script(ext, "--apply")
        self.assertEqual((self.rc, self.out.splitlines()[0]), (0, "patched 2.1.328"))
        self.assertEqual(self.out.count("warning"), 2, self.out)
        marker = self.marker(ext)
        self.assertEqual((marker["cwd"], marker["restore"]), (False, False))
        self.assertEqual([f for f, v in marker.items() if v is False], ["cwd", "restore"])
        new = self.js(ext)
        self.assertNotIn(b"cbqC===null", new)
        self.assertEqual((new.count(b"callboard file session"), new.count(b"additionalDirectories:[],..."), new.count(b'case"callboard_run":')), (1, 1, 1), "the other pieces went in")
        self.run_script(ext, "--undo")
        self.assertEqual((self.rc, self.js(ext)), (0, raw))

    def test_a_missing_folder_patch_anchor_leaves_out_only_the_folder_patch_and_the_restore_fix(self):
        breaks = {
            "createPanel signature": ("a=!1){if(e)", "a=!1,u=2){if(e)"),
            "createPanel's setupPanel call": ("s===!0,a)", "s===!0,a,0)"),
            "setupPanel start": ("workspaceFolders?.map", "workspaceFolders.map"),
            "editor.open command": ("O.focusInput", "O.focusInputs"),
        }
        for label, (old, new) in breaks.items():
            raw = build(V328).decode("utf-8")
            self.assertEqual(raw.count(old), 1, label)
            raw = raw.replace(old, new).encode("utf-8")
            ext = self.make(V328, name="m%d" % len(os.listdir(self.t)), raw=raw)
            self.folder_patch_left_out(ext, label + " (no match)", raw)

    def test_a_doubled_anchor_leaves_the_folder_patch_out(self):
        raw = build(V327)
        raw += raw[raw.index(b"x.push(Wp("):raw.index(b"x.push(Wp(\"claude-vscode.editor.openLast")]
        self.folder_patch_left_out(self.make(V327, name="dup", raw=raw), "editor.open command (2 matches)", raw)

    def test_a_file_that_already_names_the_patch_leaves_the_folder_patch_out(self):
        for name in (b"cbCwd", b"cbqC"):
            raw = build(V327) + b"var " + name + b"=1;"
            self.folder_patch_left_out(self.make(V327, name="own" + name.decode(), raw=raw), "the file already contains " + name.decode(), raw)

    def test_another_name_with_the_patch_prefix_cbq_is_no_clash(self):
        ext = self.make(V327, name="prefix", raw=build(V327) + b"var cbqX=1;")
        self.run_script(ext)
        self.assertEqual((self.rc, self.out), (0, "unpatched-patchable 2.1.328\n"))
        self.run_script(ext, "--apply")
        self.assertEqual((self.rc, self.marker(ext)["cwd"]), (0, True))

    def test_a_file_no_piece_fits_is_refused_and_nothing_changes(self):
        ext = self.make(V327, name="none", raw=b"var nothing=1;", web={})
        self.run_script(ext)
        self.assertEqual((self.rc, self.out.split(": ")[0]), (1, "anchors-missing 2.1.328"))
        for part in ("the folder patch: createPanel signature (no match)", "the restore fix: it needs the folder patch", "the run button: run code block anchor (no match)"):
            self.assertIn(part, self.out)
        self.assertUnchanged(ext, "--apply")
        self.assertEqual(self.rc, 1)


class Apply(Case):
    def test_apply_backup_marker_idempotence_and_undo(self):
        orig = self.js()
        self.run_script(self.ext, "--apply")
        self.assertEqual((self.rc, self.out.splitlines()[0]), (0, "patched 2.1.328"))
        new = self.js()
        self.assertEqual(new.count(b"cbCwd"), 6)
        for part in (b"a=!1,cbCwd){", b"s===!0,a,cbCwd)", b"s=!1,cbCwd){", b"nC(i.includes(cbCwd)?[cbCwd]:i)", b"if(cbqC===null)return;let{startedInNewColumn:L,shownInSidebar:N}=await c.createPanel(w,A,C,T,R,O.focusInput,void 0,!1,cbqC)"):
            self.assertIn(part, new)
        self.assertIn("é".encode("utf-8"), new)
        self.assertEqual(slurp(os.path.join(self.ext, "extension.js.callboard-orig")), orig)
        marker = self.marker(self.ext)
        self.assertEqual((marker["patch"], marker["original_sha256"], marker["patched_sha256"]),
                         (1, hashlib.sha256(orig).hexdigest(), hashlib.sha256(new).hexdigest()))
        self.assertEqual(os.stat(os.path.join(self.ext, "extension.js")).st_mode & 0o777, os.stat(os.path.join(self.ext, "extension.js.callboard-orig")).st_mode & 0o777)

        self.assertUnchanged(self.ext)
        self.assertEqual((self.rc, self.out), (0, "patched 2.1.328\n"))
        self.assertUnchanged(self.ext, "--apply")
        self.assertEqual((self.rc, self.out), (0, "already patched 2.1.328\n"))

        self.run_script(self.ext, "--undo")
        self.assertEqual(self.rc, 0)
        self.assertEqual(self.js(), orig)
        self.assertEqual(sorted(os.listdir(self.ext)), STOCK)
        self.assertUnchanged(self.ext, "--undo")
        self.assertEqual((self.rc, self.out), (0, "nothing to undo\n"))

    def test_undo_takes_every_piece_out_with_the_rest(self):
        for variant in (V327, V328):
            raw = build(variant)
            ext, _ = self.applied(raw, variant)
            for piece in (b"callboard-pie", b"callboard file session", b"cbFolderOf"):
                self.assertIn(piece, self.js(ext))
            self.run_script(ext, "--undo")
            self.assertEqual((self.rc, self.js(ext)), (0, raw))
            self.assertEqual(slurp(os.path.join(ext, "webview", "index.js")), WEB["index.js"].encode())
            self.assertEqual(sorted(os.listdir(ext)), STOCK)
            self.assertEqual(sorted(os.listdir(os.path.join(ext, "webview"))), ["index.css", "index.js"])

    def test_the_renamed_variant_patches_too(self):
        ext = self.make(V328, name="r")
        self.run_script(ext, "--apply")
        self.assertEqual(self.rc, 0)
        self.assertIn(b"$v(i.includes(cbCwd)?[cbCwd]:i)", self.js(ext))
        self.assertIn(b'typeof z?.cwd=="string")return z.cwd;if(w!==void 0||!z||cbqF.length<2)return;', self.js(ext))

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_patched_code_runs_the_picker_and_the_folder_rule(self):
        """Runs the patched stand-in in node with a fake vscode: the folder rule in setupPanel and every way the open command can start."""
        for variant in (V327, V328):
            ext = self.make(variant, name="run-" + variant["nc"].strip("$"))
            self.run_script(ext, "--apply")
            p = subprocess.run(["node", "-e", RUNNER, os.path.join(ext, "extension.js")], capture_output=True, text=True, timeout=60)
            self.assertEqual(p.returncode, 0, p.stderr)
            got = json.loads(p.stdout)
            self.assertEqual(got["setup"], ["/b", "/a", "/a"], "a cwd of the window is taken; another one, or none, is the first folder")
            self.assertEqual(got["cwdGiven"], {"last": ["/b"], "n": 1, "picks": 0}, "callboard's {cwd} is passed and never prompts")
            self.assertEqual(got["picked"], {"last": ["/b"], "n": 1, "picks": 1}, "a fresh open in a two-folder window asks, and uses the answer")
            self.assertEqual(got["cancel"], {"last": [], "n": 0, "picks": 1}, "cancelling the list opens nothing")
            self.assertEqual(got["single"], {"last": [None], "n": 1, "picks": 0}, "one folder: no prompt, as before")
            self.assertEqual(got["resume"], {"last": [None], "n": 1, "picks": 0}, "resuming a session: no prompt")
            self.assertEqual(got["bare"], {"last": [None], "n": 1, "picks": 0}, "a bare call (the palette, Open, an @-mention) never asks")
            self.assertEqual(got["sidebar"], {"last": [], "n": 0, "picks": 0}, "the sidebar target never asks and opens no panel")

    def test_a_failed_write_puts_the_original_back_and_leaves_nothing(self):
        for failing in ("index.js", "extension.js", "callboard-cwd-patch.json"):
            ext = self.make(V327, name="f-" + failing)
            mod = load_module()
            orig = self.js(ext)
            real = mod.put

            def put(path, content, mode, failing=failing, real=real):
                if os.path.basename(path) == failing:
                    raise OSError(28, "No space left on device")
                real(path, content, mode)

            mod.put = put
            with self.assertRaises(SystemExit) as cm:
                mod.apply(ext)
            self.assertEqual(cm.exception.code, 1, failing)
            self.assertEqual(self.js(ext), orig, failing)
            self.assertEqual(sorted(os.listdir(ext)), STOCK, failing)

    def test_every_anchor_must_match_once_on_the_bytes_that_are_written(self):
        mod = load_module()
        raw = build(V327)
        self.assertEqual(mod.patched(raw, (b"", b""))[0].count(b"cbCwd"), 6)
        doubled = raw + raw[raw.index(b"x.push(Wp("):raw.index(b'x.push(Wp("claude-vscode.editor.openLast')]
        new, left, _ = mod.patched(doubled, (b"", b""))
        self.assertEqual((left["cwd"], new.count(b"cbCwd"), new.count(b"cbqC===null")), ("editor.open command (2 matches)", 0, 0), "no edit of a piece left out is written")

    def test_a_corrupt_marker_reads_as_leftovers_and_undo_recovers_from_the_backup(self):
        orig = self.js()
        self.run_script(self.ext, "--apply")
        with open(os.path.join(self.ext, "callboard-cwd-patch.json"), "w") as f:
            f.write("{")
        self.run_script(self.ext)
        self.assertEqual((self.rc, self.out.split(":")[0]), (1, "leftovers 2.1.328"))
        self.run_script(self.ext, "--undo")
        self.assertEqual((self.rc, self.js()), (0, orig))
        self.assertEqual(sorted(os.listdir(self.ext)), STOCK)

    def test_leftovers_block_apply_and_undo_clears_them(self):
        orig = self.js()
        self.run_script(self.ext, "--apply")
        os.unlink(os.path.join(self.ext, "callboard-cwd-patch.json"))
        self.run_script(self.ext)
        self.assertEqual((self.rc, self.out.split(":")[0]), (1, "leftovers 2.1.328"))
        self.assertUnchanged(self.ext, "--apply")
        self.assertEqual(self.rc, 1)
        self.run_script(self.ext, "--undo")
        self.assertEqual((self.rc, self.js()), (0, orig))
        self.assertEqual(sorted(os.listdir(self.ext)), STOCK)

    def test_undo_refuses_a_backup_that_is_not_the_recorded_original(self):
        self.run_script(self.ext, "--apply")
        with open(os.path.join(self.ext, "extension.js.callboard-orig"), "ab") as f:
            f.write(b"x")
        self.assertUnchanged(self.ext, "--undo")
        self.assertEqual(self.rc, 1)

    def test_undo_without_a_backup_restores_nothing_unless_the_file_is_the_original(self):
        self.run_script(self.ext, "--apply")
        os.unlink(os.path.join(self.ext, "extension.js.callboard-orig"))
        self.assertUnchanged(self.ext, "--undo")
        self.assertEqual(self.rc, 1)


# Runs the page builder of a patched stand-in and prints the page it returns.
PAGE = r"""
const vm = require('vm'), fs = require('fs')
const vs = { commands: { registerCommand: () => ({}) }, window: {} }
const ctx = vm.createContext({ require: () => ({}), x: [], Wp: () => {}, F: () => ({}), $e: vs, Pe: vs })
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8') + ';globalThis.Hp=Hp', ctx)
console.log(JSON.stringify(ctx.Hp('/a.css', 'mono')))
"""


class Css(Case):
    """The CSS pieces are optional style blocks of their own in the webview page, each checked against the shipped webview; the folder patch never depends on them."""

    def test_each_block_goes_in_front_of_the_font_tag_once(self):
        mod = load_module()
        ext, marker = self.applied(build(V327))
        self.assertEqual((self.rc, marker["width"], marker["pie"]), (0, True, True))
        self.assertEqual(self.out.count("warning"), 0)
        new = self.js(ext).decode("utf-8")
        self.assertEqual((new.count('<style id="callboard-width">'), new.count('<style id="callboard-pie">')), (1, 1))
        self.assertIn('rel="stylesheet">\n        <style id="callboard-width">' + mod.WIDTH_CSS + '</style><style id="callboard-pie">' + mod.PIE_CSS
                      + '</style><style id="callboard-rolecolour">' + mod.ROLE_CSS + '</style><style id="callboard-run">' + mod.RUN_CSS + '</style><style id="claude-font-configuration">', new)

    def test_the_css_is_safe_inside_a_template_literal(self):
        mod = load_module()
        for bad in ("`", "\\", "${"):
            self.assertNotIn(bad, mod.WIDTH_CSS)
            self.assertNotIn(bad, mod.PIE_CSS)
            self.assertNotIn(bad, mod.ROLE_CSS)
            self.assertNotIn(bad, mod.TITLE_CSS)
        for part in ("inputWrapper_", "permissionsContainer_", "inputContainer_"):
            self.assertIn(part, mod.WIDTH_CSS)

    def test_the_width_block_caps_at_the_message_column_and_leaves_the_margins(self):
        mod = load_module()
        self.assertEqual(re.findall(r"\{([^}]*)\}", mod.WIDTH_CSS), ["max-width:var(--app-column,none)!important"])

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_patched_page_builder_still_runs_and_carries_the_blocks(self):
        mod = load_module()
        ext, _ = self.applied(build(V327), name="page")
        p = subprocess.run(["node", "-e", PAGE, os.path.join(ext, "extension.js")], capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        page = json.loads(p.stdout)
        self.assertIn('<link href="/a.css" rel="stylesheet">', page)
        self.assertIn(mod.WIDTH_CSS, page)
        self.assertIn(mod.PIE_CSS, page)
        self.assertIn("--vscode-editor-font-family: mono", page)

    def test_a_class_name_one_stylesheet_lacks_leaves_out_only_the_pieces_that_style_it(self):
        css = WEB["index.css"]
        lacking = css.replace("inputContainer_", "composer_")
        js = WEB["index.js"] + 'var cbCls="inputContainer_c3";'  # the script names the class too
        for name, sheets in (("newlook", {"newLook.css": lacking}), ("oldlook", {"newLook.css": css, "index.css": lacking})):
            web = dict(WEB, **{"index.js": js}, **sheets)
            ext, marker = self.applied(name=name, web=web)
            self.assertEqual({f for f, v in marker.items() if v is False}, {"width"}, name)
            self.assertIn("warning: the panel width is not in (the webview lacks inputContainer_)", self.out, name)
            self.run_script(ext)
            self.assertEqual((self.rc, self.out), (0, "patched 2.1.328\nwarning: the panel width is not in this patch.\n"), name)
            self.run_script(ext, "--undo")
            self.assertEqual((self.rc, slurp(os.path.join(ext, "webview", "index.js"))), (0, js.encode()), name)
        _, marker = self.applied(name="both", web=dict(WEB, **{"newLook.css": css}))
        self.assertEqual({f for f, v in marker.items() if v is False}, set())

    def test_a_missing_or_linked_webview_leaves_out_the_pieces_that_need_it(self):
        ext = self.make(V327, name="noweb", web={})
        os.symlink(os.path.join(self.t, "elsewhere.js"), os.path.join(ext, "webview", "index.js"))
        self.run_script(ext, "--apply")
        marker = self.marker(ext)
        self.assertEqual((self.rc, marker["width"], marker["pie"], marker["restore"]), (0, False, False, True))
        self.assertIn("the panel width is not in (the webview lacks", self.out)
        self.assertIn("the context pie is not in (pie anchor pie component (no match))", self.out)

    def test_a_webview_that_lacks_a_token_costs_only_the_width(self):
        ext, marker = self.applied(build(V327), name="tok", web={"index.js": WEB["index.js"]})
        self.assertEqual((self.rc, marker["width"], marker["pie"]), (0, False, True))
        self.assertIn("is not in (the webview lacks", self.out)
        self.assertNotIn(b"callboard-width", self.js(ext))
        self.assertIn(b"callboard-pie", self.js(ext))

    def test_a_missing_font_tag_costs_only_the_css_pieces(self):
        misses = {
            "no builder": "",
            "no font tag": HTML.replace("claude-font-configuration", "font-config"),
            "two builders": HTML + HTML.replace("Hp", "Hq"),
        }
        for label, html in misses.items():
            raw = build(V327, html)
            ext = self.make(V327, name="miss%d" % len(os.listdir(self.t)), raw=raw)
            before = snap(ext)
            self.run_script(ext)
            self.assertEqual((self.rc, self.out.splitlines()[0]), (0, "unpatched-patchable 2.1.328"), label)
            self.assertIn("warning: the panel width would be left out (font tag anchor (", self.out, label)
            self.assertIn("warning: the context pie would be left out (font tag anchor (", self.out, label)
            self.assertEqual(snap(ext), before, label)
            self.run_script(ext, "--apply")
            self.assertEqual((self.rc, self.out.splitlines()[0]), (0, "patched 2.1.328"), label)
            self.assertIn("warning: the panel width is not in (font tag anchor (", self.out, label)
            new = self.js(ext)
            self.assertEqual(new.count(b"cbCwd"), 6, label)
            self.assertNotIn(b"callboard-width", new, label)
            marker = self.marker(ext)
            self.assertEqual((marker["width"], marker["pie"]), (False, False), label)
            self.assertEqual(slurp(os.path.join(ext, "webview", "index.js")), mod_pill(WEB["index.js"]), "only the pill, which needs no page block: " + label)
            self.assertEqual(slurp(os.path.join(ext, "webview", "index.js.callboard-orig")), WEB["index.js"].encode(), label)
            self.run_script(ext)
            self.assertEqual((self.rc, self.out.splitlines()[0]), (0, "patched 2.1.328"), label)
            self.assertIn("warning: the panel width is not in this patch.", self.out, label)
            self.run_script(ext, "--undo")
            self.assertEqual((self.rc, self.js(ext)), (0, raw), label)
            self.assertEqual(sorted(os.listdir(ext)), STOCK, label)

    def test_a_page_that_already_has_a_block_keeps_it_and_takes_the_other(self):
        raw = build(V327, HTML.replace("<head>", '<head><style id="callboard-width"></style>'))
        ext, marker = self.applied(raw, name="have")
        self.assertEqual((self.rc, marker["width"], marker["pie"]), (0, False, True))
        self.assertEqual(self.js(ext).count(b"callboard-width"), 1)
        self.assertIn("the file already contains callboard-width", self.out)

class Title(Case):
    """The plugin title piece is the person's choice (`/callboard config plugintitle hide`, kept in callboard's settings file): off without it."""

    BLOCK = b'<style id="callboard-plugintitle">'

    def check(self, ext):
        self.run_script(ext)
        return self.rc, self.out.strip()

    def test_it_is_off_by_default_with_no_warning_and_nothing_to_update(self):
        ext, marker = self.applied(build(V327))
        self.assertEqual((self.rc, self.out.count("warning")), (0, 0), self.out)
        self.assertNotIn("plugintitle", marker)
        self.assertNotIn(self.BLOCK, self.js(ext))
        self.assertEqual(self.check(ext), (0, "patched 2.1.328"))

    def test_hide_puts_the_style_block_in_and_show_takes_it_out_again(self):
        ext, _ = self.applied(build(V327))
        shown = self.js(ext)
        self.settings('{"keepalive":true,"plugintitle":"hide"}')
        rc, out = self.check(ext)
        self.assertEqual((rc, out.splitlines()[0]), (1, "outdated 2.1.328: the plugin title is not in"))
        self.run_script(ext, "--update")
        self.assertEqual((self.rc, self.marker(ext)["plugintitle"]), (0, True), self.out + self.err)
        self.assertEqual(self.js(ext).count(self.BLOCK + load_module().TITLE_CSS.encode() + b"</style>"), 1)
        self.assertEqual(self.check(ext), (0, "patched 2.1.328"))
        self.settings('{"keepalive":true,"plugintitle":"show"}')
        rc, out = self.check(ext)
        self.assertEqual((rc, out.splitlines()[0]), (1, "outdated 2.1.328: the plugin title is hidden and /callboard config says to show it"))
        self.run_script(ext, "--update")
        self.assertEqual((self.rc, self.js(ext), "plugintitle" in self.marker(ext)), (0, shown, False), self.out + self.err)
        self.assertEqual(self.check(ext), (0, "patched 2.1.328"))

    def test_apply_takes_the_choice_and_undo_takes_it_out(self):
        self.settings('{"plugintitle":"hide"}')
        ext, marker = self.applied(build(V327))
        self.assertEqual((self.rc, marker["plugintitle"], self.out.count("warning")), (0, True, 0), self.out)
        self.assertIn(self.BLOCK, self.js(ext))
        self.run_script(ext, "--undo")
        self.assertEqual((self.rc, self.js(ext)), (0, build(V327)))

    def test_a_missing_broken_or_odd_settings_file_means_show_and_the_other_pieces_go_in(self):
        cases = {"empty": "", "broken": '{"plugintitle":', "a list": '["hide"]', "a string": '"hide"', "not the word": '{"plugintitle":true}',
                 "show": '{"plugintitle":"show"}', "deep": "[" * 1024}
        for label, text in {**cases, "missing": None, "a folder": None, "a fifo": None, "unreadable": '{"plugintitle":"hide"}'}.items():
            path = self.settings(text)
            if label == "a folder":
                os.mkdir(path)
            if label == "a fifo":
                os.mkfifo(path)
            if label == "unreadable":
                os.chmod(path, 0)
            ext, marker = self.applied(build(V327), name="cfg%d" % len(os.listdir(self.t)))
            self.assertEqual((self.rc, self.out.count("warning"), "plugintitle" in marker, marker["width"], marker["cwd"]), (0, 0, False, True, True), label + ": " + self.out + self.err)
            if os.path.isdir(path):
                os.rmdir(path)

    def test_a_webview_without_the_attribute_leaves_it_out_with_a_warning_only_when_chosen(self):
        # The page's other attribute, which starts the same, is not the title's.
        web = dict(WEB, **{"index.js": WEB["index.js"].replace(TITLE_TOKEN, 'var cbMark={"data-engine-mark-top":""};')})
        self.settings('{"plugintitle":"hide"}')
        ext, marker = self.applied(build(V327), name="notoken", web=web)
        self.assertEqual((self.rc, marker["plugintitle"], marker["width"]), (0, False, True))
        self.assertIn('warning: the plugin title is not in (the webview lacks "data-engine-mark":)', self.out)
        self.assertNotIn(self.BLOCK, self.js(ext))
        self.assertEqual(self.check(ext), (0, "patched 2.1.328\nwarning: the plugin title is not in this patch."))
        self.settings('{"plugintitle":"show"}')
        self.assertEqual(self.check(ext), (0, "patched 2.1.328"))


# Runs the patched stand-in's group command against a fake provider that keeps the group list the way Claude's settings do, and prints what it did.
GROUPS_RUNNER = r"""
const vm = require('vm'), fs = require('fs')
const code = fs.readFileSync(process.argv[1], 'utf8')
const start = JSON.parse(process.argv[2])
async function run(groups, sid, name, order) {
  const H = {}, saved = []
  const provider = { settings: { getSessionGroups: () => groups, getArchivedSessionIds: () => start.archived || [] }, persistGroupsFromHost: (g) => saved.push(g), addActiveSessionTabToGroup: async () => true }
  const fake = { workspace: {}, window: {}, commands: { registerCommand: (id, fn) => { H[id] = fn; return {} } } }
  const ctx = vm.createContext({ x: [], Wp: () => {}, F: () => ({}), G: provider, Gq: provider, $e: fake, Pe: fake, require: (m) => (m === 'crypto' ? { randomUUID: () => 'new-id' } : fake) })
  vm.runInContext(code, ctx)
  const result = await H[start.command || 'callboard file session'](sid, name, order)
  return { result, saved, stock: typeof H['claude-vscode.addSessionTabToGroup'], other: typeof H['claude-vscode.toggleFocusView'] }
}
;(async () => {
  const out = []
  for (const [sid, name, order] of start.calls) out.push(await run(JSON.parse(JSON.stringify(start.groups)), sid, name, order))
  console.log(JSON.stringify(out))
})()
"""
G1 = {"id": "g1", "name": "LANES", "collapsed": True, "sessionIds": ["s0"]}
G2 = {"id": "g2", "name": "LEAD", "collapsed": False, "sessionIds": ["s9"]}


class Groups(Case):
    """The group command is one optional registration next to the stock add-to-group command; the folder patch never depends on it."""

    def drive(self, ext, groups, *calls, archived=(), command="callboard file session"):
        p = subprocess.run(["node", "-e", GROUPS_RUNNER, os.path.join(ext, "extension.js"), json.dumps({"groups": groups, "calls": calls, "archived": archived, "command": command})], capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)

    def test_both_variants_patch_with_the_marker_still_at_one(self):
        for variant in (V327, V328):
            ext = self.make(variant, name="v%s" % variant["pv"])
            self.run_script(ext)
            self.assertEqual((self.rc, self.out.splitlines()), (0, ["unpatched-patchable 2.1.328"]))
            self.run_script(ext, "--apply")
            self.assertEqual((self.rc, self.out.splitlines()[0]), (0, "patched 2.1.328"))
            self.assertEqual(self.out.count("warning"), 0)
            marker = self.marker(ext)
            self.assertEqual((marker["patch"], marker["width"], marker["pie"], marker["groups"], marker["archive"], marker["unfile"], marker["remote"], marker["list"]), (1, True, True, True, True, True, True, True))
            new = self.js(ext)
            self.assertEqual((new.count(b"callboard file session"), new.count(b"callboard archive sessions"), new.count(b"callboard unfile session"), new.count(b"callboard remote session"), new.count(b"cbListOne(e){")), (1, 1, 1, 1, 1))
            self.assertEqual(new.count(b"cbCwd"), 6)

    def test_the_command_goes_in_front_of_the_stock_one_inside_its_push_call(self):
        ext, _ = self.applied(build(V328), name="front")
        new = self.js(ext).decode("utf-8")
        i, j = new.index("Pe.commands.registerCommand(\"callboard file session\""), new.index("Pe.commands.registerCommand(\"claude-vscode.addSessionTabToGroup\"")
        self.assertLess(i, j)
        self.assertEqual(new[i:j].count("registerCommand"), 4, "the group command, then the archive, the unfile and the remote command")
        self.assertTrue(new[:i].endswith("x.push("))
        self.assertIn('Pe.commands.registerCommand("callboard archive sessions",async(', new[i:j])
        self.assertIn('Pe.commands.registerCommand("callboard unfile session",async(', new[i:j])
        self.assertIn('Pe.commands.registerCommand("callboard remote session",async(', new[i:j])
        self.assertTrue(new[i:j].endswith('"ok":"failed"}),'))

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_command_files_a_session_by_name_creates_a_missing_group_and_moves_a_grouped_session(self):
        for variant in (V327, V328):
            ext = self.make(variant, name="run%s" % variant["pv"])
            self.run_script(ext, "--apply")
            r = self.drive(ext, [G1, G2], ["s1", "Lanes"], ["s2", "Conductor"], ["s0", "Lead"], ["s9", "lead"], [5, "Lead"], ["s3", ""], ["s1", "lead"])
            joined = lambda g, sid: {**g, "sessionIds": g["sessionIds"] + [sid]}
            self.assertEqual(r[0]["saved"], [[joined(G1, "s1"), G2]], "a name in another letter case finds the group")
            self.assertEqual(r[1]["saved"], [[G1, G2, {"id": "new-id", "name": "Conductor", "collapsed": False, "sessionIds": ["s2"]}]], "a missing group is created")
            self.assertEqual(r[2]["saved"], [[{**G1, "sessionIds": []}, joined(G2, "s0")]], "a session in another group moves, and the emptied group stays")
            self.assertEqual((r[3]["result"], r[3]["saved"]), (True, []), "a session already in the group changes nothing")
            self.assertEqual([(x["result"], x["saved"]) for x in r[4:6]], [(False, []), (False, [])], "bad arguments do nothing")
            self.assertEqual(r[6]["saved"], [[G1, joined(G2, "s1")]])
            self.assertEqual([x["result"] for x in (r[0], r[1], r[2], r[6])], [True, True, True, True])
            self.assertEqual((r[0]["stock"], r[0]["other"]), ("function", "function"), "the stock commands are still registered")

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_order_puts_the_named_groups_first_in_its_order_and_the_others_after_in_theirs(self):
        ext = self.make(V328, name="order")
        self.run_script(ext, "--apply")
        order = ["Manager", "Conductor", "Lead", "Lanes"]
        mine = {"id": "g3", "name": "Mine", "collapsed": False, "sessionIds": ["m1"]}
        other = {"id": "g4", "name": "Other", "collapsed": False, "sessionIds": []}
        r = self.drive(ext, [mine, G1, other, G2], ["s5", "Manager", order], ["s0", "lead", order], ["s1", "Mine", order], ["s9", "Lead", order])
        manager = {"id": "new-id", "name": "Manager", "collapsed": False, "sessionIds": ["s5"]}
        self.assertEqual(r[0]["saved"], [[manager, G2, G1, mine, other]], "a new group takes its tier's place; a Lanes-above-Lead list is sorted too")
        self.assertEqual(r[1]["saved"], [[{**G2, "sessionIds": ["s9", "s0"]}, {**G1, "sessionIds": []}, mine, other]], "a move sorts as it saves")
        self.assertEqual(r[2]["saved"], [[G2, G1, {**mine, "sessionIds": ["m1", "s1"]}, other]], "a group outside the order takes a session and stays after")
        self.assertEqual((r[3]["result"], r[3]["saved"]), (True, [[G2, G1, mine, other]]), "nothing to move: the list is still sorted")
        r = self.drive(ext, [G2, G1, mine], ["s9", "lead", order], ["s0", "Lanes", order])
        self.assertEqual([(x["result"], x["saved"]) for x in r], [(True, []), (True, [])], "a list already so is not saved")

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_command_refuses_an_archived_session_and_the_stock_list_limits(self):
        ext = self.make(V327, name="refuse")
        self.run_script(ext, "--apply")
        arch = self.drive(ext, [G1], ["s1", "Lanes"], archived=["s1"])
        self.assertEqual((arch[0]["result"], arch[0]["saved"]), (False, []), "the provider's save would drop an archived id")
        full = [{"id": "g%d" % i, "name": "N%d" % i, "collapsed": False, "sessionIds": []} for i in range(100)]
        r = self.drive(ext, full, ["s1", "Lanes"], ["s1", "n5"])
        self.assertEqual((r[0]["result"], r[0]["saved"]), (False, []), "100 groups: no new one")
        self.assertEqual(r[1]["result"], True, "an existing group still takes the session")
        crowded = [{"id": "g1", "name": "A", "collapsed": False, "sessionIds": ["x%d" % i for i in range(999)]}, G2]
        r = self.drive(ext, crowded, ["s1", "A"], ["x0", "Lead"])
        self.assertEqual((r[0]["result"], r[0]["saved"]), (False, []), "1000 sessions: no more")
        self.assertEqual((r[1]["result"], r[1]["saved"][0][1]["sessionIds"]), (True, ["s9", "x0"]), "a move adds no session, so it still goes")
        held = [{**g, "sessionIds": ["s7"]} if g["id"] == "g1" else g for g in full]
        self.assertEqual([(x["result"], x["saved"]) for x in self.drive(ext, held, ["s7", "Lanes"])], [(False, [])], "100 groups: a move to a new group is refused and the session stays where it was")

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_unfile_command_takes_the_session_out_of_the_named_group_and_changes_nothing_else(self):
        for variant in (V327, V328):
            ext = self.make(variant, name="unfile%s" % variant["pv"])
            self.run_script(ext, "--apply")
            self.assertTrue(self.marker(ext)["unfile"])
            mine = {"id": "g3", "name": "Mine", "collapsed": False, "sessionIds": ["s1", "s5"]}
            r = self.drive(ext, [G1, G2, mine], ["s0", "Lanes"], ["s0", "lanes"], ["s1", "Lanes"], ["s5", "Lanes"], ["s0", "Nobody"], [5, "Lanes"], ["s0", ""], ["s0", 5], command="callboard unfile session")
            self.assertEqual(r[0]["saved"], [[{**G1, "sessionIds": []}, G2, mine]], "the session leaves its group and the emptied group stays")
            self.assertEqual(r[1]["saved"], r[0]["saved"], "a name in another letter case finds the group")
            self.assertEqual([(x["result"], x["saved"]) for x in r[2:5]], [(True, [])] * 3, "a session in another group (moved by hand), or a group that does not exist, changes nothing")
            self.assertEqual([(x["result"], x["saved"]) for x in r[5:]], [(False, [])] * 3, "bad arguments do nothing")
            self.assertEqual([x["result"] for x in r[:2]], [True, True])
            self.assertEqual((r[0]["stock"], r[0]["other"]), ("function", "function"), "the stock commands are still registered")

    def test_a_missing_or_doubled_anchor_costs_only_the_group_command(self):
        stock = GROUP.replace("addSessionTabToGroup", "addSessionToGroup")
        twice = GROUP + GROUP.replace("toggleFocusView", "toggleFocusView2")
        for label, grp in (("no registration", ""), ("renamed command", stock), ("two registrations", twice), ("another provider call", GROUP.replace(".addActiveSessionTabToGroup()", ".addTab()"))):
            raw = build(V327, grp=grp)
            ext = self.make(V327, name="miss%d" % len(os.listdir(self.t)), raw=raw)
            before = snap(ext)
            self.run_script(ext)
            self.assertEqual((self.rc, self.out.splitlines()[0]), (0, "unpatched-patchable 2.1.328"), label)
            self.assertIn("warning: the group command would be left out (groups anchor (", self.out, label)
            self.assertEqual(snap(ext), before, label)
            self.run_script(ext, "--apply")
            self.assertEqual((self.rc, self.out.splitlines()[0]), (0, "patched 2.1.328"), label)
            self.assertIn("warning: the group command is not in (groups anchor (", self.out, label)
            new = self.js(ext)
            self.assertEqual((new.count(b"cbCwd"), new.count(b"callboard file session")), (6, 0), label)
            marker = self.marker(ext)
            self.assertEqual((marker["patch"], marker["groups"], marker["width"]), (1, False, True), label)
            self.run_script(ext)
            self.assertIn("warning: the group command is not in this patch", self.out, label)
            self.run_script(ext, "--undo")
            self.assertEqual((self.rc, self.js(ext)), (0, raw), label)

    def test_a_file_that_already_has_the_command_is_left_alone(self):
        raw = build(V327, grp=GROUP + 'x.push(Wp("callboard file session",()=>1));')
        ext, marker = self.applied(raw, name="have")
        self.assertEqual((self.rc, marker["groups"]), (0, False))
        self.assertEqual(self.js(ext).count(b"callboard file session"), 1)

    def test_a_patch_from_before_the_command_reads_outdated_and_update_brings_it_in(self):
        mod = load_module()
        ext = self.make(V327, name="old")
        with contextlib.redirect_stdout(io.StringIO()):
            old = load_module()
            old.GROUPS_ANCHOR = rb"(NO)(MATCH)(HERE)"
            old.apply(ext)
        self.assertNotIn(b"callboard file session", self.js(ext))
        self.assertEqual(self.marker(ext)["groups"], False)
        self.reads_outdated_then_updates(ext, "the group command is not in")
        self.assertEqual(self.js(ext), mod.patched(slurp(os.path.join(ext, "extension.js.callboard-orig")), mod.webview(ext))[0])
        self.assertEqual(self.marker(ext)["groups"], True)
        self.assertUnchanged(ext)
        self.assertEqual((self.rc, self.out), (0, "patched 2.1.328\n"))

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_a_patched_copy_of_each_installed_claude_extension_still_parses(self):
        """Reads the installed extensions (their original file, or the live one when never patched) and patches copies in the temp folder; the install is not changed."""
        found = []
        for d in sorted(glob.glob(os.path.join(EXTENSIONS, "anthropic.claude-code-*"))):
            src = os.path.join(d, "extension.js.callboard-orig")
            src = src if os.path.isfile(src) else os.path.join(d, "extension.js")
            if os.path.isfile(src) and os.path.isfile(os.path.join(d, "package.json")):
                found.append((d, src))
        if not found:
            self.skipTest("no installed Claude Code extension")
        for i, (d, src) in enumerate(found):
            ext = os.path.join(self.t, "real%d" % i)
            os.makedirs(ext)
            shutil.copy(src, os.path.join(ext, "extension.js"))
            shutil.copy(os.path.join(d, "package.json"), ext)
            shutil.copytree(os.path.join(d, "webview"), os.path.join(ext, "webview"), ignore=shutil.ignore_patterns("fonts", "*.callboard-orig"))
            web_orig = os.path.join(d, "webview", "index.js.callboard-orig")
            if os.path.isfile(web_orig):
                shutil.copy(web_orig, os.path.join(ext, "webview", "index.js"))
            raw = slurp(os.path.join(ext, "extension.js"))
            self.run_script(ext, "--apply")
            self.assertEqual(self.rc, 0, "%s: the patch no longer applies: %s" % (d, self.err or self.out))
            marker = self.marker(ext)
            self.assertEqual(marker["patch"], 1)
            if marker["groups"]:
                self.assertEqual(self.js(ext).count(b"callboard file session"), 1, d)
                for member in (b".settings.getSessionGroups()", b".settings.getArchivedSessionIds()", b"persistGroupsFromHost("):
                    self.assertIn(member, raw, "%s: the members the command uses" % d)
            if marker["archive"]:
                for member in (b"archiveSessions(", b"broadcastSessionArchiveChanged(", b"getArchivedSessionIds()"):
                    self.assertIn(member, raw, "%s: the members the archive command uses" % d)
            if marker["unfile"]:
                for member in (b".settings.getSessionGroups()", b"persistGroupsFromHost("):
                    self.assertIn(member, raw, "%s: the members the unfile command uses" % d)
            if marker["remote"]:
                for member in (b".allComms", b".channels", b"toggleRemoteControl(", b"remoteControlState"):
                    self.assertIn(member, raw, "%s: the members the remote command uses" % d)
            if marker["list"]:
                self.assertEqual(self.js(ext).count(b"async cbListOne("), 1, d)
            p = subprocess.run(["node", "--check", os.path.join(ext, "extension.js")], capture_output=True, text=True, timeout=120)
            self.assertEqual(p.returncode, 0, "%s: %s" % (d, p.stderr))
            self.run_script(ext, "--undo")
            self.assertEqual(self.js(ext), raw)


# Runs the patched stand-in's list method against fake folder scans: `data` maps a folder to its sessions, `failing` names folders whose scan throws, `hook` makes
# the stock body take its other branch. Each call is an options object or none (the method's own default); prints the session ids and the scans of each.
LIST_RUNNER = r"""
const vm = require('vm'), fs = require('fs')
const code = fs.readFileSync(process.argv[1], 'utf8')
const cfg = JSON.parse(process.argv[2])
;(async () => {
  let scans = []
  const list = async (o) => { scans.push([o.dir, o.limit, o.offset, o.includeWorktrees]); if (cfg.failing.includes(o.dir)) throw new Error('boom'); return (cfg.data[o.dir] || []).map((s) => ({ ...s })) }
  const hooked = async (o, _, h) => { scans.push(['hook', h]); return list(o) }
  const fake = { workspace: { workspaceFolders: cfg.folders.map((f) => ({ uri: { fsPath: f } })) }, commands: { registerCommand: () => ({}) }, window: {} }
  const ctx = vm.createContext({ x: [], Wp: () => {}, F: () => ({}), gd: () => (cfg.hook ? 'H' : undefined), Gd: () => (cfg.hook ? 'H' : undefined), 'c$e': list, 'd$e': list, RHe: hooked, RHf: hooked, G: {}, Gq: {}, $e: fake, Pe: fake, require: () => fake })
  vm.runInContext(code + ';globalThis.W=W', ctx)
  const out = []
  for (const opts of cfg.calls) {
    scans = []
    const inst = Object.assign(Object.create(ctx.W.prototype), { cwd: cfg.cwd })
    let ids, error
    try { ids = (opts === null ? await inst.listSdkSessions() : await inst.listSdkSessions(opts)).map((s) => s.sessionId) } catch (e) { error = e.message }
    out.push({ ids, error, scans })
  }
  console.log(JSON.stringify(out))
})()
"""
# Runs the patched stand-in's archive command against a fake provider and prints the result and what the provider was asked to do.
ARCHIVE_RUNNER = r"""
const vm = require('vm'), fs = require('fs')
const code = fs.readFileSync(process.argv[1], 'utf8')
const start = JSON.parse(process.argv[2])
;(async () => {
  const H = {}, log = [], archived = [...(start.archived || [])]
  const provider = { settings: { getSessionGroups: () => start.groups, getArchivedSessionIds: () => archived, archiveSessions: async (ids) => { log.push(['archive', ids]); archived.push(...ids) } },
    broadcastSessionArchiveChanged: (comms, id, flag) => log.push(['tell', comms === undefined ? 'all' : 'some', id, flag]), persistGroupsFromHost: (g) => log.push(['save', g === start.groups]), addActiveSessionTabToGroup: async () => true, activePanelSessionId: () => 'sid' }
  const fake = { workspace: {}, window: {}, commands: { registerCommand: (id, fn) => { H[id] = fn; return {} } } }
  const ctx = vm.createContext({ x: [], Wp: () => {}, F: () => ({}), G: provider, Gq: provider, $e: fake, Pe: fake, require: () => fake })
  vm.runInContext(code, ctx)
  const out = []
  for (const args of start.calls) { log.length = 0; out.push({ result: await H['callboard archive sessions'](...args), log: [...log] }) }
  console.log(JSON.stringify(out))
})()
"""


# Runs the patched stand-in's remote command against a fake provider whose comms objects hold channels, and prints each result and the toggles it made.
REMOTE_RUNNER = r"""
const vm = require('vm'), fs = require('fs')
const code = fs.readFileSync(process.argv[1], 'utf8')
const start = JSON.parse(process.argv[2])
;(async () => {
  const H = {}, log = []
  const comms = start.comms.map((c) => {
    const channels = new Map(c.map(([key, ch]) => [key, { sessionId: ch.sessionId, remoteControlState: ch.status === undefined ? undefined : { status: ch.status }, ...ch }]))
    return { channels, toggleRemoteControl: async (key, on) => {
      log.push([key, on])
      const ch = channels.get(key)
      if (ch.throws) throw new Error('boom')
      if (!ch.stuck) ch.remoteControlState = { status: on ? 'connected' : 'disconnected' }
    } }
  })
  const provider = { allComms: start.noComms ? undefined : comms, settings: { getSessionGroups: () => [], getArchivedSessionIds: () => [] }, persistGroupsFromHost: () => {}, addActiveSessionTabToGroup: async () => true, activePanelSessionId: () => 'sid' }
  const fake = { workspace: {}, window: {}, commands: { registerCommand: (id, fn) => { H[id] = fn; return {} } } }
  const ctx = vm.createContext({ x: [], Wp: () => {}, F: () => ({}), G: provider, Gq: provider, $e: fake, Pe: fake, require: () => fake })
  vm.runInContext(code, ctx)
  const out = []
  for (const args of start.calls) { log.length = 0; out.push({ result: await H['callboard remote session'](...args), log: [...log] }) }
  console.log(JSON.stringify(out))
})()
"""


class ListAndArchive(Case):
    """The session list and the archive command are optional pieces; each costs only itself when its anchor misses."""

    def node(self, runner, ext, cfg):
        p = subprocess.run(["node", "-e", runner, os.path.join(ext, "extension.js"), json.dumps(cfg)], capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_list_joins_every_folder_of_the_window_newest_first_each_session_once(self):
        for variant in (V327, V328):
            ext, marker = self.applied(variant=variant, name="list%s" % variant["pv"])
            self.assertTrue(marker["list"])
            s = lambda sid, t: {"sessionId": sid, "lastModified": t}
            data = {"/a": [s("a1", 5), s("dup", 1)], "/b": [s("b1", 9), s("dup", 3)], "/c": [s("c1", 7)]}
            r = self.node(LIST_RUNNER, ext, {"cwd": "/a", "folders": ["/a", "/b", "/c"], "data": data, "failing": [], "calls": [None]})[0]
            self.assertEqual(r["ids"], ["b1", "c1", "a1", "dup"])
            self.assertEqual(sorted(x[0] for x in r["scans"]), ["/a", "/b", "/c"])
            self.assertTrue(all(x[3] is False for x in r["scans"]), "each scan keeps the provider's own options")

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_a_call_that_names_a_folder_or_a_limit_or_an_offset_and_a_one_folder_window_are_stock(self):
        ext, _ = self.applied(name="stock")
        base = {"dir": "/a", "includeWorktrees": False}
        two = {"cwd": "/a", "folders": ["/a", "/b"], "data": {"/a": [{"sessionId": "a1", "lastModified": 1}], "/b": [{"sessionId": "b1", "lastModified": 2}]}, "failing": []}
        r = self.node(LIST_RUNNER, ext, {**two, "calls": [{**base, "dir": "/b"}, {**base, "limit": 5}, {**base, "offset": 1}]})
        self.assertEqual([(x["ids"], len(x["scans"])) for x in r], [(["b1"], 1), (["a1"], 1), (["a1"], 1)], "one scan each, of the folder asked")
        r = self.node(LIST_RUNNER, ext, {**two, "folders": ["/a"], "calls": [None]})[0]
        self.assertEqual((r["ids"], len(r["scans"])), (["a1"], 1))
        r = self.node(LIST_RUNNER, ext, {**two, "folders": [], "calls": [None]})[0]
        self.assertEqual((r["ids"], len(r["scans"])), (["a1"], 1))

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_a_folder_that_cannot_be_scanned_adds_nothing_but_the_first_folder_fails_as_before(self):
        ext, _ = self.applied(name="fail")
        data = {"/a": [{"sessionId": "a1", "lastModified": 1}], "/b": [{"sessionId": "b1", "lastModified": 2}]}
        two = {"cwd": "/a", "folders": ["/a", "/b"], "data": data, "calls": [None]}
        self.assertEqual(self.node(LIST_RUNNER, ext, {**two, "failing": ["/b"]})[0]["ids"], ["a1"])
        r = self.node(LIST_RUNNER, ext, {**two, "failing": ["/a"]})[0]
        self.assertEqual((r.get("ids"), r.get("error")), (None, "boom"))

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_stock_body_keeps_its_other_branch_for_each_folder(self):
        ext, _ = self.applied(name="hook")
        r = self.node(LIST_RUNNER, ext, {"cwd": "/a", "folders": ["/a", "/b"], "data": {"/b": [{"sessionId": "b1", "lastModified": 1}]}, "failing": [], "hook": True, "calls": [None]})[0]
        self.assertEqual(r["ids"], ["b1"])
        self.assertEqual(sorted(x[1] for x in r["scans"] if x[0] == "hook"), ["H", "H"])

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_archive_command_archives_only_the_listed_sessions_of_the_named_group(self):
        for variant in (V327, V328):
            ext, marker = self.applied(variant=variant, name="arch%s" % variant["pv"])
            self.assertTrue(marker["archive"])
            r = self.node(ARCHIVE_RUNNER, ext, {"groups": [{**G1, "sessionIds": ["s0", "s1"]}, G2], "calls": [
                ["Lanes", ["s0", "s9", "zz", 5, "s0"]], ["lanes", ["s1"]], [5, ["s0"]], ["Lanes", "s0"], ["Nope", ["s0"]], ["Lanes", []], ["Lead", ["s0"]]]})
            self.assertEqual(r[0]["result"], ["s0"], "s9 is in another group, zz in none, 5 is no id, a repeat counts once")
            self.assertEqual(r[0]["log"], [["archive", ["s0"]], ["tell", "all", "s0", True], ["save", True]], "the provider archives, tells every sidebar, then saves the groups")
            self.assertEqual(r[1]["result"], ["s1"], "a group name in any letter case")
            self.assertEqual([(x["result"], x["log"]) for x in r[2:]], [([], [])] * 5, "a bad argument, a group of no such name, no ids, or an id of another group: nothing is called")

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_archive_command_skips_a_session_that_is_archived_already(self):
        ext, _ = self.applied(name="again")
        r = self.node(ARCHIVE_RUNNER, ext, {"groups": [{**G1, "sessionIds": ["s0", "s1"]}], "archived": ["s1"], "calls": [["Lanes", ["s1", "s0"]], ["Lanes", ["s0"]]]})
        self.assertEqual((r[0]["result"], r[0]["log"][0]), (["s0"], ["archive", ["s0"]]))
        self.assertEqual((r[1]["result"], r[1]["log"]), ([], []), "s0 is archived by now")

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_remote_command_turns_the_channel_of_the_session_on_or_off_and_says_what_it_found(self):
        for variant in (V327, V328):
            ext, marker = self.applied(variant=variant, name="remote%s" % variant["pv"])
            self.assertTrue(marker["remote"])
            comms = [[["k1", {"sessionId": "s1", "status": "disconnected"}], ["k2", {"sessionId": "s2", "status": "connected"}], ["k3", {"sessionId": None}]],
                     [["k4", {"sessionId": "s4", "status": "connecting"}], ["k5", {"sessionId": "s5", "status": "disconnected", "throws": True}], ["k6", {"sessionId": "s6", "status": "disconnected", "stuck": True}]],
                     [["k7", {"sessionId": "dup", "status": "disconnected"}]], [["k8", {"sessionId": "dup", "status": "disconnected"}]]]
            calls = [["s1", True], ["s1", True], ["s2", False], ["s2", False], ["s1", False], ["nobody", True], [None, True], ["s1", "yes"], ["s1"], ["s4", True], ["s5", True], ["s6", True], ["dup", True]]
            r = self.node(REMOTE_RUNNER, ext, {"comms": comms, "calls": calls})
            self.assertEqual([x["result"] for x in r], ["ok", "ok", "ok", "ok", "ok", "no-channel", "bad-request", "bad-request", "bad-request", "busy", "failed", "failed", "ambiguous"])
            self.assertEqual([x["log"] for x in r], [[["k1", True]], [], [["k2", False]], [], [["k1", False]], [], [], [], [], [], [["k5", True]], [["k6", True]], []],
                             "a toggle only when the channel is not in the state asked for, and none for a bad argument, no channel, a connecting channel or two channels")

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_remote_command_turns_off_a_link_that_may_reconnect(self):
        ext, _ = self.applied(name="reconnect")
        dropped = {"status": "disconnected", "mayReconnect": True}
        comms = [[["k1", {"sessionId": "s1", "remoteControlState": dropped}], ["k2", {"sessionId": "s2", "remoteControlState": dropped, "stuck": True}],
                  ["k3", {"sessionId": "s3", "remoteControlState": dropped}]]]
        r = self.node(REMOTE_RUNNER, ext, {"comms": comms, "calls": [["s1", False], ["s1", False], ["s2", False], ["s3", True]]})
        self.assertEqual([(x["result"], x["log"]) for x in r], [("ok", [["k1", False]]), ("ok", []), ("failed", [["k2", False]]), ("ok", [["k3", True]])])

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_remote_command_asks_for_no_channel_when_the_provider_has_no_comms(self):
        ext, _ = self.applied(name="nocomms")
        r = self.node(REMOTE_RUNNER, ext, {"comms": [], "noComms": True, "calls": [["s1", True]]})
        self.assertEqual(r[0]["result"], "no-channel")

    def test_a_missing_list_anchor_costs_only_the_list_and_a_missing_group_anchor_costs_only_the_two_commands_there(self):
        for label, raw, left, kept in (
            ("renamed method", build(V327).replace(b"async listSdkSessions", b"async listSessionsFromSdk"), ("list", "session list"), ("groups", "archive", "unfile", "remote")),
            ("doubled method", build(V327).replace(b"function Act(", b"class Z{async listSdkSessions(e=this.sessionListOptions()){let t=gd();return t===void 0?await c$e(e):await RHe(e,void 0,t)}}function Act("), ("list", "session list"), ("groups", "archive", "unfile", "remote")),
            ("no group registration", build(V327, grp=""), ("groups", "group command", "archive", "unfile", "remote"), ("list",)),
        ):
            ext = self.make(V327, name="miss%d" % len(os.listdir(self.t)), raw=raw)
            self.run_script(ext, "--apply")
            self.assertEqual((self.rc, self.out.splitlines()[0]), (0, "patched 2.1.328"), label)
            marker = self.marker(ext)
            self.assertEqual([marker[f] for f in left if f in marker], [False] * len([f for f in left if f in marker]), label)
            self.assertEqual([marker[f] for f in kept], [True] * len(kept), label)
            self.assertEqual((marker["width"], marker["pie"]), (True, True), label)
            self.assertEqual(self.js(ext).count(b"cbCwd"), 6, label)
            self.run_script(ext, "--undo")
            self.assertEqual((self.rc, self.js(ext)), (0, raw), label)

    def test_a_file_that_already_has_the_helper_or_the_command_is_left_alone(self):
        ext, marker = self.applied(raw=build(V327) + b"var cbListOne=1;", name="havelist")
        self.assertEqual(marker["list"], False)
        ext, marker = self.applied(raw=build(V327, grp=GROUP + 'x.push(Wp("callboard archive sessions",()=>1));'), name="havearch")
        self.assertEqual((marker["archive"], self.js(ext).count(b"callboard archive sessions")), (False, 1))
        ext, marker = self.applied(raw=build(V327, grp=GROUP + 'x.push(Wp("callboard unfile session",()=>1));'), name="haveunfile")
        self.assertEqual((marker["unfile"], self.js(ext).count(b"callboard unfile session")), (False, 1))
        ext, marker = self.applied(raw=build(V327, grp=GROUP + 'x.push(Wp("callboard remote session",()=>1));'), name="haveremote")
        self.assertEqual((marker["remote"], self.js(ext).count(b"callboard remote session")), (False, 1))

    def test_an_install_from_before_the_unfile_command_reads_outdated_and_update_brings_it_in(self):
        mod = load_module()
        ext = self.make(V327, name="oldunfile")
        with contextlib.redirect_stdout(io.StringIO()):
            old = load_module()
            old.PIECES = tuple((f, n, needs, (lambda: ([("ext", "not here", rb"(?!)", lambda m: b"")], [], ())) if f == "unfile" else parts) for f, n, needs, parts in old.PIECES)
            old.apply(ext)
        self.assertNotIn(b"callboard unfile session", self.js(ext))
        self.assertEqual(self.marker(ext)["unfile"], False)
        self.reads_outdated_then_updates(ext, "the unfile command is not in")
        self.assertEqual(self.js(ext), mod.patched(slurp(os.path.join(ext, "extension.js.callboard-orig")), mod.webview(ext))[0])
        self.assertEqual(self.marker(ext)["unfile"], True)

    def test_an_install_from_before_the_list_reads_outdated_and_update_brings_it_in(self):
        mod = load_module()
        ext = self.make(V327, name="oldlist")
        with contextlib.redirect_stdout(io.StringIO()):
            old = load_module()
            old.LIST_ANCHOR = rb"(NO)(MATCH)(HERE)"
            old.apply(ext)
        self.assertNotIn(b"cbListOne", self.js(ext))
        self.reads_outdated_then_updates(ext, "the session list is not in")
        self.assertEqual(self.js(ext), mod.patched(slurp(os.path.join(ext, "extension.js.callboard-orig")), mod.webview(ext))[0])
        self.assertEqual(self.marker(ext)["list"], True)


class Update(Case):
    """An install made by an older script reads outdated; --update rebuilds it from the backup original and never leaves a half patch."""

    def current(self, raw):
        mod = load_module()
        return mod.patched(raw, mod.webview(self.ext))[0]

    def test_an_up_to_date_install_reads_patched_and_update_has_nothing_to_do(self):
        self.run_script(self.ext, "--apply")
        self.assertUnchanged(self.ext)
        self.assertEqual((self.rc, self.out), (0, "patched 2.1.328\n"))
        self.assertUnchanged(self.ext, "--update")
        self.assertEqual((self.rc, self.out), (0, "already patched 2.1.328\n"))

    def old_marker(self):
        """Applies the patch and drops the folder patch and pie tooltip fields from its marker; returns that marker."""
        self.run_script(self.ext, "--apply")
        old = {k: v for k, v in self.marker().items() if k not in ("cwd", "pietip")}
        with open(os.path.join(self.ext, "callboard-cwd-patch.json"), "w") as f:
            json.dump(old, f)
        return old

    def test_a_marker_without_the_folder_patch_and_tooltip_fields_reads_outdated_and_update_only_adds_them(self):
        """The same bytes under a marker with neither field: no warning, and --update rewrites the marker only."""
        old = self.old_marker()
        js, web = self.js(), slurp(os.path.join(self.ext, "webview", "index.js"))
        self.reads_outdated_then_updates(self.ext, "the marker does not record the folder patch, the pie tooltip")
        self.assertNotIn("warning", self.out)
        self.assertEqual((self.js(), slurp(os.path.join(self.ext, "webview", "index.js"))), (js, web))
        self.assertEqual(self.marker(), dict(old, cwd=True, pietip=True))
        self.reads_patched(self.ext)

    def test_a_marker_without_those_fields_and_no_backup_to_rebuild_from_reads_patched_with_no_warning(self):
        """A missing field counts as in, as the panels extension reads it; only a field that is false warns."""
        self.old_marker()
        os.unlink(os.path.join(self.ext, "extension.js.callboard-orig"))
        self.reads_patched(self.ext)

    def test_an_install_made_by_an_older_script_reads_outdated_and_apply_refuses_it(self):
        for name, attrs, why in (
            ("code", dict(WIDTH_CSS='[class*="x_"]{margin:0!important}'), "the patch code differs from this script's"),
            ("width", dict(CSS_ANCHOR=b"<no-such-tag>"), "the panel width is not in"),
        ):
            ext = self.make(V327, name=name)
            self.older(ext, **attrs)
            self.assertUnchanged(ext)
            self.assertEqual((self.rc, self.out.splitlines()[0]), (1, "outdated 2.1.328: " + why), name)
            self.assertIn("Run --update: it rebuilds the patch from the backup", self.out)
            self.assertUnchanged(ext, "--apply")
            self.assertEqual(self.rc, 1)
            self.assertIn("run --update", self.err)

    def test_update_brings_it_to_the_current_bytes_and_keeps_the_backup_byte_identical(self):
        orig = self.js()
        self.older(self.ext, WIDTH_CSS="a{b:c}")
        backup = slurp(os.path.join(self.ext, "extension.js.callboard-orig"))
        self.run_script(self.ext, "--update")
        self.assertEqual((self.rc, self.out.splitlines()[0]), (0, "updated 2.1.328"))
        self.assertEqual(self.js(), self.current(orig))
        self.assertEqual(slurp(os.path.join(self.ext, "extension.js.callboard-orig")), backup)
        self.assertEqual(backup, orig)
        marker = self.marker(self.ext)
        self.assertEqual((marker["width"], marker["original_sha256"], marker["patched_sha256"]),
                         (True, hashlib.sha256(orig).hexdigest(), hashlib.sha256(self.js()).hexdigest()))
        self.assertEqual(sorted(os.listdir(self.ext)), ["callboard-cwd-patch.json", "extension.js", "extension.js.callboard-orig", "package.json", "webview"])
        self.assertUnchanged(self.ext)
        self.assertEqual((self.rc, self.out), (0, "patched 2.1.328\n"))

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_updated_code_still_runs(self):
        self.older(self.ext, WIDTH_CSS="a{b:c}")
        self.run_script(self.ext, "--update")
        p = subprocess.run(["node", "-e", RUNNER, os.path.join(self.ext, "extension.js")], capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout)["setup"], ["/b", "/a", "/a"])

    def test_undo_after_an_update_restores_the_original_byte_for_byte(self):
        orig = self.js()
        self.older(self.ext, WIDTH_CSS="a{b:c}")
        self.run_script(self.ext, "--update")
        self.run_script(self.ext, "--undo")
        self.assertEqual((self.rc, self.js()), (0, orig))
        self.assertEqual(sorted(os.listdir(self.ext)), STOCK)

    def test_an_update_this_script_cannot_build_changes_nothing(self):
        orig = self.js()
        self.older(self.ext, WIDTH_CSS="a{b:c}")
        mod = load_module()
        mod.PIECES = mod.PIECES[:1]
        mod.ANCHORS = mod.ANCHORS + (("extra anchor", rb"zzz", lambda m: b""),)
        before = snap(self.ext)
        self.assertEqual(mod.state(self.ext)[::2], ("outdated", "this script no longer fits the backup: the folder patch: extra anchor (no match)"))
        with self.assertRaises(SystemExit) as cm:
            mod.update(self.ext)
        self.assertEqual(cm.exception.code, 1)
        self.assertEqual(snap(self.ext), before)
        self.assertEqual(slurp(os.path.join(self.ext, "extension.js.callboard-orig")), orig)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(mod.main([self.ext]), 1)
        self.assertIn("--update refuses this one", out.getvalue())
        self.assertNotIn("Run --update", out.getvalue())
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
            mod.apply(self.ext)
        self.assertIn("--update refuses it: run --undo, or reinstall the extension", err.getvalue())
        self.assertNotIn("run --update", err.getvalue())

    def test_check_and_update_agree_when_the_names_collide(self):
        """A name of the folder patch that the backup already holds: the check and the update both build the patch without it."""
        self.older(self.ext, WIDTH_CSS="a{b:c}")
        mod = load_module()
        mod.NAME = "é".encode("utf-8")
        self.assertEqual(mod.state(self.ext)[::2], ("outdated", "the patch code differs from this script's"))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(mod.update(self.ext), 0)
        self.assertIn("warning: the folder patch is not in (the file already contains é)", out.getvalue())
        self.assertEqual((self.marker()["cwd"], self.marker()["restore"], self.marker()["width"]), (False, False, True))
        self.assertEqual(mod.state(self.ext)[0], "patched")

    def test_without_a_matching_backup_the_marker_decides(self):
        self.older(self.ext, WIDTH_CSS="a{b:c}")
        os.unlink(os.path.join(self.ext, "extension.js.callboard-orig"))
        self.assertUnchanged(self.ext)
        self.assertEqual((self.rc, self.out), (0, "patched 2.1.328\n"))

    def test_a_spare_link_left_by_a_killed_update_goes_with_the_next_update_or_undo(self):
        orig = self.js()
        for last in ("--update", "--undo"):
            ext = self.make(V327, name="spare" + last)
            self.older(ext, WIDTH_CSS="a{b:c}")
            os.link(os.path.join(ext, "extension.js.callboard-orig"), os.path.join(ext, "extension.js.callboard-prev"))
            self.run_script(ext, last)
            self.assertEqual(self.rc, 0, last)
            self.assertNotIn("extension.js.callboard-prev", os.listdir(ext), last)
        self.assertEqual(self.js(ext), orig)

    def test_a_failed_write_keeps_the_previous_patch_intact(self):
        for failing in ("extension.js", "callboard-cwd-patch.json"):
            ext = self.make(V327, name="f-" + failing)
            self.older(ext, WIDTH_CSS="a{b:c}")
            before = snap(ext)
            mod = load_module()
            real = mod.put

            def put(path, content, mode, failing=failing, real=real):
                if os.path.basename(path) == failing:
                    raise OSError(28, "No space left on device")
                real(path, content, mode)

            mod.put = put
            with self.assertRaises(SystemExit) as cm:
                mod.update(ext)
            self.assertEqual(cm.exception.code, 1, failing)
            self.assertEqual(snap(ext), before, failing)
            self.run_script(ext)
            self.assertEqual((self.rc, self.out.split(":")[0]), (1, "outdated 2.1.328"), failing)
            self.run_script(ext, "--undo")
            self.assertEqual((self.rc, sorted(os.listdir(ext))), (0, STOCK), failing)


# Runs the patched stand-in's panel serializer and setupPanel under a fake vscode, with a real config folder, and prints the folder each panel was set up in.
RESTORE_RUNNER = r"""
const vm = require('vm'), fs = require('fs'), path = require('path')
const [file, cfg, ...folders] = process.argv.slice(1)
const code = fs.readFileSync(file, 'utf8')
const SB = process.env.SID_B, SA = process.env.SID_A
function boot(list) {
  const fake = { workspace: { workspaceFolders: list.map((f) => ({ name: path.basename(f), uri: { fsPath: f } })) },
    commands: { registerCommand: () => ({}) },
    window: { registerWebviewPanelSerializer: (id, h) => { fake.serializer = h } } }
  const ctx = vm.createContext({ x: [], Wp: () => {}, F: () => ({}), $e: fake, Pe: fake, process: { env: { CLAUDE_CONFIG_DIR: cfg } },
    nL: (f) => f(), sw: (v) => typeof v === 'string', ice: () => true,
    require: (m) => (m === 'vscode' ? fake : require(m)) })
  vm.runInContext(code + ';globalThis.W=W;globalThis.Act=Act', ctx)
  const seen = []
  const c = Object.create(ctx.W.prototype)
  c.panelFullEditor = new Map()
  Object.assign(c, { notePanelRevived() {}, registerPanelSession() {}, restoredTabSetup: (st) => ({ fullEditor: false, openSession: st.openedFor }) })
  const real = ctx.W.prototype.setupPanel
  c.setupPanel = function (...a) { seen.push(real.apply(this, a)) }
  ctx.Act(c)
  return { c, fake, seen, real: (...a) => real.apply(c, a) }
}
const restore = (list, state) => { const b = boot(list); b.fake.serializer.deserializeWebviewPanel({ title: 't' }, state); return b.seen[0] }
const out = {}
out.inB = restore(folders, { sessionID: SB })
out.inA = restore(folders, { sessionID: SA })
out.none = restore(folders, { sessionID: '00000000-0000-4000-8000-000000000000' })
out.opened = restore(folders, { openedFor: SB })
out.noState = restore(folders, undefined)
out.single = restore([folders[1]], { sessionID: SB })
out.bad = restore(folders, { sessionID: 'x/../' + SB })
const b = boot(folders)
out.create = [b.real(1, SB, 3, 4, 5, false, undefined), b.real(1, SB, 3, 4, 5, false, folders[0]), b.real(1, undefined, 3, 4, 5, false, undefined)]
out.method = [b.c.cbFolderOf(SB), b.c.cbFolderOf(7), b.c.cbFolderOf('x'), boot([folders[1]]).c.cbFolderOf(SB)]
console.log(JSON.stringify(out))
"""


TABGROUP_RUNNER = r"""
const vm = require('vm'), fs = require('fs')
const fake = { workspace: {}, window: {}, commands: { registerCommand: () => ({}) } }
const ctx = vm.createContext({ x: [], Wp: () => {}, F: () => ({}), G: {}, Gq: {}, $e: fake, Pe: fake, require: () => fake })
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8') + ';globalThis.W=W', ctx)
const open = async (groups, ...args) => {
  const w = Object.assign(Object.create(ctx.W.prototype), { groups, splits: 0, setupPanel: () => 0, sessionPanels: new Map() })
  const r = await w.createPanel(undefined, undefined, ...args)
  return { splits: w.splits, locked: r.startedInNewColumn, column: r.column }
}
;(async () => {
  console.log(JSON.stringify({
    none: await open([]),
    given: await open([], 5),
    claude: await open([{ viewColumn: 3, startsClaudeGroup: false }]),
    emptyLone: await open([{ viewColumn: 1, startsClaudeGroup: true }]),
  }))
})()
"""


class TabGroup(Case):
    """The tab group fix is one optional pair of edits: a new Claude tab opens in the active group instead of a new one, and nothing locks a group."""

    def test_the_two_edits_go_in_once_and_the_marker_says_so(self):
        ext, marker = self.applied()
        self.assertEqual((self.rc, marker["tabgroup"], marker["width"]), (0, True, True))
        self.assertEqual(self.out.count("warning"), 0)
        new = self.js(ext)
        self.assertEqual(new.count(b"_=void 0}"), 1)
        self.assertEqual(new.count(b",l=!1}"), 1)
        self.assertNotIn(b"await this.startClaudeGroup()", new)
        self.assertNotIn(b"?.startsClaudeGroup??", new)

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_a_new_panel_opens_in_the_active_group_and_no_group_is_started_or_locked(self):
        ext, _ = self.applied()
        stock = self.make(V327, name="stock")
        run = lambda e: json.loads(subprocess.run(["node", "-e", TABGROUP_RUNNER, os.path.join(e, "extension.js")], capture_output=True, text=True, timeout=60, check=True).stdout)
        self.assertEqual(run(stock)["none"], {"splits": 1, "locked": True, "column": 2})
        self.assertEqual(run(ext), {
            "none": {"splits": 0, "locked": False, "column": 9},
            "given": {"splits": 0, "locked": False, "column": 5},
            "claude": {"splits": 0, "locked": False, "column": 3},
            "emptyLone": {"splits": 0, "locked": False, "column": 1},
        })

    def test_a_missing_or_doubled_anchor_costs_only_the_tab_group_fix(self):
        raw = build(V327)
        misses = {
            "no call": raw.replace(b"await this.startClaudeGroup()", b"await this.startGroup()"),
            "no flag": raw.replace(b"_?.startsClaudeGroup??!1", b"_?.startsClaudeGroup"),
            "two calls": raw.replace(b"_=await this.startClaudeGroup()}", b"_=await this.startClaudeGroup()}_=await this.startClaudeGroup();"),
        }
        for label, bad in misses.items():
            ext = self.make(V327, name="m%d" % len(os.listdir(self.t)), raw=bad)
            self.run_script(ext)
            self.assertEqual((self.rc, self.out.splitlines()[0]), (0, "unpatched-patchable 2.1.328"), label)
            self.assertIn("warning: the tab group fix would be left out (tab group ", self.out, label)
            self.run_script(ext, "--apply")
            self.assertEqual((self.rc, self.out.splitlines()[0]), (0, "patched 2.1.328"), label)
            self.assertIn("warning: the tab group fix is not in (tab group ", self.out, label)
            new = self.js(ext)
            self.assertIn(b"callboard-width", new, label)
            self.assertNotIn(b"_=void 0}", new, label)
            self.assertNotIn(b",l=!1}", new, label)
            marker = self.marker(ext)
            self.assertEqual((marker["tabgroup"], marker["width"]), (False, True), label)
            self.run_script(ext, "--undo")
            self.assertEqual((self.rc, self.js(ext)), (0, bad), label)

    def test_an_install_from_before_the_fix_reads_outdated_and_update_brings_it_in(self):
        mod = load_module()
        ext = self.make(V327, name="older")
        with contextlib.redirect_stdout(io.StringIO()):
            mod.PIECES = tuple(p for p in mod.PIECES if p[0] != "tabgroup")
            mod.apply(ext)
        self.assertNotIn("tabgroup", self.marker(ext))
        self.reads_outdated_then_updates(ext, "the tab group fix is not in")
        self.assertTrue(self.marker(ext)["tabgroup"])
        self.assertIn(b"_=void 0}", self.js(ext))
        self.reads_patched(ext)
        self.run_script(ext, "--undo")
        self.assertEqual(self.js(ext), build(V327))


ADDDIR_RUNNER = r"""
const vm = require('vm'), fs = require('fs')
const fake = { workspace: {}, window: {}, commands: { registerCommand: () => ({}) } }
const ctx = vm.createContext({ x: [], Wp: () => {}, F: () => ({}), G: {}, Gq: {}, $e: fake, Pe: fake, require: () => fake })
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8') + ';globalThis.W=W', ctx)
const w = Object.assign(Object.create(ctx.W.prototype), { cwd: '/a', others: async () => ['/b', '/c'] })
;(async () => {
  const pick = (o) => ({ cwd: o.cwd, dirs: o.additionalDirectories })
  console.log(JSON.stringify({ trusted: pick(await w.spawnClaude()), untrusted: pick(await w.spawnClaude(undefined, '/u')), sdk: w.sdkOptions(1, ['/s'], '/a').additionalDirectories }))
})()
"""


class AddDir(Case):
    """The add-dir fix is one optional edit: a session gets none of the window's other folders as additional directories."""

    def test_the_edit_goes_in_once_and_the_marker_says_so(self):
        ext, marker = self.applied()
        self.assertEqual((self.rc, marker["adddir"], marker["tabgroup"]), (0, True, True))
        self.assertEqual(self.out.count("warning"), 0)
        new = self.js(ext)
        self.assertNotIn(b"additionalDirectories:C,", new)
        self.assertEqual(new.count(b"additionalDirectories:[],"), 1)
        self.assertIn(b"additionalDirectories:y,", new)

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_a_session_gets_no_other_folder_and_the_untrusted_start_and_the_sdk_are_unchanged(self):
        ext, _ = self.applied()
        stock = self.make(V327, name="stock")
        run = lambda e: json.loads(subprocess.run(["node", "-e", ADDDIR_RUNNER, os.path.join(e, "extension.js")], capture_output=True, text=True, timeout=60, check=True).stdout)
        untrusted = {"cwd": "/u", "dirs": []}
        self.assertEqual(run(stock), {"trusted": {"cwd": "/a", "dirs": ["/b", "/c"]}, "untrusted": untrusted, "sdk": ["/s"]})
        self.assertEqual(run(ext), {"trusted": {"cwd": "/a", "dirs": []}, "untrusted": untrusted, "sdk": ["/s"]})

    def test_a_missing_or_doubled_anchor_costs_only_the_add_dir_fix(self):
        raw = build(V327)
        misses = {
            "no option": raw.replace(b"additionalDirectories:C,", b"extraDirectories:C,"),
            "no untrusted branch": raw.replace(b"&&{cwd:x,additionalDirectories:[]}", b"&&{cwd:x}"),
            "two options": raw.replace(b"settings:1}", b"settings:1},G2={cwd:T,additionalDirectories:C,...x!==void 0&&{cwd:x,additionalDirectories:[]}}"),
        }
        for label, bad in misses.items():
            ext = self.make(V327, name="m%d" % len(os.listdir(self.t)), raw=bad)
            self.run_script(ext)
            self.assertEqual((self.rc, self.out.splitlines()[0]), (0, "unpatched-patchable 2.1.328"), label)
            self.assertIn("warning: the add-dir fix would be left out (add-dir option ", self.out, label)
            self.run_script(ext, "--apply")
            self.assertEqual((self.rc, self.out.splitlines()[0]), (0, "patched 2.1.328"), label)
            self.assertIn("warning: the add-dir fix is not in (add-dir option ", self.out, label)
            new = self.js(ext)
            self.assertIn(b"_=void 0}", new, label)
            self.assertNotIn(b"additionalDirectories:[],...", new, label)
            marker = self.marker(ext)
            self.assertEqual((marker["adddir"], marker["tabgroup"]), (False, True), label)
            self.run_script(ext, "--undo")
            self.assertEqual((self.rc, self.js(ext)), (0, bad), label)

    def test_an_install_from_before_the_fix_reads_outdated_and_update_brings_it_in(self):
        mod = load_module()
        ext = self.make(V327, name="older")
        with contextlib.redirect_stdout(io.StringIO()):
            mod.PIECES = tuple(p for p in mod.PIECES if p[0] != "adddir")
            mod.apply(ext)
        self.assertNotIn("adddir", self.marker(ext))
        self.reads_outdated_then_updates(ext, "the add-dir fix is not in")
        self.assertTrue(self.marker(ext)["adddir"])
        self.assertIn(b"additionalDirectories:[],...", self.js(ext))
        self.reads_patched(ext)
        self.run_script(ext, "--undo")
        self.assertEqual(self.js(ext), build(V327))


class Restore(Case):
    """The restore fix is one optional group of three edits: a restored or reopened panel finds the window folder that holds its session's transcript."""

    SID_A = "11111111-1111-4111-8111-111111111111"
    SID_B = "22222222-2222-4222-8222-222222222222"

    def test_the_three_edits_go_in_once_and_the_marker_says_so(self):
        ext, marker = self.applied()
        self.assertEqual((self.rc, marker["restore"], marker["width"]), (0, True, True))
        self.assertEqual(self.out.count("warning"), 0)
        new = self.js(ext)
        self.assertEqual(new.count(b"cbFolderOf(cbrS){"), 1)
        self.assertEqual(new.count(b"cbCwd??=this.cbFolderOf(t);"), 1)
        self.assertEqual(new.count(b'c.setupPanel(w,x,void 0,k,void 0,!1,c.cbFolderOf(typeof C?.sessionID==="string"?C.sessionID:x));'), 1)
        self.assertLess(new.index(b"c.setupPanel(w,x,void 0,k,void 0,!1"), new.index(b"let R=typeof C?.sessionID"))
        self.assertIn(b"}cbFolderOf(cbrS){", new)
        self.assertIn(b"}setupPanel(e,t,n,r,o,s=!1,cbCwd){cbCwd??=this.cbFolderOf(t);this.panelFullEditor.set", new)

    def test_other_minified_names_still_match(self):
        raw = build(V328).replace(b"nL(", b"qZ(").replace(b"(c)", b"(Q9)").replace(b"c.notePanelRevived", b"Q9.notePanelRevived").replace(b"c.restoredTabSetup", b"Q9.restoredTabSetup")
        raw = raw.replace(b"c.setupPanel(w,x,void 0,k)", b"Q9.setupPanel(w,x,void 0,k)").replace(b"let C=T", b"let Z=T").replace(b"C?.sessionID", b"Z?.sessionID").replace(b"C.sessionID", b"Z.sessionID")
        raw = raw.replace(b"C??{}", b"Z??{}").replace(b"C?.sessionUpdatedAt", b"Z?.sessionUpdatedAt").replace(b"c.registerPanelSession", b"Q9.registerPanelSession").replace(b"let R=", b"let Y=").replace(b":x;if(sw(R)&&ice(R,", b":x;if(sw(Y)&&ice(Y,").replace(b"registerPanelSession(R,w)", b"registerPanelSession(Y,w)")
        ext, marker = self.applied(raw, name="names")
        self.assertEqual((self.rc, marker["restore"]), (0, True))
        self.assertIn(b'Q9.setupPanel(w,x,void 0,k,void 0,!1,Q9.cbFolderOf(typeof Z?.sessionID==="string"?Z.sessionID:x));', self.js(ext))

    def test_a_missing_restore_anchor_costs_only_the_restore_fix(self):
        raw = build(V327)
        misses = {
            "no serializer": raw.replace(b"c.setupPanel(w,x,void 0,k);", b"c.setupPanel(w,x,void 0,k,1);"),
            "id read differently": raw.replace(b'typeof C?.sessionID==="string"', b'C?.sessionID!==void 0'),
            "two serializers": raw + raw[raw.index(b"function Act"):raw.index(b'x.push(Wp("claude-vscode.editor.open"')].replace(b"Act", b"Act2"),
        }
        for label, bad in misses.items():
            ext = self.make(V327, name="m%d" % len(os.listdir(self.t)), raw=bad)
            before = snap(ext)
            self.run_script(ext)
            self.assertEqual((self.rc, self.out.splitlines()[0]), (0, "unpatched-patchable 2.1.328"), label)
            self.assertIn("warning: the restore fix would be left out (restore anchor ", self.out, label)
            self.assertEqual(snap(ext), before, label)
            self.run_script(ext, "--apply")
            self.assertEqual((self.rc, self.out.splitlines()[0]), (0, "patched 2.1.328"), label)
            self.assertIn("warning: the restore fix is not in (restore anchor ", self.out, label)
            new = self.js(ext)
            self.assertNotIn(b"cbFolderOf", new, label)
            self.assertEqual(new.count(b"cbCwd"), 5, label)
            self.assertIn(b"callboard-width", new, label)
            marker = self.marker(ext)
            self.assertEqual((marker["restore"], marker["width"]), (False, True), label)
            self.run_script(ext)
            self.assertEqual((self.rc, self.out.splitlines()[0]), (0, "patched 2.1.328"), label)
            self.assertIn("warning: the restore fix is not in this patch.", self.out, label)
            self.run_script(ext, "--undo")
            self.assertEqual((self.rc, self.js(ext)), (0, bad), label)
            self.assertEqual(sorted(os.listdir(ext)), STOCK, label)

    def test_a_file_that_already_has_the_method_is_left_alone(self):
        raw = build(V327).replace(b"class W{", b"class W{cbFolderOf(){}")
        ext, marker = self.applied(raw, name="have")
        self.assertEqual((self.rc, marker["restore"]), (0, False))
        self.assertEqual(self.js(ext).count(b"cbFolderOf("), 1)
        self.assertIn("the file already contains cbFolderOf", self.out)

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_a_restored_or_reopened_panel_starts_in_the_folder_of_its_transcript(self):
        ext, _ = self.applied(name="run")
        fa, fb = os.path.join(self.t, "repo-a"), os.path.join(self.t, "repo b.x")
        cfg = os.path.join(self.t, "cfg")
        for folder, sid in ((fa, self.SID_A), (fb, self.SID_B)):
            os.makedirs(folder)
            d = os.path.join(cfg, "projects", "".join(c if c.isalnum() and c.isascii() else "-" for c in folder))
            os.makedirs(d)
            open(os.path.join(d, sid + ".jsonl"), "w").close()
        env = dict(os.environ, SID_A=self.SID_A, SID_B=self.SID_B)
        p = subprocess.run(["node", "-e", RESTORE_RUNNER, os.path.join(ext, "extension.js"), cfg, fa, fb], capture_output=True, text=True, timeout=60, env=env)
        self.assertEqual(p.returncode, 0, p.stderr)
        got = json.loads(p.stdout)
        self.assertEqual((got["inB"], got["inA"]), (fb, fa))
        self.assertEqual((got["none"], got["noState"], got["bad"]), (fa, fa, fa))
        self.assertEqual(got["opened"], fb)
        self.assertEqual(got["single"], fb)
        self.assertEqual(got["create"], [fb, fa, fa])
        self.assertEqual(got["method"], [fb, None, None, None])

    def test_an_install_made_by_an_older_script_reads_outdated_and_update_brings_the_restore_fix_in(self):
        mod = load_module()
        ext = self.make(V327, name="older")
        with contextlib.redirect_stdout(io.StringIO()):
            mod.PIECES = tuple(p for p in mod.PIECES if p[0] in ("cwd", "width", "pie", "pietip", "pill", "rolecolour", "run"))
            mod.apply(ext)
        orig = self.js(ext)
        self.assertNotIn("restore", self.marker(ext))
        self.assertNotIn(b"cbFolderOf", orig)
        self.reads_outdated_then_updates(ext, "the restore fix is not in")
        self.assertEqual(self.js(ext).count(b"cbFolderOf(cbrS)"), 1)
        self.assertTrue(self.marker(ext)["restore"])
        self.reads_patched(ext)
        self.run_script(ext, "--undo")
        self.assertEqual(self.js(ext), build(V327))

    def test_a_restore_fix_that_cannot_go_in_does_not_make_an_up_to_date_install_outdated(self):
        raw = build(V327).replace(b"c.setupPanel(w,x,void 0,k);", b"c.setupPanel(w,x,void 0,k,1);")
        ext, marker = self.applied(raw, name="stay")
        self.assertFalse(marker["restore"])
        self.run_script(ext)
        self.assertEqual((self.rc, self.out.splitlines()[0]), (0, "patched 2.1.328"))


# Runs the patched stand-in of the webview script under fakes: the composer's pie component, the ring and the bar that passes the window.
WEB_RUNNER = r"""
const vm = require('vm'), fs = require('fs')
const [file, sv, pc] = process.argv.slice(1)
const m = (t, p) => ({ t, p }), k = (t, p) => ({ t, p })
const stock = (w, o) => w - Math.min(o, 20000) - 13000
const ctx = vm.createContext({ m, k, B: () => [true, () => {}], VA: 'VA', lv: { host: 'h' }, TAe: {}, BFt: 'BFt', ia: { usageButtonV2: 'u' }, a: 'compact', PBn: () => 50, tFt: stock, _Bt: stock })
vm.runInContext(fs.readFileSync(file, 'utf8') + ';globalThis.F = { sv: ' + sv + ', pc: ' + pc + ', Bar }', ctx)
const props = (used, w, o = 20000) => ctx.F.Bar({ usageData: { value: { totalTokens: used, contextWindow: w, maxOutputTokens: o } } }, 50).p.children[1].p
const used = (u, w) => { const r = ctx.F.pc(props(u, w)); return r && r.p.percentageUsed }
const ring = (x) => ctx.F.sv({ percentage: x, className: 'c' }).p.children.map((c) => c && { r: c.p.r, d: c.p.strokeDasharray, s: c.p.stroke })
const hover = (u, w) => { const r = ctx.F.pc(props(u, w)); return r && r.t(r.p).p.children[1].p }
const arc = () => ctx.F.sv({ percentage: 50, className: 'c' }).p.children.map((c) => [c.t, c.p.stroke, c.p.strokeWidth])
const fresh = arc(), colour = [0, 199999, 200000, 299999, 300000, 399999, 400000, 2000000, undefined, NaN, '250000', -1].map((u) => (ctx.F.pc(props(u, 1000000)), arc()))
const sized = ctx.F.sv({ percentage: 50, className: 'c' }).p
console.log(JSON.stringify({ fresh, colour, window: [props(1, 1000000).contextWindow, props(1, 400000).contextWindow, props(1, 1000000, 8000).contextWindow], used: [used(1000, 1000000), used(483500, 1000000), used(1000000, 1000000)],
  ring: [ring(0), ring(50), ring(150), ring(NaN), ring(undefined)], size: [sized.width, sized.height, sized.viewBox],
  hover: [hover(126430, 233000), hover(0, 233000), hover(500, 233000), hover(499, 233000), hover(250000, 233000), hover(1, 33000), hover(undefined, 233000), hover(126430, 1000000), hover(0, 0)] }))
"""
CIRC = 2 * 3.141592653589793 * 7.25
# What an older script that had no pie amounts to: anchors that match nothing, so the piece is left out.
NO_PIE = (("pie component", rb"no such code", lambda m: b""),)
# An older script that had no webview piece (no pie, pill, run button or auth banner), so the webview script is left as it was shipped.
NO_WEB = dict(PIE_ANCHORS=NO_PIE, PILL_ANCHOR=rb"no such code", RUN_CODE_ANCHOR=rb"no such code", AUTH_WARNING_ANCHOR=rb"no such code")


class Pie(Case):
    """The context pie: one optional piece that edits webview/index.js (kept as webview/index.js.callboard-orig) and puts its style block into the page."""

    WEBJS = os.path.join("webview", "index.js")
    BAK = os.path.join("webview", "index.js.callboard-orig")

    def shown(self, ext, names=JS330):
        p = subprocess.run(["node", "-e", WEB_RUNNER, os.path.join(ext, self.WEBJS), names["sv"], names["pc"]], capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)

    def test_the_patch_edits_each_place_once_keeps_the_shipped_script_and_undo_puts_it_back(self):
        for names in (JS330, JSB):
            web = dict(WEB, **{"index.js": PIE_JS.format(**names)})
            ext = self.make(V327, name="pie" + names["pc"], web=web)
            orig = slurp(os.path.join(ext, self.WEBJS))
            self.run_script(ext, "--apply")
            self.assertEqual((self.rc, self.out.count("warning")), (0, 0), self.out)
            self.assertIn("Changed: extension.js and webview/index.js (backups: extension.js.callboard-orig and webview/index.js.callboard-orig, marker: callboard-cwd-patch.json", self.out)
            new, marker = slurp(os.path.join(ext, self.WEBJS)), self.marker(ext)
            self.assertEqual(slurp(os.path.join(ext, self.BAK)), orig)
            self.assertEqual((marker["pie"], marker["web_original_sha256"], marker["web_patched_sha256"]), (True, hashlib.sha256(orig).hexdigest(), hashlib.sha256(new).hexdigest()))
            self.assertEqual((new.count(b"var cbpU;"), new.count(b"<circle"), new.count(b'"circle"')), (1, 0, 2))
            self.assertNotIn(b"r<=n", new)
            self.assertNotIn(b'"path"', new)
            self.assertEqual((new.count(b'width:"22",height:"22"'), new.count(b'"20"'), new.count(b"cbpTip"), new.count(b"of context remaining")), (1, 0, 3, 0))
            self.assertEqual(sorted(os.listdir(ext)), sorted(STOCK + ["callboard-cwd-patch.json", "extension.js.callboard-orig"]))
            self.reads_patched(ext)
            self.run_script(ext, "--undo")
            self.assertEqual((self.rc, slurp(os.path.join(ext, self.WEBJS))), (0, orig))
            self.assertEqual((sorted(os.listdir(ext)), sorted(os.listdir(os.path.join(ext, "webview")))), (STOCK, ["index.css", "index.js"]))

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_pie_always_shows_against_the_bars_limit_and_the_ring_is_continuous(self):
        for names in (JS330, JSB):
            web = dict(WEB, **{"index.js": PIE_JS.format(**names)})
            ext = self.make(V327, name="run" + names["pc"], web=web)
            self.run_script(ext, "--apply")
            got = self.shown(ext, names)
            self.assertEqual(got["window"], [967000, 367000, 967000 + 12000], "the bar's own limit, unchanged")
            self.assertEqual(got["used"], [1000 / 967000 * 100, 50, 100], "shown from the first token, against the bar's limit, never past full")
            track, ring = got["ring"][1]
            self.assertEqual((track["r"], ring["r"], track.get("d")), ("7.25", "7.25", None))
            self.assertAlmostEqual(float(ring["d"].split()[0]), CIRC / 2, places=6)
            self.assertEqual(got["ring"][0][1], False, "no arc at zero")
            self.assertAlmostEqual(float(got["ring"][2][1]["d"].split()[0]), CIRC, places=6)
            self.assertEqual(got["ring"][3][1], False)
            self.assertEqual(got["ring"][4][1], False)
            track, stock = ["circle", "currentColor", "2.25"], "var(--app-claude-clay-button-orange)"
            band = lambda name: "var(--vscode-charts-%s)" % name
            want = [band("green,#89d185")] * 2 + [band("blue,#3794ff")] * 2 + [band("yellow,#cca700")] * 2 + [band("red,#f14c4c")] * 2 + [stock] * 4
            self.assertEqual(got["colour"], [[track, ["circle", c, "2.25"]] for c in want],
                             "green below 200k, blue from 200k, amber from 300k, red from 400k, whatever the level; the stock colour when the amount is no number; the same two nodes each time")
            self.assertEqual(got["fresh"], [track, ["circle", stock, "2.25"]], "before the pie component ran, the stock colour")

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_ring_is_22px_and_the_hover_has_a_title_and_used_over_limit_in_k_with_the_percent(self):
        for names in (JS330, JSB):
            web = dict(WEB, **{"index.js": PIE_JS.format(**names)})
            ext = self.make(V327, name="hov" + names["pc"], web=web)
            self.run_script(ext, "--apply")
            got = self.shown(ext, names)
            self.assertEqual(got["size"], ["22", "22", "0 0 20 20"], "the drawing keeps its 20 box, so the stroke scales")
            self.assertEqual([h and h.get("hint") for h in got["hover"]],
                             ["126k / 200k used · 63%", "0k / 200k used · 0%", "1k / 200k used · 0%", "0k / 200k used · 0%", "250k / 200k used · 100%", None, "0k / 200k used · 0%",
                              "126k / 967k used · 13%", None], "whole k, the percent of the limit rounded and never past 100; used past the limit shows as it is; no limit draws nothing")
            self.assertEqual(got["hover"][8].keys(), {"text"}, "before the first usage data (a limit below 0) the bold title stands alone, with no hint line")
            self.assertTrue(all(h is None or h["text"] == {"t": "b", "p": {"style": {"fontWeight": 600}, "children": "Context"}} for h in got["hover"]), "a bold title line")

    def test_a_missing_tooltip_anchor_leaves_the_stock_hover_and_keeps_the_ring(self):
        js = WEB["index.js"]
        cases = {
            "amounts": (js.replace("percentageUsed:r,onCompact:i", "percentage:r,onCompact:i", 1), "pie tooltip amounts (no match)"),
            "text": (js.replace("of context remaining", "of context left", 1), "pie tooltip text (no match)"),
            "second hint": (js.replace('hint:"Click to compact now."', 'hint:i?"Click to compact now.":"Press Space to compact."', 1), "pie tooltip text (no match)"),
            "doubled": (js + js[js.index("function jzn"):js.index("function Bar")], "pie tooltip text (2 matches)"),
        }
        for label, (bad, why) in cases.items():
            ext = self.make(V327, name="tip" + label, web=dict(WEB, **{"index.js": bad}))
            self.run_script(ext, "--apply")
            self.assertEqual((self.rc, self.out.count("warning")), (0, 1), self.out)
            self.assertIn("warning: the pie tooltip is not in (%s)" % why, self.out, label)
            new = slurp(os.path.join(ext, self.WEBJS))
            self.assertEqual((self.marker(ext)["pie"], self.marker(ext)["pietip"], new.count(b'width:"22",height:"22"'), new.count(b"cbpTip"), new.count(b"var cbpU;"), new.count(b"Click to compact now.")),
                             (True, False, 1, 0, 1, 1 if label != "doubled" else 2), label)
            self.run_script(ext)
            self.assertEqual((self.rc, self.out), (0, "patched 2.1.328\nwarning: the pie tooltip is not in this patch.\n"), label)

    def test_the_tooltip_needs_the_pie(self):
        ext = self.make(V327, name="tipnopie", web=dict(WEB, **{"index.js": WEB["index.js"].replace('strokeOpacity:"0.15"', 'strokeOpacity:"0.2"', 1)}))
        self.run_script(ext, "--apply")
        self.assertIn("warning: the pie tooltip is not in (it needs the context pie)", self.out)
        self.assertEqual((self.marker(ext)["pie"], self.marker(ext)["pietip"]), (False, False))
        self.assertNotIn(b"cbpTip", slurp(os.path.join(ext, self.WEBJS)))

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_shapes_of_2_1_332_take_the_pie_the_tooltip_and_the_pill(self):
        """The pie component passes one more prop, the tooltip keeps a focus state and picks its hint by it, the model list takes a busy prop."""
        js = WEB["index.js"]
        for old, new in (
            ("onCompact:i,buttonClassName:o}){let r=", "onCompact:i,onShowContextUsage:s,buttonClassName:o}){let r="),
            ("percentageUsed:r,onCompact:i,buttonClassName:o})", "percentageUsed:r,onCompact:i,...void 0,buttonClassName:o})"),
            ("onCompact:t,buttonClassName:n}){let[i,o]=B(!1),r=100-e;", "onCompact:t,onShowContextUsage:s,buttonClassName:n}){let[i,o]=B(!1),[a,c]=B(!1),r=100-e;"),
            ("}),i&&m(VA,{text:", "}),(i||a)&&m(VA,{text:"),
            ('hint:"Click to compact now."}', 'hint:i?"Click to compact now.":"Press Enter to compact now.",...void 0}'),
            ("onClose:p.onClose,availableModels", "onClose:p.onClose,busy:e.busy.value||Uy(q)>0,availableModels"),
        ):
            self.assertEqual(js.count(old), 1, old)
            js = js.replace(old, new)
        ext = self.make(V327, name="v332", web=dict(WEB, **{"index.js": js}))
        self.run_script(ext, "--apply")
        self.assertEqual((self.rc, self.out.count("warning")), (0, 0), self.out)
        self.assertEqual({k for k, v in self.marker(ext).items() if v is False}, set())
        new = slurp(os.path.join(ext, self.WEBJS))
        self.assertEqual((new.count(b"Press Enter"), new.count(b"Click to compact"), new.count(b'"span"')), (0, 0, 2))
        self.assertTrue(parses(new))
        self.assertEqual(self.shown(ext)["hover"][0]["hint"], "126k / 200k used · 63%")

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_shapes_of_2_1_345_take_the_pie_and_the_tooltip(self):
        """The pie component and the tooltip take an auto-compact prop before onCompact, the text says "until auto-compact" only while it is on, and the hint is
        overridden by a "see usage or compact" one when the usage dialog opens."""
        js = WEB["index.js"]
        for old, new in (
            ("threshold:n,onCompact:i,buttonClassName:o}){let r=", "threshold:n,isAutoCompactOff:j,onCompact:i,onShowContextUsage:s,buttonClassName:o}){let r="),
            ("percentageUsed:r,onCompact:i,buttonClassName:o})", "percentageUsed:r,isAutoCompactOff:j,onCompact:i,...{onShowContextUsage:s},buttonClassName:o})"),
            ("percentageUsed:e,onCompact:t,buttonClassName:n}){let[i,o]=B(!1),r=100-e;", "percentageUsed:e,isAutoCompactOff:j,onCompact:t,onShowContextUsage:s,buttonClassName:n}){let[i,o]=B(!1),[a,c]=B(!1),r=100-e;"),
            ("}),i&&m(VA,{text:", "}),(i||a)&&m(VA,{text:"),
            ("% of context remaining until auto-compact.`", '% of context remaining${j?"":" until auto-compact"}.`'),
            ('hint:"Click to compact now."}', 'hint:i?"Click to compact now.":"Press Enter to compact now.",...s?{hint:i?"Click to see usage or compact.":"Press Enter to see usage or compact."}:void 0}'),
        ):
            self.assertEqual(js.count(old), 1, old)
            js = js.replace(old, new)
        ext = self.make(V327, name="v345", web=dict(WEB, **{"index.js": js}))
        self.run_script(ext, "--apply")
        self.assertEqual((self.rc, self.out.count("warning")), (0, 0), self.out)
        self.assertEqual((self.marker(ext)["pie"], self.marker(ext)["pietip"]), (True, True))
        new = slurp(os.path.join(ext, self.WEBJS))
        self.assertEqual((new.count(b"see usage or compact"), new.count(b"Press Enter"), new.count(b"of context remaining"), new.count(b"cbpTip")), (0, 0, 0, 3))
        self.assertTrue(parses(new))
        self.assertEqual(self.shown(ext)["hover"][0]["hint"], "126k / 200k used · 63%")

    def test_the_shapes_of_2_1_334_take_the_pill_and_the_run_button(self):
        """The footer puts a stage-gated element between the model pill and the list; the code block takes a parts prop whose source ref wins, spreads props and puts its tools before Copy."""
        js = WEB["index.js"]
        for old, new in (
            ("_!==2&&m(fAe,{...Ft}),m($Ft,", "_!==2&&m(fAe,{...Ft}),Lk()?pt:_!==2&&pt,m($Ft,"),
            ("function F8n({children:e}){let t=Ref(null);return", "function F8n({children:e,parts:s}){let u=Ref(null),t=s?.sourceRef??u;return"),
            ("codeBlockWrapper,children:[", "codeBlockWrapper,...Hd&&Lk()?Hd.codeHead(e):void 0,...s?.box,children:[s?.tools,"),
        ):
            self.assertEqual(js.count(old), 1, old)
            js = js.replace(old, new)
        ext = self.make(V327, name="v334", web=dict(WEB, **{"index.js": js}))
        self.run_script(ext, "--apply")
        self.assertEqual((self.rc, self.out.count("warning")), (0, 0), self.out)
        marker = self.marker(ext)
        self.assertEqual((marker["pill"], marker["run"]), (True, True))
        new = slurp(os.path.join(ext, self.WEBJS))
        self.assertEqual((new.count(b'"span"'), new.count(b'className:"cbRun "')), (2, 1))
        self.assertIn(b"_!==2&&m(fAe,{...Ft}),typeof e.cwd?.value", new, "the role pill right after the model pill")
        self.assertIn(b"children:[s?.tools,m(\"button\",{className:\"cbRun \"", new, "the button after the tools, before Copy")
        self.assertIn(b"(t.current)},children:", new, "the button reads the ref the block renders into, the source ref when one is passed")
        self.assertTrue(parses(new))

    def test_an_anchor_that_misses_or_doubles_costs_only_the_pie(self):
        mod = load_module()
        js = WEB["index.js"]
        cases = {
            "pie component": js.replace("||r<=n)return null;", ")return null;", 1),
            "drawing": js.replace('strokeOpacity:"0.15"', 'strokeOpacity:"0.2"', 1),
            "doubled": js + js[js.index("function jBt"):js.index("function Bar")],
        }
        for label, bad in cases.items():
            ext = self.make(V327, name="miss" + label.replace(" ", ""), web=dict(WEB, **{"index.js": bad}))
            before = snap(ext)
            self.run_script(ext)
            self.assertEqual((self.rc, self.out.splitlines()[0]), (0, "unpatched-patchable 2.1.328"), label)
            self.assertIn("warning: the context pie would be left out (pie anchor ", self.out, label)
            self.assertEqual(snap(ext), before, label)
            self.run_script(ext, "--apply")
            self.assertEqual((self.rc, self.out.splitlines()[0]), (0, "patched 2.1.328"), label)
            self.assertIn("warning: the context pie is not in (pie anchor ", self.out, label)
            self.assertEqual(slurp(os.path.join(ext, self.WEBJS)), mod_pill(bad, run=True), "only the pill and the run button: " + label)
            self.assertEqual(slurp(os.path.join(ext, self.BAK)), bad.encode(), label)
            marker = self.marker(ext)
            self.assertEqual((marker["pie"], marker["pill"], marker["width"], marker["restore"]), (False, True, True, True), label)
            self.assertNotIn(b"callboard-pie", self.js(ext), label)
            self.run_script(ext)
            self.assertEqual((self.rc, self.out.splitlines()[0]), (0, "patched 2.1.328"), label)
            self.assertIn("warning: the context pie is not in this patch.", self.out, label)
            self.run_script(ext, "--undo")
            self.assertEqual((self.rc, sorted(os.listdir(ext))), (0, STOCK), label)
        self.assertEqual(len(mod.PIE_ANCHORS), 2)

    def test_a_pie_with_a_fixed_threshold_leaves_the_pie_out_and_names_the_anchor(self):
        # A pie component whose threshold is fixed at 50 and not passed as a prop; the pie anchors must not match it.
        fixed = PIE_JS.replace(
            "threshold:n,onCompact:i,buttonClassName:o}}){{let r=t>0?Math.min(e/t*100,100):0;if(t===0||r<=n)return null;",
            "onCompact:i,buttonClassName:o}}){{let r=t>0?Math.min(e/t*100,100):0;if(t===0)return null;if(r>=50)return null;",
        ).replace(",threshold:t,onCompact:a", ",onCompact:a")
        self.assertEqual((PIE_JS.count("threshold:"), fixed.count("threshold:"), fixed.count("r>=50")), (2, 0, 1))
        ext = self.make(V327, name="before330", web=dict(WEB, **{"index.js": fixed.format(**JS330)}))
        self.run_script(ext)
        self.assertEqual((self.rc, self.out.splitlines()[0]), (0, "unpatched-patchable 2.1.328"))
        self.assertIn("warning: the context pie would be left out (pie anchor pie component (no match))", self.out)

    def test_the_pie_is_left_out_whole_when_the_page_builder_cannot_take_its_block(self):
        raw = build(V327, "")
        ext = self.make(V327, name="nofont", raw=raw)
        self.run_script(ext, "--apply")
        self.assertIn("the context pie is not in (font tag anchor (", self.out)
        self.assertEqual(slurp(os.path.join(ext, self.WEBJS)), mod_pill(WEB["index.js"]), "the pill needs no page block")

    def test_an_install_from_before_the_pie_reads_outdated_and_update_brings_it_in(self):
        ext = self.make(V327, name="old")
        orig_js = slurp(os.path.join(ext, self.WEBJS))
        self.older(ext, **NO_WEB)
        self.assertEqual(slurp(os.path.join(ext, self.WEBJS)), orig_js)
        self.reads_outdated_then_updates(ext, "the context pie is not in")
        self.assertIn("Changed: extension.js, webview/index.js and callboard-cwd-patch.json, rebuilt from the backups extension.js.callboard-orig and webview/index.js.callboard-orig", self.out)
        self.assertEqual((slurp(os.path.join(ext, self.BAK)), self.marker(ext)["pie"]), (orig_js, True))
        self.assertNotEqual(slurp(os.path.join(ext, self.WEBJS)), orig_js)
        self.reads_patched(ext)
        self.run_script(ext, "--update")
        self.assertEqual(self.out, "already patched 2.1.328\n")
        self.run_script(ext, "--undo")
        self.assertEqual((slurp(os.path.join(ext, self.WEBJS)), sorted(os.listdir(os.path.join(ext, "webview")))), (orig_js, ["index.css", "index.js"]))

    def test_an_install_made_with_the_earlier_pie_reads_outdated_and_update_rebuilds_it(self):
        old = load_module()
        size = lambda rep: lambda m: rep(m).replace(b'width:"22",height:"22"', b'width:"20",height:"20"')
        earlier = tuple((n, p, size(r) if n == "pie drawing" else r) for n, p, r in old.PIE_ANCHORS)
        ext = self.make(V327, name="earlier")
        orig_js = slurp(os.path.join(ext, self.WEBJS))
        self.older(ext, PIE_ANCHORS=earlier, PIE_TIP_ANCHORS=())
        before = slurp(os.path.join(ext, self.WEBJS))
        self.assertEqual((before.count(b'width:"20"'), before.count(b"cbpTip")), (1, 0))
        self.reads_outdated_then_updates(ext, "the patch code differs from this script's")
        new = slurp(os.path.join(ext, self.WEBJS))
        self.assertEqual((new.count(b'width:"22"'), new.count(b'"20"'), new.count(b"cbpTip"), slurp(os.path.join(ext, self.BAK))), (1, 0, 3, orig_js))
        self.reads_patched(ext)
        self.run_script(ext, "--undo")
        self.assertEqual(slurp(os.path.join(ext, self.WEBJS)), orig_js)

    def test_update_follows_the_pie_out_when_the_script_can_no_longer_build_it(self):
        mod = load_module()
        ext = self.make(V327, name="out")
        orig_js = slurp(os.path.join(ext, self.WEBJS))
        self.run_script(ext, "--apply")
        vars(mod).update(NO_WEB)
        self.assertEqual(mod.state(ext)[:2], ("outdated", "2.1.328"))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(mod.update(ext), 0)
        self.assertIn("Changed: extension.js, webview/index.js (back to the shipped script) and callboard-cwd-patch.json, rebuilt from the backup extension.js.callboard-orig (not touched)", out.getvalue())
        self.assertEqual(slurp(os.path.join(ext, self.WEBJS)), orig_js)
        self.assertEqual((self.marker(ext)["pie"], "web_patched_sha256" in self.marker(ext), os.path.exists(os.path.join(ext, self.BAK))), (False, False, False))
        self.assertEqual(mod.state(ext)[0], "patched")

    def test_a_failed_update_puts_the_webview_script_back_too(self):
        mod = load_module()
        for failing in ("index.js", "extension.js", "callboard-cwd-patch.json"):
            ext = self.make(V327, name="uf-" + failing)
            self.older(ext, **NO_WEB)
            before = snap(ext)
            mod = load_module()
            real = mod.put

            def put(path, content, mode, failing=failing, real=real):
                if os.path.basename(path) == failing:
                    raise OSError(28, "No space left on device")
                real(path, content, mode)

            mod.put = put
            with self.assertRaises(SystemExit) as cm:
                mod.update(ext)
            self.assertEqual(cm.exception.code, 1, failing)
            self.assertEqual(snap(ext), before, failing)

    def test_an_update_that_died_after_the_pie_went_in_leaves_leftovers_that_undo_clears(self):
        for name, web_in in (("linked", False), ("webin", True)):
            ext = self.make(V327, name="die-" + name)
            orig_main, orig_js = self.js(ext), slurp(os.path.join(ext, self.WEBJS))
            self.older(ext, **NO_WEB)
            mod = load_module()
            if web_in:
                mod.set_web(ext, orig_js, mod.patched(orig_main, mod.webview(ext))[2])
                self.assertNotEqual(slurp(os.path.join(ext, self.WEBJS)), orig_js)
            else:
                os.link(os.path.join(ext, self.WEBJS), os.path.join(ext, self.BAK))
            self.assertEqual(self.marker(ext).get("web_original_sha256"), None)
            self.run_script(ext)
            self.assertEqual((self.rc, self.out.splitlines()[0].split(":")[0]), (1, "leftovers 2.1.328"), name)
            for flag in ("--apply", "--update"):
                self.assertUnchanged(ext, flag)
                self.assertEqual(self.rc, 1, name)
                self.assertIn("run --undo first", self.err, name)
            self.run_script(ext, "--undo")
            self.assertEqual((self.rc, self.js(ext), slurp(os.path.join(ext, self.WEBJS)), sorted(os.listdir(ext))), (0, orig_main, orig_js, STOCK), name)
            self.assertEqual(sorted(os.listdir(os.path.join(ext, "webview"))), ["index.css", "index.js"], name)

    def test_a_failed_update_that_takes_the_pie_out_puts_it_back(self):
        ext = self.make(V327, name="out-fail")
        self.run_script(ext, "--apply")
        before = snap(ext)
        mod = load_module()
        vars(mod).update(NO_WEB)
        real = mod.put

        def put(path, content, mode):
            if os.path.basename(path) == "extension.js":
                raise OSError(28, "No space left on device")
            real(path, content, mode)

        mod.put = put
        with self.assertRaises(SystemExit) as cm:
            mod.update(ext)
        self.assertEqual((cm.exception.code, snap(ext)), (1, before))

    def test_undo_still_refuses_an_unrecorded_webview_backup_when_the_script_is_neither_it_nor_the_pie_of_it(self):
        ext = self.make(V327, name="die-odd")
        self.older(ext, **NO_WEB)
        os.link(os.path.join(ext, self.WEBJS), os.path.join(ext, self.BAK))
        os.unlink(os.path.join(ext, self.WEBJS))
        with open(os.path.join(ext, self.WEBJS), "w") as f:
            f.write("something else")
        self.assertUnchanged(ext, "--undo")
        self.assertEqual(self.rc, 1)
        self.assertIn("index.js.callboard-orig does not match the marker's recorded original", self.err)

    def test_an_update_whose_writes_and_webview_rollback_all_fail_still_puts_both_files_back(self):
        ext = self.make(V327, name="rb")
        self.older(ext, **NO_WEB)
        before = snap(ext)
        mod = load_module()
        real, puts = mod.put, []

        def put(path, content, mode):
            if os.path.basename(path) == "index.js" and not puts:
                puts.append(path)
                return real(path, content, mode)
            if os.path.basename(path) in ("index.js", "extension.js"):
                raise OSError(28, "No space left on device")
            real(path, content, mode)

        mod.put = put
        with self.assertRaises(SystemExit) as cm:
            mod.update(ext)
        self.assertEqual((cm.exception.code, len(puts), snap(ext)), (1, 1, before))

    def test_an_update_that_cannot_put_the_earlier_pie_back_refuses_naming_undo_and_undo_restores_both(self):
        ext = self.make(V327, name="stuck")
        orig_main, orig_js = self.js(ext), slurp(os.path.join(ext, self.WEBJS))
        mod = load_module()
        first = mod.PIE_ANCHORS[0]
        old = ((first[0], first[1], lambda m: b"/*old*/" + first[2](m)),) + mod.PIE_ANCHORS[1:]
        self.older(ext, PIE_ANCHORS=old)
        self.assertEqual(mod.state(ext)[:2], ("outdated", "2.1.328"))
        real, puts = mod.put, []

        def put(path, content, mode):
            if os.path.basename(path) == "index.js" and not puts:
                puts.append(path)
                return real(path, content, mode)
            if os.path.basename(path) in ("index.js", "extension.js"):
                raise OSError(28, "No space left on device")
            real(path, content, mode)

        mod.put = put
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as cm:
            mod.update(ext)
        self.assertEqual((cm.exception.code, len(puts)), (1, 1))
        self.assertIn("run --undo", err.getvalue())
        self.assertEqual((mod.state(ext)[0], os.path.exists(os.path.join(ext, "extension.js.callboard-prev"))), ("leftovers", False))
        self.run_script(ext, "--undo")
        self.assertEqual((self.rc, self.js(ext), slurp(os.path.join(ext, self.WEBJS)), sorted(os.listdir(ext))), (0, orig_main, orig_js, STOCK))

    def test_a_webview_script_that_is_not_the_one_patched_reads_as_leftovers_and_undo_recovers(self):
        ext = self.make(V327, name="lo")
        orig_js = slurp(os.path.join(ext, self.WEBJS))
        self.run_script(ext, "--apply")
        with open(os.path.join(ext, self.WEBJS), "w") as f:
            f.write("something else")
        self.run_script(ext)
        self.assertEqual((self.rc, self.out.splitlines()[0]), (1, "leftovers 2.1.328: callboard-cwd-patch.json, extension.js.callboard-orig, webview/index.js.callboard-orig"))
        self.assertUnchanged(ext, "--apply")
        self.assertEqual(self.rc, 1)
        self.run_script(ext, "--undo")
        self.assertEqual((self.rc, slurp(os.path.join(ext, self.WEBJS)), sorted(os.listdir(ext))), (0, orig_js, STOCK))

    def test_undo_refuses_when_the_webview_backup_is_gone_and_leaves_both_files_alone(self):
        ext = self.make(V327, name="gone")
        self.run_script(ext, "--apply")
        os.unlink(os.path.join(ext, self.BAK))
        self.assertUnchanged(ext, "--undo")
        self.assertEqual(self.rc, 1)
        self.assertIn("the backup of webview/index.js is gone", self.err)

    def test_a_corrupt_webview_backup_reads_outdated_and_update_refuses_it(self):
        ext = self.make(V327, name="corrupt")
        self.run_script(ext, "--apply")
        with open(os.path.join(ext, self.BAK), "w") as f:
            f.write("truncated")
        self.run_script(ext)
        self.assertEqual((self.rc, self.out.splitlines()[0]), (1, "outdated 2.1.328: webview/index.js.callboard-orig does not match the marker's recorded original"))
        self.assertIn("--update refuses this one: run --undo, or reinstall the extension.", self.out)
        self.assertNotIn("Run --update", self.out)
        self.assertUnchanged(ext, "--update")
        self.assertEqual(self.rc, 1)
        self.assertIn("nothing was changed", self.err)

    def test_a_linked_webview_folder_leaves_the_pie_out(self):
        ext = self.make(V327, name="lw")
        shutil.move(os.path.join(ext, "webview"), os.path.join(self.t, "real-webview"))
        os.symlink(os.path.join(self.t, "real-webview"), os.path.join(ext, "webview"))
        self.run_script(ext, "--apply")
        self.assertEqual(self.rc, 0)
        self.assertIn("the context pie is not in (", self.out)
        self.assertEqual(slurp(os.path.join(self.t, "real-webview", "index.js")), WEB["index.js"].encode())

    def test_undo_refuses_a_webview_backup_that_is_not_the_recorded_original(self):
        ext = self.make(V327, name="bad")
        self.run_script(ext, "--apply")
        with open(os.path.join(ext, self.BAK), "w") as f:
            f.write("not the original")
        self.assertUnchanged(ext, "--undo")
        self.assertEqual(self.rc, 1)
        self.assertIn("index.js.callboard-orig does not match the marker's recorded original", self.err)


# Runs the patched stand-in of the footer under fakes, as React would drive it: renders (each builds new props, so a new ref function), a commit that calls the
# ref with the one element, and a request that answers from the connection. The element counts every write to it.
PILL_RUNNER = r"""
const vm = require('vm'), fs = require('fs')
const [file] = process.argv.slice(1)
const m = (t, p) => ({ t, p }), k = (t, p) => ({ t, p })
const tick = () => new Promise((r) => setTimeout(r, 5))
const el = () => {
  const w = { n: 0, log: [] }
  const e = { w, style: { _d: 'none', get display() { return this._d }, set display(v) { w.n++; w.log.push('display=' + v); this._d = v } }, firstChild: null,
    append(t) { w.n++; w.log.push('append ' + t); this.firstChild = { _d: t, get data() { return this._d }, set data(v) { w.n++; w.log.push('data=' + v); this._d = v } } } }
  return e
}
const world = (reply) => {
  const requests = []
  const ctx = vm.createContext({ m, k, BFt: 'BFt', fAe: 'M', Rr: 'M', $Ft: 'L' })
  vm.runInContext(fs.readFileSync(file, 'utf8') + ';globalThis.Foot = Foot', ctx)
  const session = (cwd, stage) => ({ stage, cwd: { value: cwd }, drawnClaudeConfig: { value: { models: [] } },
    getConnection: () => reply === 'throws' ? (() => { throw new Error('no connection') })() : reply === 'none' ? undefined : reply === 'down' ? Promise.reject(new Error('down')) : Promise.resolve({ sendRequest: async (req) => { requests.push(req); return typeof reply === 'function' ? reply(req) : reply } }) })
  const render = (cwd, stage = 0) => { const c = ctx.Foot(session(cwd, stage)).p.children; return { c, span: c.filter((x) => x && x.t === 'span').pop() } }
  return { requests, render }
}
const shape = (c) => c.map((x) => x && (x.t === 'span' ? (x.p.onClick ? 'pill' : 'role') : x.t))
;(async () => {
  const out = {}
  // The footer renders again on every reset of its fit stage: six renders of one folder at stages 0,1,2,0,1,2 ask once and write once.
  { const w = world({ name: 'proj', folders: 2 }), e = el(), shapes = [], sizes = []
    for (const [i, st] of [0, 1, 2, 0, 1, 2].entries()) {
      const r = w.render('/a/proj', st); shapes.push(shape(r.c)); sizes.push(r.c.length)
      r.span.p.ref(null); r.span.p.ref(e)
      if (i === 1) await tick()
    }
    await tick()
    out.loop = { requests: w.requests, writes: e.w.log, text: e.firstChild.data, display: e.style.display, keys: Object.keys(w.render('/a/proj').span.p).sort(), shapes, sizes }
    const before = e.w.n; for (let i = 0; i < 5; i++) w.render('/a/proj', i % 3).span.p.ref(e); await tick()
    out.loop.writesAfter = e.w.n - before; out.loop.requestsAfter = w.requests.length
    out.loop.second = await (async () => { const e2 = el(); w.render('/a/proj').span.p.ref(e2); return { log: e2.w.log, requests: w.requests.length } })()
  }
  // A window with one folder keeps the span, hidden.
  { const w = world({ name: 'proj', folders: 1 }), e = el(); w.render('/a/proj').span.p.ref(e); await tick()
    out.single = { log: e.w.log, display: e.style.display, text: e.firstChild.data, n: w.render('/a/proj').c.length } }
  // A click asks for a rename and shows the answer once; an answer with the same name writes nothing; an answer with no name changes nothing.
  { let name = 'Mine'
    const w = world((req) => ({ name: req.rename ? name : 'proj', folders: 2 })), e = el(); const r = w.render('/a/proj'); r.span.p.ref(e); await tick()
    const log = [...e.w.log]; r.span.p.onClick(); await tick()
    const afterFirst = [...e.w.log]; r.span.p.onClick(); await tick()
    const same = e.w.log.length; name = ''; r.span.p.onClick(); await tick()
    out.click = { requests: w.requests, first: log, after: afterFirst, sameWrites: same - afterFirst.length, emptyWrites: e.w.log.length - same, text: e.firstChild.data,
      cached: (() => { const e3 = el(); w.render('/a/proj').span.p.ref(e3); return e3.w.log })() } }
  // A failed request, a getConnection that throws or gives no connection, a bad answer, a folder that is not a string: hidden, nothing thrown, a click too.
  for (const reply of ['down', 'throws', 'none', null, { name: 7, folders: 'x' }]) {
    const w = world(reply), e = el(), r = w.render('/a/proj'); r.span.p.ref(e); r.span.p.onClick(); await tick()
    ;(out.bad ??= []).push({ log: e.w.log, display: e.style.display, n: w.requests.length })
  }
  { let calls = 0
    const w = world(() => (++calls <= 1 ? null : { name: 'proj', folders: 2 })), e = el()
    for (let i = 0; i < 4; i++) { w.render('/a/proj').span.p.ref(e); await tick() }
    const s = world(null), e2 = el()
    for (let i = 0; i < 8; i++) { s.render('/a/proj').span.p.ref(e2); await tick() }
    out.retry = { requests: w.requests.length, log: e.w.log, stuck: s.requests.length, stuckLog: e2.w.log } }
  { const w = world({ name: 'x', folders: 2 })
    out.nocwd = [w.render('').span === undefined, w.render(undefined).span === undefined, w.render(5).span === undefined, w.render('/').span !== undefined] }
  console.log(JSON.stringify(out))
})()
"""


# Runs the patched stand-in extension's request switch under a fake vscode and real files below a root: the handler of the folder pill.
HANDLER_RUNNER = r"""
const vm = require('vm'), fs = require('fs'), path = require('path')
const [file, root] = process.argv.slice(1)
const R = (...p) => path.join(root, ...p)
const st = { folders: [R('a'), R('b')], input: undefined, boxes: [], warned: 0 }
const fake = { workspace: { get workspaceFolders() { return st.folders.map((f) => ({ name: path.basename(f), uri: { fsPath: f } })) } }, commands: { registerCommand: () => ({}) },
  window: { showInputBox: async (o) => { st.boxes.push(o); return st.input }, showWarningMessage: () => { st.warned++ } } }
const ctx = vm.createContext({ x: [], Wp: () => {}, F: () => ({ target: 'panel', focusInput: 1 }), c: {}, kS: async () => {}, rl: async () => {}, $e: fake, Pe: fake, Buffer,
  require: (m) => (m === 'vscode' ? fake : require(m)) })
vm.runInContext(fs.readFileSync(file, 'utf8') + ';globalThis.P = P', ctx)
const opened = []
const call = (req) => ctx.P.prototype.processRequest.call({ openURL: async (u) => opened.push(u) }, { request: req }, undefined)
const folder = (d) => R(d, '.archive', '.folder')
const read = (d) => { try { return fs.readFileSync(folder(d), 'utf8') } catch { return null } }
const put = (d, text) => { fs.mkdirSync(R(d, '.archive'), { recursive: true }); fs.writeFileSync(folder(d), text) }
const name = async (cwd, rename, input) => { st.input = input; return (await call({ type: 'callboard_folder', cwd, rename })).name }
;(async () => {
  const out = {}
  out.stock = { ...(await call({ type: 'open_url', url: 'u' })), opened }
  out.get = await call({ type: 'callboard_folder', cwd: R('a') })
  const archive = fs.existsSync(R('b', '.archive'))
  const n = await name(R('b'), true, 'New')
  out.renamed = { name: n, file: read('b'), archive: !archive && fs.existsSync(R('b', '.archive')) }
  out.cleared = { name: await name(R('b'), true, ''), file: read('b') }
  await name(R('b'), true, 'New')
  out.same = { name: await name(R('b'), true, 'b'), file: read('b') }
  out.fallback = []
  out.fallback.push(await name(R('b')))
  for (const text of ['', '\n\n', '\u0001\u0002\n']) { put('b', text); out.fallback.push(await name(R('b'))) }
  put('b', 'x'.repeat(60)); out.long = await name(R('b'))
  put('b', 'a\u0007b\n'); out.controls = await name(R('b'))
  put('b', '<b>x</b>'); out.markup = await name(R('b'))
  fs.rmSync(folder('b'))
  await name(R('a'), true, undefined)
  const box = st.boxes[st.boxes.length - 1]
  out.box = { value: box.value, validate: [box.validateInput('a\nb'), box.validateInput('x'.repeat(41)), box.validateInput('ok')] }
  const mine = read('a')
  out.esc = { name: await name(R('a'), true, undefined), file: read('a') }
  fs.writeFileSync(folder('a'), mine)
  out.inside = { name: await name(R('a', 'sub'), true, 'Deep'), file: read(path.join('a', 'sub')) }
  st.boxes = []
  out.scope = { relative: await name('a', true, 'X'), outside: await name(R('outside'), true, 'Hack'), dotdot: await name(root + '/a/../outside', true, 'Hack'), number: await name(5, true, 'X'), boxes: st.boxes.length, leak: read('outside') }
  st.folders = [R('a'), R('c')]
  out.blocked = { name: await name(R('c'), true, 'Z'), warned: st.warned }
  out.blocked.cleared = await name(R('c'), true, ''); out.blocked.warnedAfterClear = st.warned
  st.folders = [R('a')]
  const dir = (...p) => fs.mkdirSync(R(...p), { recursive: true })
  fs.writeFileSync(R('outside', 'victim'), 'V')
  dir('a', 'link', '.archive'); fs.symlinkSync(R('outside', 'victim'), folder(path.join('a', 'link')))
  dir('a', 'fifo', '.archive'); require('child_process').execFileSync('mkfifo', [folder(path.join('a', 'fifo'))])
  dir('a', 'dirlink'); fs.symlinkSync(R('outside', '.archive'), R('a', 'dirlink', '.archive'))
  const w0 = st.warned
  out.links = { link: await name(R('a', 'link'), false), linkRename: await name(R('a', 'link'), true, 'Hack'), fifo: await name(R('a', 'fifo'), false), fifoRename: await name(R('a', 'fifo'), true, 'Hack'),
    dirlink: await name(R('a', 'dirlink'), false), dirlinkRename: await name(R('a', 'dirlink'), true, 'Hack'), victim: fs.readFileSync(R('outside', 'victim'), 'utf8'), leak: read('outside'), warned: st.warned - w0 }
  dir('a', '..x')
  out.dots = { name: await name(R('a', '..x'), true, 'Dots'), file: read(path.join('a', '..x')) }
  const long = 'y'.repeat(50); dir('a', long)
  await name(R('a', long), true, undefined)
  const lbox = st.boxes[st.boxes.length - 1]
  out.longFolder = { value: lbox.value === long, validate: lbox.validateInput(long), same: await name(R('a', long), true, long), file: read(path.join('a', long)) }
  console.log(JSON.stringify(out))
})()
"""


class Pill(Case):
    """The folder pill: one optional piece, in webview/index.js with the pie (the page side) and in extension.js (the file, the folder count, the rename box)."""

    WEBJS = os.path.join("webview", "index.js")
    BAK = os.path.join("webview", "index.js.callboard-orig")

    def test_the_pill_goes_in_once_after_the_model_pill_and_undo_takes_it_out(self):
        for names in (JS330, JSB):
            web = dict(WEB, **{"index.js": PIE_JS.format(**names)})
            ext = self.make(V327, name="pill" + names["mp"], web=web)
            orig = slurp(os.path.join(ext, self.WEBJS))
            orig_main = self.js(ext)
            self.run_script(ext, "--apply")
            self.assertEqual((self.rc, self.out.count("warning")), (0, 0), self.out)
            new = slurp(os.path.join(ext, self.WEBJS))
            self.assertEqual((self.marker(ext)["pill"], slurp(os.path.join(ext, self.BAK))), (True, orig))
            self.assertEqual((new.count(b'"span"'), new.count(b"title:")), (2, 1), "the folder pill and the role pill; the one title is the run button's")
            self.assertEqual((self.js(ext).count(b'case"callboard_folder":'), self.js(ext).index(b'case"callboard_folder":') < self.js(ext).index(b'case"open_url":')), (1, True), "the handler is a case of the request switch")
            self.assertEqual(new.index(b'"span"') > new.index(b"m(%s,{...Ft})" % names["mp"].encode()), True, "after the model pill")
            self.assertEqual(new.index(b'"span"') < new.index(b"m($Ft,"), True, "before the model list")
            start = new.index(b"m(%s,{...Ft})," % names["mp"].encode()) + len(b"m(%s,{...Ft})," % names["mp"].encode())
            expr = new[start:new.index(b"m($Ft,")]
            self.assertNotIn(b"title:", expr, "no title on the pill")
            self.assertNotIn(b"!==2", expr, "not gated on the fit stage: a pill that comes and goes with it loops the footer's layout")
            self.assertIsNone(re.search(rb"(?<![\w$])" + re.escape(names["st"].encode()) + rb"(?![\w$])", expr), "nothing the pill draws depends on the fit stage variable")
            self.assertEqual(new[new.rindex(b"typeof ", 0, new.index(b"(cbfP=>")):new.index(b"(cbfP=>")].count(b"&&"), 2, "only its two checks (a string cwd, a non-empty one) lead to the span")
            self.assertEqual(expr.count(b"children"), 0, "no children of its own for the page's renderer to fight the text with")
            self.assertEqual((expr.count(b"createElement"), expr.count(b"innerHTML"), expr.count(b"textContent")), (0, 0, 0), "text only")
            self.reads_patched(ext)
            self.run_script(ext, "--undo")
            self.assertEqual((self.rc, slurp(os.path.join(ext, self.WEBJS)), sorted(os.listdir(ext)), self.js(ext)), (0, orig, STOCK, orig_main))

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_pill_asks_once_writes_only_what_differs_and_survives_every_render(self):
        for names in (JS330, JSB):
            web = dict(WEB, **{"index.js": PIE_JS.format(**names)})
            ext = self.make(V327, name="run" + names["mp"], web=web)
            self.run_script(ext, "--apply")
            p = subprocess.run(["node", "-e", PILL_RUNNER, os.path.join(ext, self.WEBJS)], capture_output=True, text=True, timeout=60)
            self.assertEqual(p.returncode, 0, p.stderr)
            got = json.loads(p.stdout)
            loop = got["loop"]
            self.assertEqual(loop["requests"], [{"type": "callboard_folder", "cwd": "/a/proj"}], "six renders, one request, and it is a get")
            self.assertEqual(loop["writes"], ["append proj", "display="], "one write of the text, one of the display, both on the first answer")
            self.assertEqual((loop["text"], loop["display"]), ("proj", ""))
            self.assertEqual((loop["writesAfter"], loop["requestsAfter"]), (0, 1), "later renders write nothing and ask nothing: the footer's child list and text stay as they are")
            self.assertEqual(loop["second"], {"log": ["append proj", "display="], "requests": 1}, "an element that mounts again for a folder already answered is filled from the kept answer, without a request")
            self.assertEqual(loop["keys"], ["onClick", "ref", "style"], "no children, no title: the text is the only thing in the span, put there by the ref")
            self.assertEqual((len(set(loop["sizes"])), all("pill" in s for s in loop["shapes"])), (1, True), "the same number of children and the pill among them at every fit stage, so the footer's observer sees no node added or removed")
            self.assertEqual(loop["shapes"][0], ["BFt", "M", "role", "pill", "L"], "the role pill, then the folder pill, between the model pill and its list")
            self.assertEqual(loop["shapes"][2], ["BFt", False, "role", "pill", "L"], "the narrowest fit stage hides the model pill, not these")
            self.assertEqual(got["single"], {"log": ["append proj"], "display": "none", "text": "proj", "n": 5}, "one folder: the span stays, hidden, and the display is not written")
            click = got["click"]
            self.assertEqual(click["requests"], [{"type": "callboard_folder", "cwd": "/a/proj"}, {"type": "callboard_folder", "cwd": "/a/proj", "rename": True}] + [{"type": "callboard_folder", "cwd": "/a/proj", "rename": True}] * 2)
            self.assertEqual((click["first"], click["after"]), (["append proj", "display="], ["append proj", "display=", "data=Mine"]), "a rename sets the text node's data")
            self.assertEqual((click["sameWrites"], click["emptyWrites"], click["text"]), (0, 0, "Mine"), "the same answer and an answer with no name write nothing")
            self.assertEqual(click["cached"], ["append Mine", "display="], "a later mount shows the renamed name")
            for b in got["bad"]:
                self.assertEqual(b["display"], "none", "a failed or bad answer leaves it hidden")
                self.assertEqual(b["log"], [], "and writes no text")
            self.assertEqual([b["n"] for b in got["bad"][1:3]], [0, 0], "a getConnection that throws or gives nothing sends no request and throws into no render or click")
            self.assertEqual(got["retry"], {"requests": 2, "log": ["append proj", "display="], "stuck": 3, "stuckLog": []},
                             "a failed ask is not kept: the next render asks again and the pill comes up; one that keeps failing stops after three, writing nothing")
            self.assertEqual(got["nocwd"], [True, True, True, True], "no folder, no pill; a root folder draws one")

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_handler_reads_and_writes_only_the_one_file_of_a_window_folder(self):
        for variant in (V327, V328):
            ext = self.make(variant, name="h" + variant["nc"].strip("$"))
            self.run_script(ext, "--apply")
            self.assertEqual(self.marker(ext)["pill"], True)
            root = os.path.join(self.t, "w" + variant["nc"].strip("$"))
            for d in ("a", "b", "outside", os.path.join("a", "sub"), "c"):
                os.makedirs(os.path.join(root, d))
            os.makedirs(os.path.join(root, "outside", ".archive"))
            with open(os.path.join(root, "outside", ".archive", ".folder"), "w") as f:
                f.write("Leak\n")
            os.makedirs(os.path.join(root, "a", ".archive"))
            with open(os.path.join(root, "a", ".archive", ".folder"), "w") as f:
                f.write("  Mine  \nsecond line\n")
            with open(os.path.join(root, "c", "file"), "w") as f:
                f.write("x")
            with open(os.path.join(root, "c", ".archive"), "w") as f:
                f.write("not a folder")
            p = subprocess.run(["node", "-e", HANDLER_RUNNER, os.path.join(ext, "extension.js"), root], capture_output=True, text=True, timeout=60)
            self.assertEqual(p.returncode, 0, p.stderr)
            got = json.loads(p.stdout)
            self.assertEqual(got["stock"], {"type": "open_url_response", "opened": ["u"]}, "the stock case still answers")
            self.assertEqual(got["get"], {"type": "callboard_folder_response", "name": "Mine", "folders": 2}, "the first line, trimmed")
            self.assertEqual(got["fallback"], ["b", "b", "b", "b"], "no file, an empty one, blank lines, only control characters: the folder's last part")
            self.assertEqual(got["long"], "x" * 40, "capped at 40")
            self.assertEqual(got["controls"], "ab", "control characters are dropped")
            self.assertEqual(got["markup"], "<b>x</b>", "a string as it is: the page puts it in as text")
            self.assertEqual(got["box"]["value"], "Mine", "the box is prefilled with the current name")
            self.assertEqual(got["box"]["validate"], ["One line only", "At most 40 characters", None])
            self.assertEqual(got["renamed"], {"name": "New", "file": "New\n", "archive": True}, "Enter writes the file, creating .archive")
            self.assertEqual(got["cleared"], {"name": "b", "file": None}, "an empty name deletes the file")
            self.assertEqual(got["same"], {"name": "b", "file": None}, "the folder's own name needs no file")
            self.assertEqual(got["esc"], {"name": "Mine", "file": "  Mine  \nsecond line\n"}, "Esc changes nothing")
            self.assertEqual(got["inside"], {"name": "Deep", "file": "Deep\n"}, "a folder inside a window folder is allowed")
            self.assertEqual(got["scope"], {"relative": "a", "outside": "outside", "dotdot": "outside", "number": "", "boxes": 0, "leak": "Leak\n"},
                             "a relative path, a folder outside the window and a path that climbs out answer the folder's own name, never read the file and open no box")
            self.assertEqual(got["blocked"], {"name": "c", "warned": 1, "cleared": "c", "warnedAfterClear": 2}, "a write or a clear that fails warns and changes nothing")
            self.assertEqual(got["links"], {"link": "link", "linkRename": "link", "fifo": "fifo", "fifoRename": "fifo", "dirlink": "dirlink", "dirlinkRename": "dirlink", "victim": "V", "leak": "Leak\n", "warned": 3},
                             "a .folder that is a link or a fifo, and an .archive that is a link, are never read and never written through: the name stays the folder's and the target stays as it was")
            self.assertEqual(got["dots"], {"name": "Dots", "file": "Dots\n"}, "a folder whose name starts with two dots is inside the window folder")
            self.assertEqual(got["longFolder"], {"value": True, "validate": None, "same": "y" * 50, "file": None}, "a folder name over 40 characters: the box takes its own prefill, and typing it back clears the file")

    def test_a_missing_handler_anchor_leaves_the_pill_out_and_a_missing_page_anchor_leaves_the_handler_out(self):
        raw = build(V327).decode("utf-8")
        cases = {
            "no switch": ("extension.js", raw.replace('case"open_url":return await this.openURL(', 'case"open_urls":return await this.openURL(', 1), "pill handler anchor (no match)"),
            "doubled": ("extension.js", raw + 'class P2{async processRequest(e,t){switch(e.request.type){case"open_url":return await this.openURL(e.request.url)}}}', "pill handler anchor (2 matches)"),
            "named": ("extension.js", raw + 'var x="callboard_folder";', "the file already contains callboard_folder"),
            "no connection": ("webview", WEB["index.js"].replace("getConnection()", "getConn()"), "the webview lacks .getConnection()"),
            "no sendRequest": ("webview", WEB["index.js"].replace("sendRequest(", "send("), "the webview lacks .sendRequest("),
        }
        for label, (where, bad, why) in cases.items():
            ext = self.make(V327, name="h" + label.replace(" ", ""), raw=bad.encode("utf-8") if where == "extension.js" else None, web=dict(WEB, **{"index.js": bad}) if where == "webview" else WEB)
            self.run_script(ext, "--apply")
            self.assertEqual((self.rc, self.out.splitlines()[0]), (0, "patched 2.1.328"), label)
            self.assertIn("warning: the folder pill is not in (" + why, self.out, label)
            marker = self.marker(ext)
            self.assertEqual((marker["pill"], marker["pie"], marker["width"], marker["restore"]), (False, True, True, True), label)
            self.assertNotIn(b'"span"', slurp(os.path.join(ext, self.WEBJS)), label)
            self.assertEqual(self.js(ext).count(b'case"callboard_folder":'), 0, label)
            self.run_script(ext, "--undo")
            self.assertEqual((self.rc, sorted(os.listdir(ext))), (0, STOCK), label)

    def test_the_pill_costs_only_itself_when_its_anchor_misses_or_doubles(self):
        mod = load_module()
        js = WEB["index.js"]
        cases = {
            "no model pill": js.replace("m(fAe,{...Ft})", "m(fAe,{})", 1),
            "member stage": js.replace("_!==2&&m(fAe", "e.stage!==2&&m(fAe", 1),
            "no model list": js.replace("availableModels:e.drawnClaudeConfig", "availableModels:e.config", 1),
            "doubled": js + js[js.index("function Foot"):],
            "no cwd read": js.replace(".cwd.value", ".cwdx.value"),
        }
        for label, bad in cases.items():
            ext = self.make(V327, name="miss" + label.replace(" ", ""), web=dict(WEB, **{"index.js": bad}))
            before = snap(ext)
            self.run_script(ext)
            self.assertEqual((self.rc, self.out.splitlines()[0]), (0, "unpatched-patchable 2.1.328"), label)
            self.assertIn("warning: the folder pill would be left out (" + ("the webview lacks .cwd.value" if label == "no cwd read" else "pill anchor "), self.out, label)
            self.assertEqual(snap(ext), before, label)
            self.run_script(ext, "--apply")
            self.assertEqual((self.rc, self.out.splitlines()[0]), (0, "patched 2.1.328"), label)
            self.assertIn("warning: the folder pill is not in (" + ("the webview lacks .cwd.value" if label == "no cwd read" else "pill anchor "), self.out, label)
            marker = self.marker(ext)
            self.assertEqual((marker["pill"], marker["pie"], marker["width"], marker["restore"]), (False, True, True, True), label)
            self.assertNotIn(b'"span"', slurp(os.path.join(ext, self.WEBJS)), label)
            self.assertNotIn(b"callboard_folder", self.js(ext), label)
            self.assertIn(b"var cbpU;", slurp(os.path.join(ext, self.WEBJS)), label)
            self.run_script(ext)
            self.assertIn("warning: the folder pill is not in this patch.", self.out, label)
            self.run_script(ext, "--undo")
            self.assertEqual((self.rc, sorted(os.listdir(ext))), (0, STOCK), label)
        self.assertIn('[class*="usageButtonV2_"] svg{width:22px!important;height:22px!important}', mod.PIE_CSS)

    def test_an_install_from_before_the_pill_reads_outdated_and_update_brings_it_in(self):
        ext = self.make(V327, name="old")
        orig_js = slurp(os.path.join(ext, self.WEBJS))
        self.older(ext, PILL_ANCHOR=rb"no such code")
        self.assertNotIn(b'"span"', slurp(os.path.join(ext, self.WEBJS)))
        self.reads_outdated_then_updates(ext, "the folder pill is not in")
        self.assertEqual((self.marker(ext)["pill"], slurp(os.path.join(ext, self.BAK)), slurp(os.path.join(ext, self.WEBJS)).count(b'"span"')), (True, orig_js, 2))
        self.reads_patched(ext)

    def test_an_install_with_the_stage_gated_pill_reads_outdated_and_update_replaces_it(self):
        ext = self.make(V327, name="gated")
        mod = load_module()
        def gated(m):
            return m.group(0) + m.group(0)[:m.group(0).index(b"!==2")] + b"!==2&&" + mod.pill_page(m)[len(m.group(0)):]
        self.older(ext, pill_page=gated)
        self.assertIn(b"!==2&&typeof ", slurp(os.path.join(ext, self.WEBJS)))
        self.reads_outdated_then_updates(ext, "the patch code differs from this script's")
        self.assertNotIn(b"!==2&&typeof ", slurp(os.path.join(ext, self.WEBJS)))
        self.reads_patched(ext)

    def test_a_webview_without_the_pie_still_takes_the_pill(self):
        ext = self.make(V327, name="nopie", web=dict(WEB, **{"index.js": WEB["index.js"][WEB["index.js"].index("function Foot"):]}))
        self.run_script(ext, "--apply")
        self.assertIn("the context pie is not in (", self.out)
        self.assertEqual((self.marker(ext)["pie"], self.marker(ext)["pill"]), (False, True))
        self.run_script(ext, "--undo")
        self.assertEqual((self.rc, sorted(os.listdir(ext))), (0, STOCK))


# Runs the patched stand-in footer's role pill under fakes: one session object kept across renders (as the page keeps it), a clock the test moves, and the requests it sends.
ROLE_RUNNER = r"""
const vm = require('vm'), fs = require('fs')
const [file] = process.argv.slice(1)
const m = (t, p) => ({ t, p }), k = (t, p) => ({ t, p })
const tick = () => new Promise((r) => setTimeout(r, 5))
const el = () => {
  const w = { n: 0, log: [], paint: [] }
  return { w, style: { _d: 'none', get display() { return this._d }, set display(v) { w.n++; w.log.push('display=' + v); this._d = v },
      setProperty(k, v) { w.paint.push(k + ' ' + v) } }, set className(v) { w.paint.push('class ' + v) }, firstChild: null,
    append(t) { w.n++; w.log.push('append ' + t); this.firstChild = { _d: t, get data() { return this._d }, set data(v) { w.n++; w.log.push('data=' + v); this._d = v } } }, isConnected: true }
}
const clock = { now: 1000000 }
// The page's timers, held here and fired by hand: [callback, delay, id].
const timers = []
let timerId = 0
const setTimeout_ = (f, ms) => (timers.push([f, ms, ++timerId]), timerId)
const clearTimeout_ = (id) => { const i = timers.findIndex((t) => t[2] === id); if (i >= 0) timers.splice(i, 1) }
const world = (reply, cwd = '/a/proj') => {
  const requests = []
  const ctx = vm.createContext({ m, k, BFt: 'BFt', fAe: 'M', Rr: 'M', $Ft: 'L', Date: { now: () => clock.now }, setTimeout: setTimeout_, clearTimeout: clearTimeout_ })
  vm.runInContext(fs.readFileSync(file, 'utf8') + ';globalThis.Foot = Foot', ctx)
  const w = { requests, reply, ctx }
  w.session = (c = cwd) => ({ stage: 0, claudeChannelId: 'chan-1', cwd: { value: c }, drawnClaudeConfig: { value: { models: [] } },
    getConnection: () => w.reply === 'throws' ? (() => { throw new Error('no connection') })() : w.reply === 'none' ? undefined : w.reply === 'down' ? Promise.reject(new Error('down'))
      : Promise.resolve({ sendRequest: (req, channel) => { requests.push([req, channel]); return w.reply instanceof Promise ? w.reply : Promise.resolve(typeof w.reply === 'function' ? w.reply(req) : w.reply) } }) })
  w.render = (s, stage = 0) => { s.stage = stage; const c = ctx.Foot(s).p.children, spans = c.filter((x) => x && x.t === 'span'); return { c, role: spans.find((x) => !x.p.onClick), folder: spans.find((x) => x.p.onClick) } }
  w.show = (s, e) => { const r = w.render(s); r.role.p.ref(null); r.role.p.ref(e) }
  return w
}
;(async () => {
  const out = {}
  // Six renders at three fit stages: one request, naming the session's channel and no session; one write of the text and one of the display; then nothing until 10 seconds pass.
  { const w = world({ role: 'LEAD' }), s = w.session(), e = el()
    for (const st of [0, 1, 2, 0, 1, 2]) { const r = w.render(s, st); r.role.p.ref(null); r.role.p.ref(e); await tick() }
    out.first = { requests: [...w.requests], log: [...e.w.log], text: e.firstChild.data, display: e.style.display, keys: Object.keys(w.render(s).role.p).sort(), shape: w.render(s).c.map((x) => x && (x.t === 'span' ? (x.p.onClick ? 'pill' : 'role') : x.t)) }
    const before = e.w.n; out.paint = { first: [...e.w.paint] }; clock.now += 9999; for (let i = 0; i < 4; i++) w.show(s, e); await tick()
    out.within = { requests: w.requests.length, writes: e.w.n - before }
    clock.now += 2; w.show(s, e); await tick()
    out.same = { requests: w.requests.length, writes: e.w.n - before }
    out.paint.same = e.w.paint.length
    w.reply = { role: 'LANE' }; clock.now += 10001; w.show(s, e); await tick()
    out.changed = { requests: w.requests.length, log: e.w.log.slice(before), text: e.firstChild.data }
    out.paint.changed = e.w.paint.slice(3)
    w.reply = { role: '' }; clock.now += 10001; w.show(s, e); await tick()
    out.gone = { text: e.firstChild.data, display: e.style.display }
    out.paint.gone = e.w.paint.length
    w.reply = { role: 'MANAGER' }; clock.now += 10001; w.show(s, e); await tick()
    out.back = { text: e.firstChild.data, display: e.style.display }
    out.paint.back = e.w.paint.slice(6)
    const e2 = el(); w.show(s, e2)
    out.mounted = e2.w.log
    out.paint.mounted = e2.w.paint.length
    w.reply = { role: 'ADMIN' }; clock.now += 10001; w.show(s, e); await tick()
    out.paint.unknown = [e.firstChild.data, ...e.w.paint.slice(9)] }
  // An answer that is not capitals, 12 at most, or no answer, shows nothing; a failed ask after a good one changes nothing.
  out.bad = []
  for (const reply of ['down', 'throws', 'none', null, {}, { role: null }, { role: 7 }, { role: 'lead' }, { role: 'TOOLONGTOOLONG' }, { role: '<B>' }, { role: 'LE AD' }]) {
    const w = world(reply), s = w.session(), e = el(); w.show(s, e); await tick(); out.bad.push([e.w.log, e.style.display, w.requests.length]) }
  { const w = world({ role: 'LEAD' }), s = w.session(), e = el(); w.show(s, e); await tick()
    w.reply = 'down'; clock.now += 10001; w.show(s, e); await tick(); const kept = [e.w.log.length, e.firstChild.data, e.style.display, w.requests.length]
    w.reply = { role: null }; clock.now += 10001; w.show(s, e); await tick(); kept.push(e.firstChild.data, e.style.display)
    w.reply = { role: 'LANE' }; clock.now += 10001; w.show(s, e); await tick()
    out.kept = { kept, after: e.firstChild.data } }
  // One request at a time, and a failed ask waits the 10 seconds too.
  { let release; const w = world(new Promise((r) => { release = r })), s = w.session(), e = el()
    w.show(s, e); clock.now += 60000; w.show(s, e); w.show(s, e); await tick(); const during = w.requests.length
    release({ role: 'LEAD' }); await tick(); w.reply = { role: 'LEAD' }; clock.now += 60000; w.show(s, e); await tick()
    out.once = { during, after: w.requests.length, text: e.firstChild.data } }
  // A session with no answer yet shows nothing, never the role of the session the span showed before; each session has its own answer and its own 10 seconds.
  { const w = world({ role: 'LEAD' }), a = w.session(), b = w.session(), e = el(); w.show(a, e); await tick()
    w.reply = new Promise(() => {}); w.show(b, e); await tick(); out.other = { display: e.style.display, requests: w.requests.length }
    w.reply = { role: 'LANE' }; w.show(a, e); await tick(); out.otherBack = { text: e.firstChild.data, display: e.style.display, requests: w.requests.length } }
  // One element shown for a lead, then a lane, then the lead again: painted for each role it shows, and only when the role changes.
  { const w = world({ role: 'LEAD' }), a = w.session(), b = w.session(), e = el(); w.show(a, e); await tick()
    w.reply = { role: 'LANE' }; w.show(b, e); await tick(); w.show(a, e); w.show(a, e)
    out.reuse = e.w.paint.filter((p) => p.startsWith('--cbr-d ')).map((p) => p.slice(8)) }
  // An ask the host cannot answer yet (a panel drawn before its session started) is asked again 10 seconds later by a timer, with no render; one timer per session at a time,
  // and none after a good answer.
  { timers.length = 0; const w = world({ role: null }), s = w.session(), e = el(); w.show(s, e); await tick()
    const first = [w.requests.length, e.style.display, timers.map((t) => t[1])]
    clock.now += 10001; w.show(s, e); await tick(); const render = [w.requests.length, timers.map((t) => t[1])]
    clock.now += 10001; timers.shift()[0](); await tick(); const again = [w.requests.length, timers.map((t) => t[1])]
    w.reply = { role: 'LEAD' }; clock.now += 10001; timers.shift()[0](); await tick()
    out.retry = { first, render, again, fired: [w.requests.length, e.firstChild.data, e.style.display, timers.length] } }
  // A render that gets a good answer while a timer waits clears it: no extra ask.
  { timers.length = 0; const w = world({ role: null }), s = w.session(), e = el(); w.show(s, e); await tick()
    w.reply = { role: 'LEAD' }; clock.now += 10001; w.show(s, e); await tick()
    out.cleared = [w.requests.length, timers.length, e.firstChild.data] }
  // The timer asks nothing for a span gone from the page, or one that now shows another session.
  { timers.length = 0; const w = world({ role: null }), s = w.session(), e = el(); w.show(s, e); await tick()
    e.isConnected = false; timers.shift()[0](); await tick(); const gone = w.requests.length
    const a = w.session(), b = w.session(), e2 = el(); w.show(a, e2); await tick(); w.reply = new Promise(() => {}); w.show(b, e2); await tick()
    const before = w.requests.length; timers.shift()[0](); await tick()
    out.stale = { gone, other: w.requests.length - before } }
  // An answer that comes back after the span moved to another session is kept for its own session and not written into that span.
  { let release; const w = world(new Promise((r) => { release = r })), a = w.session(), b = w.session(), e = el(); w.show(a, e); await tick()
    w.reply = { role: '' }; w.show(b, e); await tick(); release({ role: 'LEAD' }); await tick()
    out.moved = { display: e.style.display, text: e.firstChild?.data ?? null }; w.show(a, e); out.moved.back = e.firstChild.data }
  // No folder, no span, as for the folder pill; the role pill needs the same two checks.
  { const w = world({ role: 'LEAD' }); out.nocwd = ['', null, 5].map((c) => w.render(w.session(c)).role === undefined).concat([w.render(w.session('/')).role !== undefined]) }
  console.log(JSON.stringify(out))
})()
"""


# Runs the patched stand-in extension's request switch under a fake vscode: the host case of the role pill.
ROLE_HOST_RUNNER = r"""
const vm = require('vm'), fs = require('fs')
const [file] = process.argv.slice(1)
const host = async (opts = {}) => {
  const calls = [], toasts = [], opened = []
  const fake = { workspace: { workspaceFolders: [] }, commands: { registerCommand: () => ({}), executeCommand: async (id, arg) => { calls.push([id, arg]); if (opts.missing) throw new Error('command not found'); return opts.reply } },
    window: { showErrorMessage: (m) => toasts.push(m) } }
  const ctx = vm.createContext({ x: [], Wp: () => {}, F: () => ({ target: 'panel', focusInput: 1 }), c: {}, kS: async () => {}, rl: async () => {}, $e: fake, Pe: fake, require: (m) => (m === 'vscode' ? fake : require(m)) })
  vm.runInContext(fs.readFileSync(file, 'utf8') + ';globalThis.P = P', ctx)
  const self = { channels: new Map([['ch1', { sessionId: 'sid-1', cwd: '/w/a' }], ['ch2', {}]]), cwd: '/w/first', openURL: async (u) => opened.push(u) }
  const res = await ctx.P.prototype.processRequest.call(self, { request: opts.request ?? { type: 'callboard_role' }, channelId: opts.channelId }, undefined)
  return { res, calls, toasts, opened }
}
;(async () => {
  const out = {}
  out.ok = await host({ channelId: 'ch1', reply: 'LEAD' })
  out.noSession = []
  for (const channelId of ['nope', undefined, 'ch2']) out.noSession.push((await host({ channelId, reply: 'LEAD' })).calls)
  out.replies = []
  for (const reply of [undefined, null, {}, 5, ['LEAD'], '']) out.replies.push((await host({ channelId: 'ch1', reply })).res)
  out.missing = await host({ channelId: 'ch1', missing: true })
  out.passed = (await host({ channelId: 'ch1', request: { type: 'callboard_role', session: 'evil', sid: 'evil', cwd: '/etc' }, reply: 'LANE' })).calls
  out.stock = await host({ request: { type: 'open_url', url: 'u' } })
  console.log(JSON.stringify(out))
})()
"""


class RolePill(Case):
    """The role pill: a second span of the folder pill's piece, in webview/index.js, with its own request case in extension.js."""

    WEBJS = os.path.join("webview", "index.js")
    BAK = os.path.join("webview", "index.js.callboard-orig")

    def test_every_role_has_a_dark_and_a_light_colour_and_the_style_block_picks_by_the_theme_class(self):
        mod = load_module()
        got = {r.decode(): (d.decode(), l.decode()) for r, d, l in re.findall(rb'(\w+):\["(#[0-9A-F]{6})","(#[0-9A-F]{6})"\]', mod.ROLE_HELPER)}
        self.assertEqual(got, {"MANAGER": ("#818CF8", "#4338CA"), "CONDUCTOR": ("#56B4E9", "#14668F"), "LEAD": ("#4ADE80", "#14783C"), "LANE": ("#9AA6B4", "#526375")},
                         "four roles, each with its dark and its light colour")
        self.assertEqual(mod.ROLE_HELPER.count(b"[\""), 4, "no role is in the map in another shape (one value, or a theme variable)")
        css = mod.ROLE_CSS
        self.assertIn(".cbrRole{--cbr:var(--cbr-d);", css, "dark unless the theme class says light")
        self.assertIn(":is(.vscode-light,.vscode-high-contrast-light) .cbrRole{--cbr:var(--cbr-l)}", css, "light and high-contrast light take the light value")
        for part in ("color-mix(in srgb,var(--cbr) 24%,transparent)", "color-mix(in srgb,var(--cbr) 65%,var(--app-pill-foreground))"):
            self.assertIn(part, css)

    def test_the_role_colours_piece_needs_the_pill_and_goes_with_it(self):
        mod = load_module()
        self.assertEqual([p[:3] for p in mod.PIECES if p[0] == "rolecolour"], [("rolecolour", "role colour", ("pill",))])
        ext, marker = self.applied(build(V327), name="rc")
        self.assertEqual((marker["pill"], marker["rolecolour"]), (True, True))
        self.assertEqual(self.js(ext).count(b'<style id="callboard-rolecolour">'), 1)
        older = self.make(V327, name="rcold")
        with contextlib.redirect_stdout(io.StringIO()):
            mod.PIECES = tuple(p for p in mod.PIECES if p[0] != "rolecolour")
            mod.apply(older)
        self.assertNotIn(b"callboard-rolecolour", self.js(older))
        self.reads_outdated_then_updates(older, "the role colour is not in")
        self.assertEqual(self.js(older).count(b'<style id="callboard-rolecolour">'), 1)

    def test_the_role_pill_goes_in_right_before_the_folder_pill_and_undo_takes_it_out(self):
        for names in (JS330, JSB):
            web = dict(WEB, **{"index.js": PIE_JS.format(**names)})
            ext = self.make(V327, name="role" + names["mp"], web=web)
            orig, orig_main = slurp(os.path.join(ext, self.WEBJS)), self.js(ext)
            self.run_script(ext, "--apply")
            self.assertEqual((self.rc, self.out.count("warning")), (0, 0), self.out)
            new, main = slurp(os.path.join(ext, self.WEBJS)), self.js(ext)
            self.assertEqual(self.marker(ext)["pill"], True)
            self.assertEqual(new.count(b"globalThis.cbrPill??="), 1, "one helper")
            role, folder = new.index(b"(cbrP=>"), new.index(b"(cbfP=>")
            self.assertEqual((new.index(b"m(%s,{...Ft})," % names["mp"].encode()) < role < folder < new.index(b"m($Ft,")), True, "after the model pill, right before the folder pill, before the model list")
            self.assertEqual(new[folder - 80:folder].count(b"typeof "), 1, "the folder pill keeps its own checks")
            lead = new[new.rindex(b"typeof ", 0, role):role]
            self.assertEqual((lead.count(b"&&"), b"!==2" in new[role:folder]), (2, False), "the folder pill's two checks, and not gated on the fit stage")
            span = new[role:new.index(b"))(", role)]
            self.assertEqual((span.count(b"children"), span.count(b"title:"), span.count(b"onClick"), span.count(b"innerHTML"), span.count(b"createElement"), span.count(b'cursor:"default"')), (0, 0, 0, 0, 0, 1),
                             "no children, no title, no click: the role is read, not acted on")
            self.assertEqual((main.count(b'case"callboard_role":'), main.index(b'case"callboard_role":') < main.index(b'case"open_url":'), main.count(b'case"callboard_folder":')), (1, True, 1))
            self.assertIn(b'executeCommand("callboard role pill"', main)
            self.reads_patched(ext)
            self.run_script(ext, "--undo")
            self.assertEqual((self.rc, slurp(os.path.join(ext, self.WEBJS)), sorted(os.listdir(ext)), self.js(ext)), (0, orig, STOCK, orig_main))

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_role_pill_asks_for_its_channel_at_most_every_10_seconds_and_shows_only_a_good_answer(self):
        for names in (JS330, JSB):
            ext = self.make(V327, name="rp" + names["mp"], web=dict(WEB, **{"index.js": PIE_JS.format(**names)}))
            self.run_script(ext, "--apply")
            p = subprocess.run(["node", "-e", ROLE_RUNNER, os.path.join(ext, self.WEBJS)], capture_output=True, text=True, timeout=60)
            self.assertEqual(p.returncode, 0, p.stderr)
            got = json.loads(p.stdout)
            first = got["first"]
            self.assertEqual(first["requests"], [[{"type": "callboard_role"}, "chan-1"]], "six renders, one request, with the session's channel and no session id")
            self.assertEqual((first["log"], first["text"], first["display"]), (["append LEAD", "display="], "LEAD", ""), "one write of the text and one of the display")
            self.assertEqual((first["keys"], first["shape"]), (["ref", "style"], ["BFt", "M", "role", "pill", "L"]), "a ref and a style and nothing else; right before the folder pill")
            self.assertEqual(got["within"], {"requests": 1, "writes": 0}, "renders inside 10 seconds ask nothing and write nothing")
            self.assertEqual(got["same"], {"requests": 2, "writes": 0}, "at 10 seconds one more ask, and the same answer writes nothing")
            self.assertEqual(got["changed"], {"requests": 3, "log": ["data=LANE"], "text": "LANE"}, "a new role is written into the text node it has")
            self.assertEqual(got["gone"], {"text": "LANE", "display": "none"}, "no role any more: hidden")
            self.assertEqual(got["back"], {"text": "MANAGER", "display": ""}, "and back")
            self.assertEqual(got["mounted"], ["append MANAGER", "display="], "an element that mounts again is filled from the kept answer, without a request")
            colours = lambda d, l: ["class cbrRole", "--cbr-d " + d, "--cbr-l " + l]
            self.assertEqual(got["paint"], {"first": colours("#4ADE80", "#14783C"), "same": 3, "changed": colours("#9AA6B4", "#526375"), "gone": 6, "back": colours("#818CF8", "#4338CA"), "mounted": 3,
                                            "unknown": ["ADMIN", "class "]},
                             "each role its dark and its light colour, set once per role shown (renders of the same role and a hidden pill set nothing); a role with no colour gets no class, so the neutral colours")
            self.assertEqual(got["reuse"], ["#4ADE80", "#9AA6B4", "#4ADE80"], "one element moved between sessions is painted for each role it shows, once per change")
            for b in got["bad"]:
                self.assertEqual(b[:2], [[], "none"], "a failed or bad answer leaves it hidden and writes no text")
            self.assertEqual([b[2] for b in got["bad"][1:3]], [0, 0], "a getConnection that throws or gives nothing sends no request and throws into no render")
            self.assertEqual(got["kept"], {"kept": [2, "LEAD", "", 1, "LEAD", ""], "after": "LANE"}, "a failed ask, or an answer of null (the host cannot tell), after a good one changes nothing; the next one still works")
            self.assertEqual(got["once"], {"during": 1, "after": 2, "text": "LEAD"}, "one request at a time, however many renders and however long it takes")
            self.assertEqual(got["other"], {"display": "none", "requests": 2}, "a session with no answer yet shows nothing, not the previous session's role")
            self.assertEqual(got["otherBack"], {"text": "LEAD", "display": "", "requests": 2}, "and back on the first, its own kept answer comes back without a request")
            self.assertEqual(got["nocwd"], [True, True, True, True], "no folder, no pill; a root folder draws one")
            self.assertEqual(got["retry"], {"first": [1, "none", [10000]], "render": [2, [10000]], "again": [3, [10000]], "fired": [4, "LEAD", "", 0]},
                             "an answer the host cannot give yet is asked again 10 seconds later with no render, again and again, by one timer at a time, until a good answer")
            self.assertEqual(got["cleared"], [2, 0, "LEAD"], "a render's good answer clears the waiting timer")
            self.assertEqual(got["stale"], {"gone": 1, "other": 0}, "no timer ask for a span gone from the page or showing another session")
            self.assertEqual(got["moved"], {"display": "none", "text": None, "back": "LEAD"}, "a late answer is kept for its session, not written into a span that moved to another")

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_host_answers_with_the_role_of_the_requests_own_channel_and_nothing_else(self):
        for variant in (V327, V328):
            ext = self.make(variant, name="rh" + variant["nc"].strip("$"))
            self.run_script(ext, "--apply")
            p = subprocess.run(["node", "-e", ROLE_HOST_RUNNER, os.path.join(ext, "extension.js")], capture_output=True, text=True, timeout=60)
            self.assertEqual(p.returncode, 0, p.stderr)
            got = json.loads(p.stdout)
            self.assertEqual(got["ok"]["res"], {"type": "callboard_role_response", "role": "LEAD"})
            self.assertEqual(got["ok"]["calls"], [["callboard role pill", "sid-1"]], "the session the host holds for the channel")
            self.assertEqual(got["noSession"], [[["callboard role pill", None]]] * 3, "an unknown channel, none, or one with no session yet: the command is asked with no id")
            self.assertEqual(got["replies"], [{"type": "callboard_role_response", "role": None}] * 5 + [{"type": "callboard_role_response", "role": ""}], "an answer that is not a string is unknown; an empty string is no role")
            self.assertEqual((got["missing"]["res"], got["missing"]["toasts"]), ({"type": "callboard_role_response", "role": None}, []), "without the panels extension the command is missing: unknown, no toast")
            self.assertEqual(got["passed"], [["callboard role pill", "sid-1"]], "nothing the page sends but the channel picks the session")
            self.assertEqual(got["stock"], {"res": {"type": "open_url_response"}, "calls": [], "toasts": [], "opened": ["u"]}, "the stock case still answers")

    def test_the_pills_go_in_or_out_together_when_the_role_token_or_handler_misses(self):
        raw = build(V327).decode("utf-8")
        cases = {
            "named": (raw + 'var x="callboard_role";', WEB, "the file already contains callboard_role"),
            "no channel": (None, dict(WEB, **{"index.js": WEB["index.js"].replace("claudeChannelId", "channelX")}), "the webview lacks claudeChannelId"),
        }
        for label, (bad_raw, web, why) in cases.items():
            ext = self.make(V327, name="rm" + label.replace(" ", ""), raw=bad_raw.encode("utf-8") if bad_raw else None, web=web)
            self.run_script(ext, "--apply")
            self.assertEqual((self.rc, self.out.splitlines()[0]), (0, "patched 2.1.328"), label)
            self.assertIn("warning: the folder pill is not in (" + why, self.out, label)
            self.assertEqual((self.marker(ext)["pill"], self.marker(ext)["pie"]), (False, True), label)
            self.assertNotIn(b"cbrPill", slurp(os.path.join(ext, self.WEBJS)), label)
            self.assertNotIn(b'case"callboard_role":', self.js(ext), label)
            self.run_script(ext, "--undo")
            self.assertEqual((self.rc, sorted(os.listdir(ext))), (0, STOCK), label)

    def test_an_install_from_before_the_role_pill_reads_outdated_and_update_brings_it_in(self):
        ext = self.make(V327, name="norole")
        mod = load_module()
        def before(m):
            s = m.group("s")
            return (m.group(0) + b"typeof " + s + b'.cwd?.value=="string"&&' + s + b".cwd.value&&(cbfP=>" + m.group("jsx") + b'("span",{style:' + mod.PILL_STYLE
                    + b",ref:(cbfE)=>cbfP.ref(cbfE," + s + b"),onClick:()=>cbfP.click(" + s + b")}))(" + mod.PILL_HELPER + b"),")
        self.older(ext, pill_page=before)
        self.assertNotIn(b"cbrPill", slurp(os.path.join(ext, self.WEBJS)))
        self.reads_outdated_then_updates(ext, "the patch code differs from this script's")
        self.assertEqual((slurp(os.path.join(ext, self.WEBJS)).count(b"globalThis.cbrPill??="), self.js(ext).count(b'case"callboard_role":')), (1, 1))
        self.reads_patched(ext)


# Runs the patched stand-in of the code block component and the app wiring under fakes: the button it draws, and what a click does (the request, the send, the guards).
RUN_RUNNER = r"""
const vm = require('vm'), fs = require('fs')
const [file, comp, ly, jsx] = process.argv.slice(1)
const tick = () => new Promise((r) => setTimeout(r, 5))
const el = (t, p) => ({ t, p })
const world = (opts = {}) => {
  const log = { requests: [], sent: [] }
  const session = { claudeChannelId: 'ch1',
    getConnection: () => (opts.connection ? opts.connection() : Promise.resolve({ sendRequest: async (req, ch) => { log.requests.push([req, ch]); if (opts.hold) await opts.hold; if (opts.reject) throw new Error('host failed'); return opts.reply } })),
    send: async (...a) => { log.sent.push(a); if (opts.sendFails) throw new Error('send failed') } }
  const block = { textContent: opts.text ?? 'ls -la \n' }
  const ctx = vm.createContext({ m: el, k: el, [jsx]: el, Q5: 'Q5', Ref: () => ({ current: block }), r: { add() {} }, s: { add() {} }, fUn() {}, x: 0, y: 0, [ly]: { codeBlockWrapper: 'wrap', copyButton: 'copy' } })
  vm.runInContext(fs.readFileSync(file, 'utf8') + ';globalThis.Comp = ' + comp + ';globalThis.App = App', ctx)
  if (!opts.noApp) ctx.App({ activeSession: { value: opts.noSession ? undefined : session } }, { activateSessionEvents: { add() {} } })
  const wrapper = () => ctx.Comp({ children: 'code' })
  return { log, wrapper, button: () => wrapper().p.children[0], ctx }
}
const click = async (w, ev = { isTrusted: true }) => { w.button().p.onClick(ev); await tick() }
;(async () => {
  const out = {}
  { const w = world(), c = w.wrapper(), b = c.p.children[0]
    out.button = { order: c.p.children.map((x) => x.t), className: b.p.className, title: b.p.title, icon: ((s) => [s.t, s.p.viewBox, s.p.width, s.p.height, s.p.fill, s.p.strokeLinejoin, s.p.children.t, s.p.children.p.points])(b.p.children), wrap: c.p.className, keys: Object.keys(b.p).sort() } }
  { const w = world({ reply: { text: 'Run result: x' } })
    await click(w, { isTrusted: false }); await click(w, {}); out.untrusted = w.log.requests.length
    await click(w); out.ok = w.log }
  out.noText = []
  for (const reply of [undefined, null, {}, { text: '' }, { text: 5 }, 'str']) { const w = world({ reply }); await click(w); out.noText.push([w.log.requests.length, w.log.sent.length]) }
  out.fails = []
  for (const opts of [{ reject: true }, { connection: () => Promise.reject(new Error('down')) }, { connection: () => { throw new Error('throws') } }, { connection: () => undefined }, { reply: { text: 't' }, sendFails: true }]) {
    const w = world(opts); await click(w); await click(w); out.fails.push([w.log.requests.length, w.log.sent.length]) }
  { let release; const hold = new Promise((r) => { release = r }), w = world({ hold, reply: { text: 't' } })
    await click(w); await click(w); await click(w); const during = w.log.requests.length
    release(); await tick(); await click(w); out.once = [during, w.log.requests.length, w.log.sent.length] }
  out.none = []
  for (const opts of [{ noApp: true }, { noSession: true }, { text: '   \n' }, { text: '' }]) { const w = world({ ...opts, reply: { text: 't' } }); await click(w); out.none.push(w.log.requests.length) }
  console.log(JSON.stringify(out))
})()
"""


# Runs the patched stand-in extension's request switch under a fake vscode: the host case of the run button.
RUN_HOST_RUNNER = r"""
const vm = require('vm'), fs = require('fs')
const [file] = process.argv.slice(1)
const host = async (opts = {}) => {
  const calls = [], toasts = [], opened = []
  const fake = { workspace: { workspaceFolders: opts.folders ?? [] }, commands: { registerCommand: () => ({}), executeCommand: async (id, arg) => { calls.push([id, arg]); if (opts.missing) throw new Error('command not found'); return opts.reply } },
    window: { showErrorMessage: (m) => toasts.push(m) } }
  const ctx = vm.createContext({ x: [], Wp: () => {}, F: () => ({ target: 'panel', focusInput: 1 }), c: {}, kS: async () => {}, rl: async () => {}, $e: fake, Pe: fake, require: (m) => (m === 'vscode' ? fake : require(m)) })
  vm.runInContext(fs.readFileSync(file, 'utf8') + ';globalThis.P = P', ctx)
  const self = { channels: new Map([['ch1', { cwd: '/w/a' }], ['ch2', {}]]), cwd: '/w/first', openURL: async (u) => opened.push(u) }
  const res = await ctx.P.prototype.processRequest.call(self, { request: opts.request ?? { type: 'callboard_run', text: 'ls' }, channelId: opts.channelId }, undefined)
  return { res, calls, toasts, opened }
}
;(async () => {
  const out = {}
  out.channel = await host({ channelId: 'ch1', reply: { text: 'T' } })
  out.fallbacks = []
  for (const channelId of ['nope', undefined, 'ch2']) out.fallbacks.push((await host({ channelId, reply: { text: 'T' } })).calls[0][1].cwd)
  out.multi = []
  for (const folders of [[{}], [{}, {}], [{}, {}, {}]]) out.multi.push((await host({ channelId: 'nope', folders, reply: { text: 'T' } })).calls[0][1].cwd ?? null)
  out.multiChannel = (await host({ channelId: 'ch1', folders: [{}, {}], reply: { text: 'T' } })).calls[0][1].cwd
  out.extra = (await host({ channelId: 'ch1', reply: { text: 'T', extra: 1, type: 'other' } })).res
  out.replies = []
  for (const reply of [undefined, null, {}, { text: 5 }, 'str', 7, ['a']]) out.replies.push((await host({ channelId: 'ch1', reply })).res)
  out.missing = await host({ channelId: 'ch1', missing: true })
  out.passed = (await host({ channelId: 'ch1', request: { type: 'callboard_run', text: 7, cwd: '/etc' }, reply: {} })).calls[0]
  out.stock = await host({ request: { type: 'open_url', url: 'u' } })
  console.log(JSON.stringify(out))
})()
"""


class Run(Case):
    """The run button: one optional piece, in webview/index.js (the button and the app handle), in extension.js (the request case) and as a style block."""

    WEBJS = os.path.join("webview", "index.js")
    BAK = os.path.join("webview", "index.js.callboard-orig")
    VARIANTS = ((V327, JS330), (V328, JSB))

    def applied_ext(self, name, variant=V327, names=JS330, raw=None, web=None):
        web = web if web is not None else dict(WEB, **{"index.js": PIE_JS.format(**names)})
        ext = self.make(variant, name=name, raw=raw, web=web)
        self.run_script(ext, "--apply")
        return ext

    def test_the_button_goes_in_before_copy_with_its_app_handle_case_and_style_and_undo_takes_them_out(self):
        for variant, names in self.VARIANTS:
            web = dict(WEB, **{"index.js": PIE_JS.format(**names)})
            ext = self.make(variant, name="run" + names["cb"], web=web)
            orig_js, orig_main = slurp(os.path.join(ext, self.WEBJS)), self.js(ext)
            self.run_script(ext)
            self.assertEqual((self.rc, self.out.splitlines()[0], self.out.count("warning")), (0, "unpatched-patchable 2.1.328", 0), self.out)
            self.run_script(ext, "--apply")
            self.assertEqual((self.rc, self.out.count("warning")), (0, 0), self.out)
            new, main = slurp(os.path.join(ext, self.WEBJS)), self.js(ext)
            self.assertEqual((self.marker(ext)["run"], slurp(os.path.join(ext, self.BAK))), (True, orig_js))
            self.assertEqual((new.count(b'className:"cbRun "'), new.count(b"globalThis.cbRunApp=c,a.activateSessionEvents.add(")), (1, 1))
            self.assertIn(b'children:[%s("button",{className:"cbRun "+%s.copyButton,' % (names["rj"].encode(), names["ly"].encode()), new)
            self.assertLess(new.index(b'"cbRun "'), new.index(b"%s(Q5,{getText" % names["rj"].encode()), "before Copy")
            self.assertIn(b"if(cbxE.isTrusted)", new, "only a real click")
            self.assertEqual((main.count(b'case"callboard_run":'), main.index(b'case"callboard_run":') < main.index(b'case"open_url":')), (1, True), "a case of the request switch")
            self.assertEqual(main.count(b'<style id="callboard-run">'), 1)
            self.assertEqual((main.count(b'case"callboard_folder":'), main.count(b'case"open_url":')), (1, 1), "the pill's case and the stock one stay")
            self.reads_patched(ext)
            self.run_script(ext, "--undo")
            self.assertEqual((self.rc, slurp(os.path.join(ext, self.WEBJS)), sorted(os.listdir(ext)), self.js(ext)), (0, orig_js, STOCK, orig_main))

    def test_the_style_is_safe_in_a_template_literal_and_hides_the_button_on_other_languages(self):
        mod = load_module()
        for bad in ("`", "\\", "${"):
            self.assertNotIn(bad, mod.RUN_CSS)
        self.assertTrue(mod.RUN_CSS.isascii())
        for part in ("codeBlockWrapper_", ".cbRun", "right:32px", "padding:4px", "color:var(--app-secondary-foreground)", ":has(code[class*=", ":not(.language-sh,.language-bash,.language-zsh,.language-shell,.language-console)", "display:none!important", " .cbRun:focus-visible{opacity:1}"):
            self.assertIn(part, mod.RUN_CSS)
        self.assertEqual(mod.RUN_CSS.count("{"), mod.RUN_CSS.count("}"))
        self.assertTrue(mod.RUN_HELPER.isascii() and mod.RUN_HANDLER.isascii())

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_a_click_asks_the_host_for_the_text_with_the_channel_and_sends_the_answer_as_the_persons_message(self):
        for variant, names in self.VARIANTS:
            ext = self.applied_ext("click" + names["cb"], variant, names)
            p = subprocess.run(["node", "-e", RUN_RUNNER, os.path.join(ext, self.WEBJS), names["cb"], names["ly"], names["rj"]], capture_output=True, text=True, timeout=60)
            self.assertEqual(p.returncode, 0, p.stderr)
            got = json.loads(p.stdout)
            self.assertEqual(got["button"], {"order": ["button", "Q5", "pre"], "className": "cbRun copy", "title": "Run", "wrap": "wrap", "keys": ["children", "className", "onClick", "title"],
                                             "icon": ["svg", "0 0 20 20", 14, 14, "currentColor", "round", "polygon", "6,4.5 15,10 6,15.5"]}, "Copy's box, and a play triangle the size of Copy's icon")
            self.assertEqual(got["untrusted"], 0, "a click that is not the person's own (a script's, or none) asks nothing")
            self.assertEqual(got["ok"]["requests"], [[{"type": "callboard_run", "text": "ls -la"}, "ch1"]], "the text trimmed like Copy, the session's channel, and no folder from the page")
            self.assertEqual(got["ok"]["sent"], [["Run result: x", [], False, {"kind": "human"}, {"expandMentions": False}]], "through the session's own send, as a human message")
            self.assertEqual(got["noText"], [[1, 0]] * 6, "a reply with no text (a cancel) sends nothing")
            self.assertEqual(got["fails"], [[2, 0], [0, 0], [0, 0], [0, 0], [2, 2]], "a failure is swallowed and frees the next click")
            self.assertEqual(got["once"], [1, 2, 2], "one run at a time per page, then the next one goes")
            self.assertEqual(got["none"], [0, 0, 0, 0], "no app handle, no session, no text: nothing")

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_host_case_takes_the_folder_from_the_channel_passes_the_values_on_and_answers_only_text(self):
        for variant, names in self.VARIANTS:
            ext = self.applied_ext("host" + names["cb"], variant, names)
            p = subprocess.run(["node", "-e", RUN_HOST_RUNNER, os.path.join(ext, "extension.js")], capture_output=True, text=True, timeout=60)
            self.assertEqual(p.returncode, 0, p.stderr)
            got = json.loads(p.stdout)
            self.assertEqual(got["channel"]["calls"], [["callboard run block", {"text": "ls", "cwd": "/w/a"}]])
            self.assertEqual(got["channel"]["res"], {"type": "callboard_run_response", "text": "T"})
            self.assertEqual(got["fallbacks"], ["/w/first"] * 3, "an unknown channel, none, or one with no folder: the window's one folder")
            self.assertEqual(got["multi"], ["/w/first", None, None], "in a window with several folders a session with no known folder gets none, and the command refuses")
            self.assertEqual(got["multiChannel"], "/w/a", "a known channel folder is used in any window")
            self.assertEqual(got["extra"], {"type": "callboard_run_response", "text": "T"}, "nothing but text comes through")
            self.assertEqual(got["replies"], [{"type": "callboard_run_response"}] * 7)
            self.assertEqual((got["missing"]["res"], len(got["missing"]["toasts"]), "Callboard Panels" in got["missing"]["toasts"][0]), ({"type": "callboard_run_response"}, 1, True))
            self.assertEqual(got["passed"], ["callboard run block", {"text": 7, "cwd": "/w/a"}], "validation lives in the command: the case passes the text as it came and the channel's folder, never the page's")
            self.assertEqual((got["stock"]["res"], got["stock"]["opened"]), ({"type": "open_url_response"}, ["u"]), "the stock case still answers")

    def test_a_missing_or_doubled_anchor_or_token_costs_only_the_run_button(self):
        js = PIE_JS.format(**JS330)
        raw = build(V327)
        cases = {
            "code block": (dict(WEB, **{"index.js": js.replace("codeBlockWrapper", "codeWrap")}), raw, "run code block anchor (no match)"),
            "doubled code block": (dict(WEB, **{"index.js": js + js[js.index("function F8n"):js.index("function App")]}), raw, "run code block anchor (2 matches)"),
            "app": (dict(WEB, **{"index.js": js.replace("activateSessionEvents", "activate2")}), raw, "run app anchor (no match)"),
            "doubled app": (dict(WEB, **{"index.js": js + js[js.index("function App"):js.index("class Sess")]}), raw, "run app anchor (2 matches)"),
            "no session value": (dict(WEB, **{"index.js": js.replace(".activeSession.value", ".activeSession2")}), raw, "the webview lacks .activeSession.value"),
            "tokens": (dict(WEB, **{"index.css": WEB["index.css"].replace(RUN_CSS_TOKENS, "")}), raw, "the webview lacks codeBlockWrapper_, copyButton_"),
            "already there": (WEB, raw + b";var x='callboard_run'", "the file already contains callboard_run"),
        }
        for label, (web, main, why) in cases.items():
            ext = self.make(V327, name="miss" + label.replace(" ", ""), raw=main, web=web)
            before = snap(ext)
            self.run_script(ext)
            self.assertEqual((self.rc, self.out.splitlines()[0]), (0, "unpatched-patchable 2.1.328"), label)
            self.assertIn("warning: the run button would be left out (%s)" % why, self.out, label)
            self.assertEqual(snap(ext), before, label)
            self.run_script(ext, "--apply")
            self.assertEqual((self.rc, self.out.splitlines()[0]), (0, "patched 2.1.328"), label)
            self.assertIn("warning: the run button is not in (%s)" % why, self.out, label)
            marker = self.marker(ext)
            self.assertEqual((marker["run"], marker["pie"], marker["pill"], marker["width"], marker["restore"]), (False, True, True, True, True), label)
            self.assertNotIn(b"callboard-run", self.js(ext), label)
            self.assertEqual(slurp(os.path.join(ext, self.WEBJS)).count(b"cbRun"), 0, label)
            self.assertEqual(slurp(os.path.join(ext, self.WEBJS)).count(b"cbRunApp"), 0, label)
            self.run_script(ext)
            self.assertEqual((self.rc, self.out.splitlines()[0]), (0, "patched 2.1.328"), label)
            self.assertIn("warning: the run button is not in this patch.", self.out, label)

    def test_a_missing_or_doubled_request_switch_anchor_costs_the_pill_and_the_run_button_only(self):
        for label, raw, count in (("missing", build(V327).replace(b'case"open_url"', b'case"open_urx"'), 0), ("doubled", None, 2)):
            main = raw if raw is not None else build(V327).replace(b'case"x":return 2', b'case"x":return 2;case"open_url":return await this.openURL(e.request.url)')
            ext = self.make(V327, name="host" + label, raw=main)
            self.run_script(ext, "--apply")
            self.assertEqual((self.rc, self.out.splitlines()[0]), (0, "patched 2.1.328"), label)
            self.assertIn("warning: the run button is not in (run handler anchor (%s))" % ("no match" if count == 0 else "2 matches"), self.out, label)
            marker = self.marker(ext)
            self.assertEqual((marker["run"], marker["pill"], marker["pie"], marker["groups"]), (False, False, True, True), label)
            self.assertNotIn(b"cbRun", slurp(os.path.join(ext, self.WEBJS)), label)

    def test_an_install_from_before_the_run_button_reads_outdated_and_update_brings_it_in(self):
        ext = self.make(V327, name="old")
        orig_js = slurp(os.path.join(ext, self.WEBJS))
        self.older(ext, RUN_CODE_ANCHOR=rb"no such code")
        self.assertEqual(self.marker(ext)["run"], False)
        self.assertNotIn(b"cbRun", slurp(os.path.join(ext, self.WEBJS)))
        self.reads_outdated_then_updates(ext, "the run button is not in")
        self.assertEqual((self.marker(ext)["run"], slurp(os.path.join(ext, self.BAK))), (True, orig_js))
        self.assertEqual(slurp(os.path.join(ext, self.WEBJS)).count(b'className:"cbRun "'), 1)
        self.assertEqual(self.js(ext).count(b'case"callboard_run":'), 1)
        self.reads_patched(ext)
        self.run_script(ext, "--undo")
        self.assertEqual((self.rc, slurp(os.path.join(ext, self.WEBJS)), sorted(os.listdir(ext))), (0, orig_js, STOCK))

    def test_a_webview_without_the_other_pieces_still_takes_the_run_button(self):
        js = PIE_JS.format(**JS330).replace("{...Ft}", "{...Ft,x:1}")
        ext = self.applied_ext("alone", web=dict(WEB, **{"index.js": js.replace("threshold:n,onCompact", "onCompact")}))
        self.assertEqual(self.marker(ext)["run"], True)
        self.assertEqual(slurp(os.path.join(ext, self.WEBJS)).count(b'className:"cbRun "'), 1)


# Runs the patched stand-in webview script (one vm context per page) against the patched stand-in extension.js (one vm context, the host): the sessions' auth warning and what
# reaches the host. X is a plain signal, je a computed that runs again on every read, which stands in for the page's reactivity.
AUTH_RUNNER = r"""
const vm = require('vm'), fs = require('fs')
const [webFile, extFile] = process.argv.slice(1)
const tick = () => new Promise((r) => setTimeout(r, 5))
const host = () => {
  const fake = { workspace: { workspaceFolders: [] }, commands: { registerCommand: () => ({}) }, window: {} }
  const ctx = vm.createContext({ x: [], Wp: () => {}, F: () => ({}), c: {}, kS: async () => {}, rl: async () => {}, $e: fake, Pe: fake, require: (m) => (m === 'vscode' ? fake : require(m)) })
  vm.runInContext(fs.readFileSync(extFile, 'utf8') + ';globalThis.P = P', ctx)
  const opened = []
  const send = async (request) => ctx.P.prototype.processRequest.call({ openURL: async (u) => opened.push(u) }, { request, channelId: 'ch' }, undefined)
  return { send, opened, keys: () => [...(ctx.cbHidden ?? [])] }
}
const page = (h, mode = 'ok') => {
  const lists = []
  const ctx = vm.createContext({ X: (v) => { if (Array.isArray(v)) lists.push(v); return { value: v } }, je: (fn) => ({ get value() { return fn() } }) })
  vm.runInContext(fs.readFileSync(webFile, 'utf8') + ';globalThis.Auth = Auth', ctx)
  const log = []
  const session = (conflict) => {
    const s = new ctx.Auth()
    s.claudeConfig = { value: conflict === undefined ? undefined : { auth_conflict: conflict } }
    s.getConnection = () => {
      if (mode === 'throws') throw new Error('no connection')
      if (mode === 'none') return undefined
      return Promise.resolve({ sendRequest: async (req) => { log.push(req); if (mode === 'rejects') throw new Error('host failed'); return h.send(req) } })
    }
    return s
  }
  return { ctx, log, session, lists }
}
const warn = (s) => s.authConflictWarning.value
;(async () => {
  const out = {}, C1 = { token_source: 'env', api_key_source: 'env' }, C2 = { token_source: 'profile', api_key_source: 'env' }, K1 = 'auth:' + JSON.stringify(C1)
  const h = host(), p1 = page(h)
  const a = p1.session(C1)
  out.aFirst = warn(a); await tick()
  out.aAsked = p1.log.slice()
  a.dismissAuthConflictWarning(); await tick()
  out.aAfter = warn(a)
  out.aSent = p1.log.slice(1)
  out.hostKeys = h.keys()
  const n = p1.log.length, b = p1.session(C1)
  out.lists = p1.lists.length
  out.bSame = warn(b); await tick(); out.bAsked = p1.log.length - n
  warn(b); await tick(); out.bAskedOnce = p1.log.length - n
  out.bOther = warn(p1.session(C2))
  const p2 = page(h), c = p2.session(undefined)
  out.cEarly = warn(c); await tick()
  c.claudeConfig.value = { auth_conflict: C1 }
  out.cSame = warn(c); out.cOther = warn((() => { const s = p2.session(C2); return s })())
  out.cAsked = p2.log
  const h2 = host(), p3 = page(h2)
  out.otherWindow = warn(p3.session(C1)); await tick(); out.otherWindowAfter = warn(p3.session(C1))
  out.failed = []
  for (const mode of ['rejects', 'throws', 'none']) {
    const hh = host(), pf = page(hh, mode), s = pf.session(C1)
    const first = warn(s); await tick(); s.dismissAuthConflictWarning(); await tick()
    out.failed.push([mode, first.slice(0, 7), warn(s), warn(pf.session(C1)).slice(0, 7), hh.keys()])
  }
  const h3 = host()
  out.caps = {}
  for (let i = 0; i < 60; i++) await h3.send({ type: 'callboard_hide', key: 'k' + i })
  out.caps.count = h3.keys().length
  out.caps.last = (await h3.send({ type: 'callboard_hide', key: 'late' })).keys.length
  const h4 = host()
  out.long = []
  for (const key of ['x'.repeat(4000), 'y'.repeat(4001)]) out.long.push((await h4.send({ type: 'callboard_hide', key })).keys.map((k) => k.length))
  const h5 = host()
  out.bad = []
  for (const key of [7, null, {}, ['a'], true, undefined]) out.bad.push((await h5.send({ type: 'callboard_hide', key })).keys)
  out.noKey = await h5.send({ type: 'callboard_hide' })
  out.res = await h5.send({ type: 'callboard_hide', key: 'k' })
  out.stock = [await h5.send({ type: 'open_url', url: 'u' }), h5.opened]
  console.log(JSON.stringify(out))
})()
"""


class AuthBanner(Case):
    """The auth conflict banner: one optional piece, in webview/index.js (the warning and the dismiss) and in extension.js (the window's list of hidden keys)."""

    WEBJS = os.path.join("webview", "index.js")
    BAK = os.path.join("webview", "index.js.callboard-orig")
    VARIANTS = ((V327, JS330), (V328, JSB))

    def applied_ext(self, name, variant=V327, names=JS330, raw=None, web=None):
        web = web if web is not None else dict(WEB, **{"index.js": PIE_JS.format(**names)})
        ext = self.make(variant, name=name, raw=raw, web=web)
        self.run_script(ext, "--apply")
        return ext

    def test_the_warning_the_dismiss_and_the_host_case_go_in_once_and_undo_takes_them_out(self):
        for variant, names in self.VARIANTS:
            web = dict(WEB, **{"index.js": PIE_JS.format(**names)})
            ext = self.make(variant, name="auth" + names["cb"], web=web)
            orig_js, orig_main = slurp(os.path.join(ext, self.WEBJS)), self.js(ext)
            self.run_script(ext, "--apply")
            self.assertEqual((self.rc, self.out.count("warning")), (0, 0), self.out)
            new, main = slurp(os.path.join(ext, self.WEBJS)), self.js(ext)
            self.assertEqual((self.marker(ext)["authbanner"], slurp(os.path.join(ext, self.BAK))), (True, orig_js))
            self.assertEqual((new.count(b"globalThis.cbHide??="), new.count(b"globalThis.cbHide?.add(this,"), new.count(b"callboard_hide")), (1, 1, 1))
            self.assertEqual((main.count(b'case"callboard_hide":'), main.index(b'case"callboard_hide":') < main.index(b'case"open_url":')), (1, True), "a case of the request switch")
            self.assertEqual((main.count(b'case"callboard_folder":'), main.count(b'case"callboard_run":'), main.count(b'case"open_url":')), (1, 1, 1), "the pill's and the run button's cases and the stock one stay")
            self.reads_patched(ext)
            self.run_script(ext, "--undo")
            self.assertEqual((self.rc, slurp(os.path.join(ext, self.WEBJS)), sorted(os.listdir(ext)), self.js(ext)), (0, orig_js, STOCK, orig_main))

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_a_dismissal_hides_the_same_conflict_in_every_later_chat_of_the_window_and_only_that_conflict(self):
        for variant, names in self.VARIANTS:
            ext = self.applied_ext("run" + names["cb"], variant, names)
            p = subprocess.run(["node", "-e", AUTH_RUNNER, os.path.join(ext, self.WEBJS), os.path.join(ext, "extension.js")], capture_output=True, text=True, timeout=60)
            self.assertEqual(p.returncode, 0, p.stderr)
            got = json.loads(p.stdout)
            k1 = 'auth:{"token_source":"env","api_key_source":"env"}'
            self.assertTrue(got["aFirst"].startswith("warning "), "a conflict nobody dismissed shows as stock does")
            self.assertEqual(got["aAsked"], [{"type": "callboard_hide"}], "the first evaluation of a session's warning asks the host for the list, with no key")
            self.assertEqual((got["aAfter"], got["aSent"], got["hostKeys"]), (None, [{"type": "callboard_hide", "key": k1}], [k1]), "the dismiss sends the key, the host keeps it")
            self.assertEqual((got["bSame"], got["bOther"].startswith("warning ")), (None, True), "a new chat of the same page hides the same conflict at once and shows another")
            self.assertEqual((got["bAsked"], got["bAskedOnce"]), (1, 1), "a session asks once, however often its warning is read")
            self.assertEqual((got["cEarly"], got["cSame"], got["cOther"].startswith("warning ")), (None, None, True), "a new page asks the host before the config arrives, so the banner does not flash; another conflict shows")
            self.assertEqual(got["cAsked"], [{"type": "callboard_hide"}] * 2, "one ask per session")
            self.assertEqual((got["otherWindow"].startswith("warning "), got["otherWindowAfter"].startswith("warning ")), (True, True), "another window's host knows nothing")
            self.assertEqual(got["lists"], 1, "the page's list of hidden keys is one signal, made with the page's own signal constructor")
            for mode, first, after, other, keys in got["failed"]:
                self.assertEqual((first, after, other, keys), ("warning", None, "warning", []), "%s: a failed request leaves the warning shown in every other chat; the session's own dismiss still hides it there" % mode)

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_host_case_keeps_at_most_50_string_keys_of_at_most_4000_characters_and_answers_with_the_list(self):
        for variant, names in self.VARIANTS:
            ext = self.applied_ext("host" + names["cb"], variant, names)
            p = subprocess.run(["node", "-e", AUTH_RUNNER, os.path.join(ext, self.WEBJS), os.path.join(ext, "extension.js")], capture_output=True, text=True, timeout=60)
            self.assertEqual(p.returncode, 0, p.stderr)
            got = json.loads(p.stdout)
            self.assertEqual(got["caps"], {"count": 50, "last": 50}, "the 51st and later keys are ignored")
            self.assertEqual(got["long"], [[4000], [4000]], "4000 characters are kept, 4001 are not")
            self.assertEqual(got["bad"], [[]] * 6, "a key that is not a string is ignored")
            self.assertEqual((got["noKey"], got["res"]), ({"type": "callboard_hide_response", "keys": []}, {"type": "callboard_hide_response", "keys": ["k"]}), "a request with no key is a read")
            self.assertEqual(got["stock"], [{"type": "open_url_response"}, ["u"]], "the stock case still answers")

    def test_a_missing_or_doubled_anchor_or_token_costs_only_the_auth_banner(self):
        js = PIE_JS.format(**JS330)
        raw = build(V327)
        auth = js[js.index("class Auth"):]
        cases = {
            "warning": (dict(WEB, **{"index.js": js.replace("authConflictWarning=je(", "authConflictWarning2=je(")}), raw, "auth banner warning (no match)"),
            "doubled warning": (dict(WEB, **{"index.js": js + auth}), raw, "auth banner warning (2 matches)"),
            "dismiss": (dict(WEB, **{"index.js": js.replace("dismissAuthConflictWarning()", "dismissAuthConflict()")}), raw, "auth banner dismiss (no match)"),
            "doubled dismiss": (dict(WEB, **{"index.js": js + auth[auth.index("dismissAuthConflictWarning"):]}), raw, "auth banner dismiss (2 matches)"),
            "no connection": (dict(WEB, **{"index.js": js.replace("getConnection()", "getConn()")}), raw, "the webview lacks .getConnection()"),
            "no sendRequest": (dict(WEB, **{"index.js": js.replace("sendRequest(", "send(")}), raw, "the webview lacks .sendRequest("),
            "already there": (WEB, raw + b";var x='callboard_hide'", "the file already contains callboard_hide"),
        }
        for label, (web, main, why) in cases.items():
            ext = self.make(V327, name="miss" + label.replace(" ", ""), raw=main, web=web)
            before = snap(ext)
            self.run_script(ext)
            self.assertEqual((self.rc, self.out.splitlines()[0]), (0, "unpatched-patchable 2.1.328"), label)
            self.assertIn("warning: the auth conflict banner would be left out (%s)" % why, self.out, label)
            self.assertEqual(snap(ext), before, label)
            self.run_script(ext, "--apply")
            self.assertEqual((self.rc, self.out.splitlines()[0]), (0, "patched 2.1.328"), label)
            self.assertIn("warning: the auth conflict banner is not in (%s)" % why, self.out, label)
            marker = self.marker(ext)
            self.assertEqual(marker["authbanner"], False, label)
            self.assertEqual((marker["cwd"], marker["width"], marker["groups"], marker["adddir"]), (True, True, True, True), label)
            self.assertEqual(slurp(os.path.join(ext, self.WEBJS)).count(b"cbHide"), 0, label)
            self.assertEqual(self.js(ext).count(b'case"callboard_hide":'), 0, label)
            self.run_script(ext)
            self.assertIn("warning: the auth conflict banner is not in this patch.", self.out, label)

    def test_a_missing_or_doubled_request_switch_anchor_costs_the_auth_banner_too(self):
        for label, raw, count in (("missing", build(V327).replace(b'case"open_url"', b'case"open_urx"'), 0), ("doubled", None, 2)):
            main = raw if raw is not None else build(V327).replace(b'case"x":return 2', b'case"x":return 2;case"open_url":return await this.openURL(e.request.url)')
            ext = self.make(V327, name="host" + label, raw=main)
            self.run_script(ext, "--apply")
            self.assertEqual((self.rc, self.out.splitlines()[0]), (0, "patched 2.1.328"), label)
            self.assertIn("warning: the auth conflict banner is not in (hide handler anchor (%s))" % ("no match" if count == 0 else "2 matches"), self.out, label)
            marker = self.marker(ext)
            self.assertEqual((marker["authbanner"], marker["run"], marker["pill"], marker["pie"], marker["groups"]), (False, False, False, True, True), label)
            self.assertNotIn(b"cbHide", slurp(os.path.join(ext, self.WEBJS)), label)

    def test_an_install_from_before_the_auth_banner_reads_outdated_and_update_brings_it_in(self):
        ext = self.make(V327, name="old")
        orig_js = slurp(os.path.join(ext, self.WEBJS))
        self.older(ext, AUTH_WARNING_ANCHOR=rb"no such code")
        self.assertEqual(self.marker(ext)["authbanner"], False)
        self.assertNotIn(b"cbHide", slurp(os.path.join(ext, self.WEBJS)))
        self.reads_outdated_then_updates(ext, "the auth conflict banner is not in")
        self.assertEqual((self.marker(ext)["authbanner"], slurp(os.path.join(ext, self.BAK))), (True, orig_js))
        self.assertEqual(slurp(os.path.join(ext, self.WEBJS)).count(b"globalThis.cbHide??="), 1)
        self.assertEqual(self.js(ext).count(b'case"callboard_hide":'), 1)
        self.reads_patched(ext)
        self.run_script(ext, "--undo")
        self.assertEqual((self.rc, slurp(os.path.join(ext, self.WEBJS)), sorted(os.listdir(ext))), (0, orig_js, STOCK))


# Words a one-byte break must not touch: a changed keyword no longer parses.
KEYWORDS = set(b"""async await break case catch class const continue debugger default delete do else export extends finally for function get if import in
instanceof let new of return set static super switch this throw try typeof var void while with yield""".split())


def one_byte_breaks(mod, raw, web):
    """For each anchor of each piece, once, a one-byte change of the shipped files inside the bytes that anchor matches: (the pieces with that anchor, label,
    broken extension.js, broken webview script, the fields that must be left out). Those are the pieces with the anchor and every piece that needs one of
    them. Letters flip case (not in a keyword) and a `;` goes in after a `}`; the first change that leaves out exactly those fields and still parses is used.
    An anchor with no such break fails: its pieces cannot be left out on their own."""
    pieces, stock = mod.PIECES, {"ext": raw, "web": web[1]}
    needs = {f: set(n) for f, _, n, _ in pieces}
    edits = {f: parts()[0] for f, _, _, parts in pieces}
    # The bytes each piece's anchors match in the shipped files: a change there leaves that piece out too.
    spans = {f: [(fl, range(o.start(), o.end())) for fl, _, pat, _ in edits[f] for o in [re.search(pat, stock[fl])] if o] for f in edits}
    done = set()
    for i, (field, _, _, _) in enumerate(pieces):
        mod.PIECES = pieces[:i]
        new, _, new_js = mod.patched(raw, web)
        mod.PIECES = pieces
        seen = {"ext": new, "web": web[1] if new_js is None else new_js}
        for file, label, pat, rep in edits[field]:
            if pat in done:
                seen[file] = re.sub(pat, rep, seen[file])
                continue
            done.add(pat)
            m = re.search(pat, seen[file])
            if len(re.findall(pat, stock[file])) == 1:
                start = re.search(pat, stock[file]).start()
            else:  # an anchor in what an earlier piece put in (the restore fix's): found in the shipped file by the bytes before it
                start = next(stock[file].index(pre) + len(pre) for pre in (seen[file][max(0, m.start() - k):m.start()] for k in (8, 16, 32, 64, 128, 256, 512))
                             if stock[file].count(pre) == 1)
            shift = m.start() - start
            owners = {f for f in edits if any(e[2] == pat for e in edits[f])}
            want = set(owners)
            while True:
                more = {f for f in needs if f not in want and needs[f] & want}
                if not more:
                    break
                want |= more
            found = None
            others = [r for f in spans if f not in want for fl, r in spans[f] if fl == file]
            # The match and the bytes around it that a lookbehind or a lookahead reads (the add-dir option is one name, its context a lookahead).
            for p in range(start, start + len(m.group(0)) + 200):
                if any(p in r for r in others):
                    continue
                c, word = stock[file][p:p + 1], re.search(rb"[\w$]*\Z", stock[file][max(0, p - 64):p + 1]).group(0) + re.match(rb"[\w$]*", stock[file][p + 1:p + 65]).group(0)
                for change in ([b";"] if c == b"}" else []) + ([c.swapcase()] if c.isalpha() and word not in KEYWORDS else []):
                    broken = stock[file][:p] + (c + change if change == b";" else change) + stock[file][p + 1:]
                    text = seen[file][:p + shift] + (c + change if change == b";" else change) + seen[file][p + shift + 1:]
                    if len(re.findall(pat, text)) == 1:
                        continue
                    b = dict(stock, **{file: broken})
                    left = mod.patched(b["ext"], (web[0], b["web"]))[1]
                    if {f for f, why in left.items() if why} == want and parses(b[file]):
                        found = (owners, label, b["ext"], b["web"], want)
                        break
                if found:
                    break
            if not found:
                raise AssertionError("no one-byte break of %s (%s) leaves out only %s" % (label, field, sorted(want)))
            yield found
            seen[file] = re.sub(pat, rep, seen[file])


def parses(code):
    with tempfile.NamedTemporaryFile(suffix=".js") as f:
        f.write(code)
        f.flush()
        return subprocess.run(["node", "--check", f.name], capture_output=True, timeout=120).returncode == 0


class EachPiece(Case):
    """Every piece goes in or is left out on its own: a one-byte break of any of its anchors leaves out that piece and the pieces that need it, and the rest goes in."""

    def breaks_on_their_own(self, raw, web, pkg):
        self.settings('{"plugintitle":"hide"}')  # every piece is built, the chosen one too
        mod = load_module()
        seen = []
        for owners, label, broken, broken_js, want in one_byte_breaks(mod, raw, web):
            seen += owners
            ext = os.path.join(self.t, "b%d" % len(os.listdir(self.t)))
            os.makedirs(os.path.join(ext, "webview"))
            for path, data in (("extension.js", broken), ("webview/index.js", broken_js), ("webview/index.css", web[0]), ("package.json", json.dumps(pkg).encode())):
                with open(os.path.join(ext, path), "wb") as f:
                    f.write(data)
            self.run_script(ext, "--apply")
            self.assertEqual((self.rc, self.out.splitlines()[0].split()[0]), (0, "patched"), "%s: %s" % (label, self.out + self.err))
            marker = self.marker(ext)
            self.assertEqual({f for f, _, _, _ in mod.PIECES if marker[f] is not True}, want, label)
            self.assertEqual(self.out.count("warning:"), len(want), label)
            for path in ("extension.js", "webview/index.js"):
                p = subprocess.run(["node", "--check", os.path.join(ext, path)], capture_output=True, text=True, timeout=120)
                self.assertEqual(p.returncode, 0, "%s: %s %s" % (label, path, p.stderr))
            self.run_script(ext, "--undo")
            self.assertEqual((self.rc, self.js(ext), slurp(os.path.join(ext, "webview", "index.js"))), (0, broken, broken_js), label)
        self.assertEqual(sorted(set(seen)), sorted(f for f, _, _, _ in mod.PIECES), "every piece was broken")

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_a_one_byte_break_of_any_anchor_of_the_stand_in_leaves_out_only_its_piece(self):
        self.breaks_on_their_own(build(V327), (WEB["index.css"].encode(), WEB["index.js"].encode()), PKG)

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_a_one_byte_break_of_any_anchor_of_an_installed_claude_extension_leaves_out_only_its_piece(self):
        """On a copy of the newest installed Claude Code extension (its shipped files, from the backups when it is patched); the install is not changed."""
        found = sorted(glob.glob(os.path.join(EXTENSIONS, "anthropic.claude-code-*")))
        if not found:
            self.skipTest("no installed Claude Code extension")
        d = found[-1]
        orig = lambda p: slurp(os.path.join(d, p + ".callboard-orig")) if os.path.isfile(os.path.join(d, p + ".callboard-orig")) else slurp(os.path.join(d, p))
        self.breaks_on_their_own(orig("extension.js"), (slurp(os.path.join(d, "webview", "index.css")), orig("webview/index.js")), json.loads(slurp(os.path.join(d, "package.json"))))

    def test_a_renamed_member_leaves_out_only_the_commands_that_call_it(self):
        for member, out in ((b"archiveSessions(", {"archive"}), (b"toggleRemoteControl(", {"remote"}), (b"persistGroupsFromHost(", {"groups", "archive", "unfile"})):
            raw = build(V327).replace(member, member.replace(b"(", b"X("))
            ext, marker = self.applied(raw, name="member%d" % len(os.listdir(self.t)))
            self.assertEqual({f for f, v in marker.items() if v is False}, out, member)
            self.assertIn("lacks %s" % member.decode(), self.out)

    # The patch of Claude Code 2.1.332's shipped files with every piece applied.
    V332 = {"original_sha256": "29af37a51d50eb222d35ee7dd1485aec2508d30eb1dcd71b30c8cf488d4481d9", "patched_sha256": "d7b6de0fec997294c3718b56c9c50781d632df9c9f17db78ce4ebcf4b879167a",
            "web_original_sha256": "1f9884c4943be26ff4c3ca16b6d46db6879df5d203111a8bf07fc64f51df9420", "web_patched_sha256": "84531edd8933cd16adebb6b1be8c792c732e96edfaf42361d2aebd4b8a04e8cc"}

    def test_the_patch_of_2_1_332_has_the_pinned_hashes(self):
        """On a copy of an installed 2.1.332 whose shipped files are the ones above; the install is not changed. Every piece went in, the pie, its tooltip
        and the pill among them, with the same bytes: a piece silently left out fails here."""
        src = None
        for d in glob.glob(os.path.join(EXTENSIONS, "anthropic.claude-code-2.1.332-*")):
            pick = lambda p: os.path.join(d, p + ".callboard-orig") if os.path.isfile(os.path.join(d, p + ".callboard-orig")) else os.path.join(d, p)
            if os.path.isfile(pick("extension.js")) and hashlib.sha256(slurp(pick("extension.js"))).hexdigest() == self.V332["original_sha256"]:
                src = d, pick
        if src is None:
            self.skipTest("no installed Claude Code 2.1.332")
        d, pick = src
        ext = os.path.join(self.t, "v332")
        os.makedirs(os.path.join(ext, "webview"))
        for path, source in (("extension.js", pick("extension.js")), ("package.json", os.path.join(d, "package.json")), ("webview/index.css", os.path.join(d, "webview", "index.css")), ("webview/index.js", pick("webview/index.js"))):
            shutil.copy(source, os.path.join(ext, path))
        self.run_script(ext, "--apply")
        self.assertEqual((self.rc, self.out.count("warning")), (0, 0), self.out + self.err)
        marker = self.marker(ext)
        self.assertEqual({k: marker[k] for k in self.V332}, self.V332)
        self.assertEqual(hashlib.sha256(slurp(os.path.join(ext, "webview", "index.js"))).hexdigest(), self.V332["web_patched_sha256"])
        mod = load_module()
        self.assertEqual({k: v for k, v in marker.items() if k not in self.V332}, {"patch": 1, **{f: True for f, _, _, _ in mod.pieces()}})


class Refusals(Case):
    def test_not_a_claude_extension_folder(self):
        for pkg in ({"name": "other", "publisher": "Anthropic", "version": "1.0.0"}, {"name": "claude-code", "publisher": "x", "version": "1.0.0"},
                    {"name": "claude-code", "publisher": "Anthropic", "version": "latest"}):
            ext = self.make(V327, name="n%d" % len(os.listdir(self.t)), pkg=pkg)
            for flag in ("--apply", "--undo"):
                self.assertUnchanged(ext, flag)
                self.assertEqual(self.rc, 1)

    def test_links_are_refused(self):
        link = os.path.join(self.t, "link")
        os.symlink(self.ext, link)
        self.run_script(link)
        self.assertEqual(self.rc, 1)
        other = os.path.join(self.t, "other.js")
        shutil.move(os.path.join(self.ext, "extension.js"), other)
        os.symlink(other, os.path.join(self.ext, "extension.js"))
        self.assertUnchanged(self.ext, "--apply")
        self.assertEqual(self.rc, 1)
        self.assertEqual(slurp(other), build(V327))

    def test_a_fifo_in_place_of_a_file_is_refused_and_does_not_hang(self):
        os.unlink(os.path.join(self.ext, "extension.js"))
        os.mkfifo(os.path.join(self.ext, "extension.js"))
        p = subprocess.run([PY, "-I", SCRIPT, self.ext], capture_output=True, text=True, timeout=20)
        self.assertEqual(p.returncode, 1)

    def test_a_missing_folder_and_a_missing_file(self):
        self.run_script(os.path.join(self.t, "none"))
        self.assertEqual(self.rc, 1)
        os.unlink(os.path.join(self.ext, "extension.js"))
        self.run_script(self.ext)
        self.assertEqual(self.rc, 1)

    def test_usage(self):
        for args in ([], [self.ext, "--apply", "--undo"], [self.ext, "--force"], [self.ext, self.ext]):
            self.run_script(*args)
            self.assertEqual(self.rc, 2, args)


class StrictHelpers(unittest.TestCase):
    """The webview runs as an ES module, so in strict mode: each page helper must evaluate there with every name it assigns declared. The page runners
    above evaluate in sloppy mode, where an assignment to an undeclared name passes, so this checks each helper on its own."""

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_each_helper_runs_in_strict_mode(self):
        mod = load_module()
        helpers = {"pill": mod.PILL_HELPER, "role": mod.ROLE_HELPER, "run": mod.RUN_HELPER, "hide": mod.HIDE_HELPER % b"((v)=>({value:v}))"}
        for name, code in helpers.items():
            src = b'"use strict";globalThis.r=' + code + b';if(!globalThis.r)throw new Error("no helper")'
            p = subprocess.run(["node", "-e", src.decode()], capture_output=True, text=True, timeout=60)
            self.assertEqual(p.returncode, 0, name + ": " + p.stderr[-400:])


if __name__ == "__main__":
    unittest.main()
