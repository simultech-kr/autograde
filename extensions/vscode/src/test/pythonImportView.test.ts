import assert from "node:assert/strict";
import { mkdir, mkdtemp, readFile, readdir, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import * as path from "node:path";
import test, { type TestContext } from "node:test";
import type { Uri } from "vscode";
import { writeWorkspaceMarker } from "../bundle";
import { pythonImportHtml } from "../pythonImportMarkup";

const before = "# 현재 코드\r\npass\r\n";
const after = "# 연습본\nprint(42)\n";
const file = (fsPath: string) => ({fsPath, scheme: "file", authority: "", query: "", fragment: ""});
type FileUri = ReturnType<typeof file>;
type Handler = (input: unknown) => Promise<void>;
class Range {
  constructor(readonly start: number, readonly end: number) {}
}

class Panel {
  visible = true;
  disposed = false;
  private close!: () => void;
  private changed!: () => void;
  receive!: Handler;
  webview = {html: "", onDidReceiveMessage: (handler: Handler) => { this.receive = handler; }};
  onDidDispose(fn: () => void) { this.close = fn; }
  onDidChangeViewState(fn: () => void) { this.changed = fn; }
  dispose() { this.disposed = true; this.webview.html = ""; this.close(); }
  reveal() { this.visible = true; this.changed(); }
  hide() { this.visible = false; this.changed(); }
  message(action: string) {
    const nonce = /<script nonce="([^"]+)"/.exec(this.webview.html)?.[1];
    assert.ok(nonce);
    return {action, nonce};
  }
}

function createHost(root: string, source: FileUri) {
  const forbidden: string[] = [], notices: string[] = [];
  const document = {
    uri: file(path.join(root, "main.py")), version: 1, isClosed: false, isDirty: false, text: before,
    getText() { return this.text; }, positionAt(offset: number) { return offset; },
    async save() { forbidden.push("save"); return true; },
  };
  const control = {
    selection: [source] as FileUri[] | undefined, picks: 0, panels: [] as Panel[],
    onPick: async () => {}, onShow: async () => {}, onAcquire: () => {}, onValidate: async () => {},
    edits: [] as {range: Range; text: string}[], undo: [] as unknown[], editAllowed: true,
  };
  const workspace = {
    isTrusted: true, textDocuments: [document],
    async openTextDocument(uri: FileUri) { assert.deepEqual(uri, document.uri); return document; },
  };
  const window = {
    async showOpenDialog(options: Record<string, unknown>) {
      assert.equal(options.canSelectMany, false);
      assert.deepEqual(options.filters, {Python:["py"]});
      control.picks++;
      await control.onPick();
      return control.selection;
    },
    createWebviewPanel(_id: string, _name: string, _column: number, options: Record<string, unknown>) {
      assert.equal(options.enableCommandUris, false);
      assert.equal(options.retainContextWhenHidden, false);
      assert.deepEqual(options.localResourceRoots, []);
      const panel = new Panel();
      control.panels.push(panel);
      return panel;
    },
    async showTextDocument(doc: typeof document, options: {preview: boolean}) {
      assert.equal(doc, document); assert.equal(options.preview, false);
      await control.onShow();
      return {document, async edit(build: (edits: {replace(range: Range, text: string): void}) => void, undo: unknown) {
        control.undo.push(undo);
        build({replace(range, text) { control.edits.push({range, text}); }});
        return control.editAllowed;
      }};
    },
    showInformationMessage(text: string) { notices.push(text); },
  };
  return {window, workspace, control, document, notices, forbidden};
}

let host: ReturnType<typeof createHost>;
const stub = {
  Range, ViewColumn: {One: 1},
  Uri: {joinPath: (uri: FileUri, name: string) => ({...uri, fsPath: path.join(uri.fsPath, name)})},
  get workspace() { return host.workspace; },
  get window() { return host.window; },
  commands: {async executeCommand(command: string) { host.forbidden.push(command); }},
};
interface Loader { _load(name: string, parent: unknown, main: boolean): unknown }
const loader = require("node:module") as Loader, original = loader._load;
const {PythonImportView} = (() => {
  loader._load = function(name, parent, main) { return name === "vscode" ? stub : original.call(this, name, parent, main); };
  try { return require("../pythonImportView") as typeof import("../pythonImportView"); }
  finally { loader._load = original; }
})();

async function fixture(t: TestContext) {
  const base = await mkdtemp(path.join(tmpdir(), "ag-import-view-"));
  t.after(() => rm(base, {recursive:true, force:true}));
  const root = path.join(base, "lab"), source = file(path.join(base, "main (1).py"));
  const scope = {rootPath:root, folder:file(root) as Uri, baseUrl:"https://school.test", generation:1,
    assignmentId:"lab-a", scheme:"file", authority:"", title:"실습", course:"Python"};
  await mkdir(root);
  await writeWorkspaceMarker(root, {schemaVersion:1, serviceBaseUrl:scope.baseUrl, assignmentId:scope.assignmentId});
  host = createHost(root, source);
  const {document, workspace, control, forbidden} = host;
  await writeFile(document.uri.fsPath, before);
  await writeFile(source.fsPath, after);
  t.mock.method(globalThis, "fetch", async () => { forbidden.push("fetch"); throw new Error("unexpected network"); });
  const state = {scope: scope as typeof scope | undefined};
  const view = new PythonImportView({
    currentScope: () => state.scope,
    validateRoot: async folder => {assert.equal(folder, root); await control.onValidate();},
    runExclusive: async action => {control.onAcquire(); await action();},
  });
  t.after(() => { view.dispose(); assert.deepEqual(forbidden, []); });
  const open = async () => {
    await view.show();
    const panel = control.panels.at(-1);
    assert.ok(panel && !panel.disposed);
    return panel;
  };
  return {view, open, state, scope, root, source, document, workspace, control, target:document.uri.fsPath};
}

test("only a confirmed review replaces the entire editor in one undo step, without saving, running or submitting", async t => {
  const {open, view, control, target, root, source} = await fixture(t);
  const review = await open();
  assert.match(review.webview.html, /main \(1\)\.py/);
  assert.doesNotMatch(review.webview.html, /https:\/\/school\.test|fetch\(|command:|localStorage|setState/);
  assert.ok(!review.webview.html.includes(root));
  assert.deepEqual(control.edits, []);
  await view.show();
  assert.equal(control.picks, 1);
  // Opening main.py in the same column hides the webview during the accepted edit.
  control.onShow = async () => { review.hide(); };
  const apply = review.message("apply");
  const pending = review.receive(apply);
  await review.receive(apply);
  await review.receive(review.message("choose"));
  await pending;
  await review.receive(apply);
  assert.deepEqual(control.edits, [{range:new Range(0, before.length), text:after}]);
  assert.deepEqual(control.undo, [{undoStopBefore:true, undoStopAfter:true}]);
  assert.equal(control.picks, 1);
  assert.ok(review.disposed && !view.focusPendingReview());
  assert.match(host.notices.at(-1)!, /실행 취소.*별도.*공식 제출/);
  assert.equal(await readFile(target, "utf8"), before);
  assert.equal(await readFile(source.fsPath, "utf8"), after);
  assert.deepEqual((await readdir(root)).sort(), [".autograde", "main.py"]);
});

test("same-name downloads from a different exercise warn before comparison and allow an explicit override", async t => {
  const {open, document, target, source, control} = await fixture(t);
  document.text = "def summary(records):\n    return []\n";
  const answer = "def missing_numbers(roster, scans):\n    return sorted(set(roster) - set(scans))\n";
  await writeFile(target, document.text);
  await writeFile(source.fsPath, answer);
  const panel = await open();
  const html = panel.webview.html;
  // An aria-label on the note would replace the actual explanation on the Apply button.
  assert.match(html, /<aside id="lesson-warning" role="note">\s*<strong>다른 과제의 답안인지 확인하세요\./);
  assert.match(html, /<code>summary<\/code>.*<code>missing_numbers<\/code>/);
  assert.ok(html.indexOf('<aside id="lesson-warning"') < html.indexOf('<div class="compare">'));
  assert.match(html, /<footer><button id="choose">다른 파일 선택<\/button><button id="apply" aria-describedby="lesson-warning">현재 과제에 적용/);
  assert.deepEqual(control.edits, []);
  await panel.receive(panel.message("apply"));
  assert.deepEqual(control.edits, [{range: new Range(0, document.text.length), text: answer}]);
  assert.equal(await readFile(target, "utf8"), document.text);
});

test("all ten workshop exercises and the bicycle exercise are distinguishable without running Python", () => {
  const names = ["booking", "longest_run", "visits", "winner", "normalize", "missing_numbers",
    "rank_teams", "panel_totals", "edit", "summary", "rental_fee"];
  const preview = {nonce: "x", filename: "main.py", title: "실습"};
  for (const original of names) {
    for (const incoming of names) {
      const html = pythonImportHtml({...preview, before: `def ${original}(x): pass`,
        after: `# Start here\n"문자열 # ' "  # """\ndef\t${incoming} (x): return x`});
      assert.equal(html.includes('<aside id="lesson-warning"'), original !== incoming);
    }
  }
});

test("unknown, ambiguous, nested, commented and quoted functions do not change the normal review", () => {
  const preview = {nonce: "x", filename: "main.py", title: "실습"};
  const main = "def edit(commands): pass";
  for (const other of [
    "def custom_task(x): return x",
    "# def summary(records): pass\nclass MyTask:\n    def normalize(self): pass",
    'r"""\ndef visits(records): pass\n"""',
    "text = '''\ndef rank_teams(teams): pass\n'''",
    "def summary(records): pass\ndef booking(seats, people, minutes): pass",
    "def normalize_label(label): pass",
    "def missing_numbers(roster, scans):\n    '''unterminated",
  ]) {
    for (const html of [pythonImportHtml({...preview, before: main, after: other}),
      pythonImportHtml({...preview, before: other, after: main})]) {
      assert.doesNotMatch(html, /다른 과제의 답안인지|aria-describedby="lesson-warning"/);
      assert.match(html, /<footer><button id="apply">main.py에 적용/);
    }
  }
});

test("picker cancellation, identical code, choosing another file, and cancelling review make no edits", async t => {
  const {view, open, source, target, control} = await fixture(t);
  control.selection = undefined;
  await view.show();
  control.selection = [file(target)];
  await view.show();
  assert.equal(control.panels.length, 0);
  assert.match(host.notices.at(-1)!, /같은 코드/);
  control.selection = [source];
  const original = await open();
  const old = original.message("apply");
  const second = file(path.join(path.dirname(source.fsPath), "second.py"));
  await writeFile(second.fsPath, "print(99)");
  control.selection = [second];
  await original.receive(original.message("choose"));
  const fresh = control.panels.at(-1)!;
  assert.ok(original.disposed && !fresh.disposed);
  assert.match(fresh.webview.html, /second\.py/);
  assert.doesNotMatch(fresh.webview.html, /print\(42\)/);
  await original.receive(old);
  await fresh.receive(old);
  await fresh.receive(fresh.message("cancel"));
  assert.ok(!view.focusPendingReview());
  assert.equal(await readFile(target, "utf8"), before);
  assert.deepEqual(control.edits, []);
});

test("hidden and stale reviews reject replayed actions, paths, commands and forged messages", async t => {
  const {open, view, control} = await fixture(t);
  const panel = await open(), old = panel.message("apply");
  panel.hide();
  assert.equal(panel.webview.html, "");
  await panel.receive(old);
  assert.ok(view.focusPendingReview());
  const msg = panel.message("apply");
  assert.notEqual(msg.nonce, old.nonce);
  for (const invalid of [old, {}, null, [msg], {...msg, action:"submit"}, {...msg, path:"main.py"},
    {...msg, code:"print(99)"}, {...msg, command:"autograde.submitCurrentCommit"}, {...msg, nonce:""}]) {
    await panel.receive(invalid);
  }
  assert.deepEqual(control.edits, []);
  assert.ok(!panel.disposed);
});

test("the picker requires workspace trust, a matching folder and one same-environment file", async t => {
  const {view, workspace, control, state, scope, source} = await fixture(t);
  workspace.isTrusted = false;
  await assert.rejects(view.show(), /신뢰/);
  workspace.isTrusted = true;
  state.scope = undefined;
  await assert.rejects(view.show(), /과제 폴더/);
  state.scope = {...scope, rootPath:path.dirname(scope.rootPath)};
  await assert.rejects(view.show(), /변경/);
  assert.equal(control.picks, 0);
  state.scope = scope;
  for (const invalid of [[source, source], [{...source, scheme:"https"}], [{...source, authority:"other"}],
    [{...source, query:"private"}], [{...source, fragment:"x"}]]) {
    control.selection = invalid;
    await assert.rejects(view.show(), /같은 환경/);
  }
  control.selection = [source];
  control.onPick = async () => {state.scope = {...scope, generation:2};};
  await assert.rejects(view.show(), /변경/);
  assert.equal(control.panels.length, 0);
});

test("a changed login, server, assignment, workspace or trust closes the old comparison", async t => {
  const {open, view, state, scope, workspace, control} = await fixture(t);
  for (const replacement of [undefined, {...scope, generation:2}, {...scope, assignmentId:"lab-b"},
    {...scope, rootPath:path.dirname(scope.rootPath)}, {...scope, baseUrl:"https://other.test"}]) {
    state.scope = scope;
    const panel = await open(), msg = panel.message("apply");
    state.scope = replacement;
    view.reconcile();
    assert.ok(panel.disposed);
    await panel.receive(msg);
  }
  state.scope = scope;
  const panel = await open();
  workspace.isTrusted = false;
  await panel.receive(panel.message("apply"));
  assert.ok(panel.disposed);
  assert.deepEqual(control.edits, []);
});

test("WSL requires the same distribution for the selected file and the editor", async t => {
  const {view, open, source, document, scope, state, control} = await fixture(t);
  const wsl = {scheme:"vscode-remote", authority:"wsl+Ubuntu"};
  state.scope = {...scope, ...wsl, folder:{...scope.folder, ...wsl} as Uri};
  document.uri = {...document.uri, ...wsl};
  control.selection = [{...source, ...wsl, authority:"wsl+Other"}];
  await assert.rejects(view.show(), /같은 환경/);
  control.selection = [{...source, ...wsl}];
  const panel = await open();
  await panel.receive(panel.message("apply"));
  assert.equal(control.edits.length, 1);
});

test("queued file reselection cannot open a picker for the next student", async t => {
  const {open, state, scope, control} = await fixture(t);
  const panel = await open();
  control.onAcquire = () => { state.scope = {...scope, generation:2}; };
  await panel.receive(panel.message("choose"));
  assert.ok(panel.disposed);
  assert.equal(control.picks, 1);
  assert.deepEqual(control.edits, []);
});

test("unsaved work blocks the picker as well as a previously confirmed comparison", async t => {
  const {view, open, document, control} = await fixture(t);
  document.isDirty = true;
  await assert.rejects(view.show(), /저장하지 않은/);
  assert.equal(control.picks, 0);
  document.isDirty = false;
  const panel = await open();
  document.isDirty = true;
  await assert.rejects(panel.receive(panel.message("apply")), /저장하지 않은/);
  assert.deepEqual(control.edits, []);
  assert.ok(panel.disposed);
});

test("both the original and main.py are rechecked by raw bytes even after equivalent newline changes", async t => {
  const {open, source, target, control} = await fixture(t);
  for (const [filename, content] of [[source.fsPath, after], [target, before]] as const) {
    const panel = await open();
    await writeFile(filename, "\uFEFF" + content.replace(/\r?\n/g, "\n"));
    await assert.rejects(panel.receive(panel.message("apply")), /변경/);
    assert.ok(panel.disposed);
    await writeFile(filename, content);
  }
  assert.deepEqual(control.edits, []);
});

for (const change of ["version", "dirty", "closed", "text", "session", "trust", "source", "target", "panel"] as const) {
  test("applying stops if the editor opens during a change to " + change, async t => {
    const {open, workspace, state, scope, source, target, document, control} = await fixture(t);
    const panel = await open();
    control.onShow = async () => {
      switch (change) {
        case "version": document.version++; break;
        case "dirty": document.isDirty = true; break;
        case "closed": document.isClosed = true; break;
        case "text": document.text = "my newer buffer"; break;
        case "session": state.scope = {...scope, generation:2}; break;
        case "trust": workspace.isTrusted = false; break;
        case "source": await writeFile(source.fsPath, "print('new')"); break;
        case "target": await writeFile(target, "# newer work"); break;
        case "panel": panel.dispose(); break;
      }
    };
    await assert.rejects(panel.receive(panel.message("apply")), /변경/);
    assert.deepEqual(control.edits, []);
    assert.ok(panel.disposed);
    assert.deepEqual(host.notices, []);
  });
}

test("a revoked root or editor refusal does not report success or save a fallback copy", async t => {
  const {open, target, control} = await fixture(t);
  const first = await open();
  control.onValidate = async () => { throw new Error("root revoked"); };
  await assert.rejects(first.receive(first.message("apply")), /root revoked/);
  assert.deepEqual(control.edits, []);
  control.onValidate = async () => {};
  const second = await open();
  control.editAllowed = false;
  await assert.rejects(second.receive(second.message("apply")), /편집 권한/);
  assert.ok(second.disposed);
  assert.deepEqual(host.notices, []);
  assert.equal(await readFile(target, "utf8"), before);
});
