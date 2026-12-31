import assert from "node:assert/strict";
import { randomBytes } from "node:crypto";
import { lstat, mkdir, mkdtemp, readFile, realpath, rm, writeFile } from "node:fs/promises";
import * as os from "node:os";
import * as path from "node:path";
import test from "node:test";
import type { ExtensionContext } from "vscode";
import * as actualApi from "../api";
import * as classroom from "../classroomCommands";
import * as actualDiscovery from "../serverDiscovery";
import { SHARED_AUTH_USED, SHARED_SESSION_MARKER } from "../sharedLearningSession";
import type { Assignment, SubmissionSummary } from "../types";
import {sha256Hex, writeWorkspaceMarker} from "../bundle";

interface Loader { _load(name: string, parent: {filename?: string}, main: boolean): unknown }
const loader = require("node:module") as Loader, originalLoad = loader._load;
const noOp = () => {}, disposable = () => ({dispose: noOp});
const commands = new Map<string, (...args: unknown[]) => unknown>();
const ui = {choice: undefined as string | undefined, quits: 0, exports: 0, signins: 0, claims: 0,
  choices: [] as (string | undefined)[],
  revoked: 0, warnings: [] as string[], warningDetails: [] as string[], information: [] as string[], errors: [] as string[], workspace: "", exportRoot: "",
  failRevoke: false, assignments: [] as Assignment[], inspected: "", serverOrigin: "https://test.invalid", homeForms: [] as unknown[],
  configuration: {} as Record<string, {defaultValue?: unknown; globalValue?: unknown; workspaceValue?: unknown}>,
  configurationReads: [] as string[], scannedProfiles: [] as actualDiscovery.TrustedDiscoveryServer[][],
  studentKey: "20211001", identityReads: 0, identityError: false,
  changeStudentOnSubmit: false, submittedRepositories: [] as number[],
  materialRoot: undefined as (() => string) | undefined, contentRoot: undefined as (() => string) | undefined};
let homeInputs: {claim(code: string, expectedServer: string): Promise<void>; configureServer(address: string): Promise<void>};
class Tokens {
  public loggedIn = false; public generation = 0;
  public hasSession = async () => this.loggedIn;
  public getSessionGeneration = () => this.generation;
  public clear = async () => {this.loggedIn = false; this.generation++;};
}
let tokens: Tokens;
let readHome: () => {assignment?: Assignment};
let teacherSubmit: (guard?: () => void) => Promise<classroom.ClassroomCommandResponse>;
let bundleTest: {
  response: "lost" | "ack" | "refused" | "mismatch" | "changed" | "blocked" | "lost then blocked";
  expected?: (string | null | undefined)[];
  onPrompt?: () => Promise<void>;
  confirm?: string;
  prompts?: string[][];
  promptDetail?: string;
  keys: string[];
  sending: (string | undefined)[];
  viewed: string[];
  historyReads: number;
  failRead?: "history" | "submission";
  lookup?: (task: string, key: string) => ReturnType<actualApi.AutogradeClient["lookupBundleReceipt"]>;
  newer?: SubmissionSummary;
  receipt?: SubmissionSummary;
  replayed?: boolean;
  afterAck?: () => Promise<Assignment[]>;
  pendingLookup?: () => Promise<Assignment[]>;
  replaceMonitor?: () => void;
} | undefined;
class Client {
  constructor(public transport: {getBaseUrl(): string}, public tokens: Tokens) { }
  public getBaseUrl = () => this.transport.getBaseUrl();
  public getAssignments = async () => {
    const lookup = bundleTest?.pendingLookup;
    if (!lookup || !bundleTest) return ui.assignments;
    bundleTest.pendingLookup = undefined;
    return lookup();
  };
  public submitBundle = async (id: string, archive: Uint8Array, key: string,
      options?: Parameters<actualApi.AutogradeClient["submitBundle"]>[3]) => {
    const fake = bundleTest!;
    options?.assertCurrent?.();
    fake.expected?.push(options?.expectedLatest);
    fake.keys.push(key);
    fake.sending.push(readHome().assignment?.receiptCheck);
    fake.receipt = {id: "bsub_new", state: "queued", assignmentId: id, sourceSize: archive.byteLength,
      receivedAt: "2026-09-01T00:00:00Z", sourceDigest: "sha256:" + sha256Hex(archive)};
    if (fake.response === "lost") throw new actualApi.ApiError("sensitive transport", 0, "network_error");
    if (fake.response === "changed") throw new actualApi.ApiError("stale", 409, "submission_changed");
    if (fake.response === "blocked" || fake.response === "lost then blocked") {
      throw new actualApi.SubmissionProtectionError(
        new actualApi.ApiError("sensitive", 400, "invalid_expected_latest"), fake.response === "lost then blocked");
    }
    if (fake.response === "refused") throw new actualApi.ApiError("제출 마감", 403, "closed");
    if (fake.response === "mismatch") return {...fake.receipt, assignmentId: "other"};
    fake.pendingLookup = fake.afterAck;
    return {...fake.receipt, replayed: fake.replayed};
  };
  public lookupBundleReceipt = (task: string, key: string) =>
    bundleTest?.lookup?.(task, key) ?? Promise.resolve({kind: "legacy"});
  public getSubmission = async () => {
    if (bundleTest?.failRead === "submission") throw new actualApi.ApiError("sensitive", 503);
    return bundleTest!.newer ?? bundleTest!.receipt!;
  };
  public getSubmissionHistory = async () => {
    bundleTest!.historyReads++;
    if (bundleTest?.failRead === "history") throw new actualApi.ApiError("sensitive", 503);
    const current = bundleTest!.receipt!;
    const row = {...current, sourceDigest: current.sourceDigest?.slice(7)};
    return {submissions: [row, {...row, id: "bsub_previous"}], hasMore: false};
  };
  public submit = async (_assignment: string, repository: number) => {
    ui.submittedRepositories.push(repository);
    return {id: "submission-1", state: "accepted"};
  };
  public getAuthenticatedStudentKey = async () => {ui.identityReads++; if (ui.identityError) throw new Error("identity unavailable"); return ui.studentKey;};
  public revokeCurrentSession = async () => {ui.revoked++; if (ui.failRevoke) throw new Error("offline"); await this.tokens.clear();};
}
class View {
  public clear = noOp; public dispose = noOp; public reconcile = noOp; public show = async () => {}; public refresh = noOp;
  public cancel = noOp; public start = noOp; public select = noOp;
}
class Emitter {
  public event = () => disposable(); public fire = noOp; public dispose = noOp;
}
const uri = (fsPath: string) => ({scheme: "file", authority: "", fsPath, path: fsPath, toString: () => `file://${fsPath}`});
const vscode = {
  CancellationError: class extends Error {},
  env: {appName: "Autograde IDE", remoteName: undefined},
  Uri: {file: uri, joinPath: (base: {fsPath: string}, ...parts: string[]) => uri(path.join(base.fsPath, ...parts)), parse: uri},
  EventEmitter: Emitter, TreeItem: class {}, ThemeIcon: class {}, MarkdownString: class {appendText() {return this;} appendMarkdown() {return this;}},
  TreeItemCollapsibleState: {None: 0, Collapsed: 1}, StatusBarAlignment: {Left: 1}, ProgressLocation: {Notification: 1},
  commands: {registerCommand: (id: string, callback: (...args: unknown[]) => unknown) => {commands.set(id, callback); return disposable();},
    executeCommand: async (id: string, ...args: unknown[]) => {if (id === "workbench.action.quit") {ui.quits++; return;} return commands.get(id)?.(...args);}},
  workspace: {isTrusted: true, workspaceFile: undefined, textDocuments: [],
    get workspaceFolders() {return [{uri: uri(ui.workspace), name: "공용 실습", index: 0}];},
    getConfiguration: () => ({
      get: (name: string, fallback: unknown) => {
        const value = ui.configuration[name];
        return value ? value.workspaceValue ?? value.globalValue ?? value.defaultValue ?? fallback : typeof fallback === "string" ? "https://test.invalid" : fallback;
      },
      inspect: (name: string) => {ui.configurationReads.push(name); return {key: `autograde.${name}`, ...ui.configuration[name]};},
    }),
    onDidChangeTextDocument: disposable, onDidSaveTextDocument: disposable, onDidChangeWorkspaceFolders: disposable, onDidGrantWorkspaceTrust: disposable,
    onDidChangeConfiguration: disposable, registerTextDocumentContentProvider: disposable},
  languages: {createDiagnosticCollection: () => ({dispose: noOp, clear: noOp})},
  window: {activeTextEditor: undefined, onDidChangeActiveTextEditor: disposable, tabGroups: {all: []},
    createTreeView: () => ({dispose: noOp, onDidChangeSelection: disposable}),
    createOutputChannel: () => ({dispose: noOp, clear: noOp, hide: noOp}),
    createStatusBarItem: () => ({dispose: noOp, show: noOp, hide: noOp}),
    showQuickPick: async (items: unknown[]) => items[0],
    showInformationMessage: async (message: string, options?: {detail?: string}, ...choices: string[]) => {
      ui.information.push(message);
      if (bundleTest && choices.length) {
        bundleTest.prompts?.push(choices);
        bundleTest.promptDetail = options?.detail;
        await bundleTest.onPrompt?.();
        if (bundleTest.confirm && choices.includes(bundleTest.confirm)) return bundleTest.confirm;
      }
      if (message.includes("현재 commit을 제출")) {
        if (ui.changeStudentOnSubmit) tokens.generation++;
        return "제출";
      }
      return undefined;
    },
    showWarningMessage: async (message: string, options?: {detail?: string}) => {ui.warnings.push(message); ui.warningDetails.push(options?.detail ?? ""); return ui.choices.length ? ui.choices.shift() : ui.choice;},
    showErrorMessage: async (message: string) => {ui.errors.push(message); return undefined;},
    withProgress: async (_options: unknown, task: (progress: unknown, cancellation: unknown) => Promise<unknown>) =>
      task({report: noOp}, {isCancellationRequested: false, onCancellationRequested: disposable})},
};
const api = {...actualApi,
  HttpTransport: class {public getBaseUrl = () => ui.serverOrigin;},
  TokenManager: class extends Tokens {constructor() {super(); tokens = this;}}, AutogradeClient: Client,
};
const replacements: Record<string, unknown> = {
  "./api": api,
  "./serverDiscovery": {...actualDiscovery, ServerDiscoveryController: class extends actualDiscovery.ServerDiscoveryController {
    constructor(options: ConstructorParameters<typeof actualDiscovery.ServerDiscoveryController>[0]) {
      // Activation exercises real trust/configuration logic without sending multicast from the test runner.
      super({...options, scan: async profiles => {ui.scannedProfiles.push([...profiles]); return [];}});
    }
  }},
  "./auth": {AuthenticationController: class {
    constructor(private client: Client, _version: string, private changed: (value: boolean) => void | Promise<void>) {}
    async signIn() {ui.signins++; this.client.tokens.loggedIn = true; this.client.tokens.generation++; await this.changed(true);}
    async signOut() {await this.client.tokens.clear(); await this.changed(false); return true;}
  }},
  "./assignmentClaim": {AssignmentClaimController: class {
    constructor(private client: Client, _version: string, private redeemed: (id?: string) => Promise<void>) {}
    async redeem() {ui.claims++; this.client.tokens.loggedIn = true; this.client.tokens.generation++; await this.redeemed(ui.assignments[0]?.id); return true;}
  }},
  "./git": {GitPreflightError: class extends Error {}, cloneRepository: async (_url: string, target: string) => {await mkdir(target);},
    inspectRepository: async (root: string) => {
      ui.inspected = root;
      if (ui.assignments[0]?.repository?.githubRepositoryId) return {
        branch: "main", remoteRef: "refs/heads/main", headSha: "a".repeat(40),
        remoteUrl: ui.assignments[0]?.repository?.cloneUrl,
      };
      throw new Error("synthetic inspection stop");
    }},
  "./connectionMonitor": {CHECK_SERVER_CONNECTION_COMMAND: "autograde.checkServerConnection", ServerConnectionMonitor: View},
  "./assignmentDocumentView": {ASSIGNMENT_DOCUMENT_SCHEME: "autograde-assignment", AssignmentDocumentView: View},
  "./submissionResultMonitor": {SubmissionResultMonitor: class {
    private revision = 0;
    public cancel = () => { this.revision++; };
    public begin = () => {
      const current = ++this.revision;
      if (bundleTest) bundleTest.replaceMonitor = this.cancel;
      return {isCurrent: () => current === this.revision};
    };
    public start = (_scope: unknown, options: {submission: SubmissionSummary}) => bundleTest?.viewed.push(options.submission.id);
  }},
  "./examModeView": {ExamModeView: View}, "./studentMaterialsView": {StudentMaterialsView: class extends View {
    constructor(_client: unknown, options: {managedDirectory: () => string}) {super(); ui.materialRoot = options.managedDirectory;}
  }},
  "./contentSyncView": {CONTENT_SYNC_COMMAND: "autograde.syncContent", ContentSyncView: class extends View {
    constructor(_client: unknown, options: {cacheRoot: () => string}) {super(); ui.contentRoot = options.cacheRoot;}
  }},
  "./learningHomeView": {LearningHomeView: class extends View {
    constructor(state: typeof readHome, callbacks: typeof homeInputs) {super(); homeInputs = callbacks; readHome = state;}
    override show = async (form?: unknown) => {ui.homeForms.push(form);};
  }},
  "./classroomActivity": {ClassroomActivityReporter: class extends View {record = noOp; getCommandContext() {return undefined;}}, classroomEnvironment: () => undefined},
  "./classroomCommands": {...classroom, ClassroomCommands: class extends View {
    constructor(...args: ConstructorParameters<typeof classroom.ClassroomCommands>) {
      super();
      const execute = args[3];
      teacherSubmit = (guard = noOp) => execute({
        command_id: "cmd_fixture", kind: "save_submit", message: "제출 요청", assignment_id: "lab",
        status: "received", created_by: "faculty", expires_at: "2027-01-01T00:00:00Z",
      }, guard, new AbortController().signal);
    }
  }},
  "./learningExportView": {LEARNING_EXPORT_COMMAND: "autograde.exportLearning", LearningExportView: class extends View {
    constructor(_client: unknown, private options: {currentWorkspace(): {rootPath: string} | undefined}) {super();}
    override show = async () => {ui.exports++; ui.exportRoot = this.options.currentWorkspace()?.rootPath ?? "";};
  }},
};
loader._load = function(name, parent, main) {
  if (name === "vscode") return vscode;
  if (parent.filename?.endsWith(`${path.sep}extension.js`) && name in replacements) return replacements[name];
  return originalLoad.call(this, name, parent, main);
};
const extension = require("../extension") as typeof import("../extension");
loader._load = originalLoad;

async function fixture(used = false, cleanupMode: "on_exit" | "next_start" = "on_exit") {
  bundleTest = undefined;
  ui.changeStudentOnSubmit = false; ui.submittedRepositories = [];
  commands.clear(); Object.assign(ui, {choice: undefined, choices: [], quits: 0, exports: 0, signins: 0, claims: 0, revoked: 0, warnings: [], warningDetails: [], information: [], errors: [], failRevoke: false, assignments: [], inspected: "", serverOrigin: "https://test.invalid", homeForms: [],
    configuration: {"discovery.enabled": {defaultValue: false}}, configurationReads: [], scannedProfiles: [], studentKey: "20211001", identityReads: 0, identityError: false, materialRoot: undefined, contentRoot: undefined});
  const parent = await mkdtemp(path.join(await realpath(os.tmpdir()), "ag-lifecycle-test-"));
  const id = randomBytes(12).toString("hex"), root = path.join(parent, `e-${id}`), workspace = path.join(root, "workspace");
  await mkdir(root, {mode: 0o700}); await mkdir(workspace, {mode: 0o700}); await mkdir(path.join(root, "materials"), {mode: 0o700});
  const stat = await lstat(root);
  await writeFile(path.join(root, SHARED_SESSION_MARKER), JSON.stringify({schema: 1, sessionId: id, root, rootDev: stat.dev,
    rootIno: stat.ino, launcherPid: process.pid, phase: "running", cleanupMode}), {mode: 0o600});
  if (used) await writeFile(path.join(root, SHARED_AUTH_USED), JSON.stringify({schema: 1, sessionId: id, authenticated: true}), {mode: 0o600});
  const settings = {AUTOGRADE_LEARNING_LIFETIME: "shared", AUTOGRADE_SESSION_ROOT: root, AUTOGRADE_SESSION_ID: id, AUTOGRADE_SESSION_CLEANUP_MODE: cleanupMode,
    AUTOGRADE_LEARNER_WORKSPACE: workspace, AUTOGRADE_LEARNER_MATERIALS: path.join(root, "materials"), AUTOGRADE_DISCOVERY_PROFILE_PATH: ""};
  const old = Object.fromEntries(Object.keys(settings).map(key => [key, process.env[key]])); Object.assign(process.env, settings); ui.workspace = workspace;
  const context = {subscriptions: [] as {dispose(): void}[], secrets: {delete: async () => {}},
    globalState: {get: () => undefined, update: async () => {}}, extension: {packageJSON: {version: "test"}}, globalStorageUri: uri(path.join(root, "storage"))} as unknown as ExtensionContext;
  const dispose = async () => {for (const item of context.subscriptions) item.dispose(); for (const [key, value] of Object.entries(old)) {
    if (value === undefined) delete process.env[key]; else process.env[key] = value;
  } await rm(parent, {recursive: true, force: true});};
  try {await extension.activate(context); for (let i = 0; i < 20; i++) await Promise.resolve();}
  catch (error) {await dispose(); throw error;}
  return {root, workspace, dispose, command: async (id: string) => {await commands.get(id)?.(); for (let i = 0; i < 20; i++) await Promise.resolve();}};
}

test("activated commands keep a lost reply separate from a previous score through refresh, inspection and replay", async () => {
  const f = await fixture();
  try {
    await homeInputs.claim("AK1-2345-6789-ABCD", ui.serverOrigin);
    const folder = path.join(f.workspace, ui.studentKey, "lab");
    await mkdir(folder);
    await writeWorkspaceMarker(folder, {schemaVersion: 1, serviceBaseUrl: ui.serverOrigin, assignmentId: "lab"});
    await writeFile(path.join(folder, "answer.cpp"), "int main() {}");
    const old = {id: "bsub_previous", state: "published", score: 100, maxScore: 100};
    ui.assignments = [{id: "lab", title: "기초", ready: true, deliveryMode: "bundle", latestSubmission: old}];
    const fake = bundleTest = {response: "lost", keys: [], viewed: [], sending: [], historyReads: 0,
      confirm: "본인 작업물 확인 후 제출"} as NonNullable<typeof bundleTest>;
    await f.command("autograde.submitCurrentCommit");
    assert.match(ui.errors.join(" "), /접수 여부 확인/);
    assert.doesNotMatch(ui.errors.join(" "), /sensitive/);
    assert.deepEqual(fake.sending, ["sending"]);
    await f.command("autograde.refreshAssignments");
    assert.equal(readHome().assignment?.receiptCheck, "uncertain");
    assert.deepEqual(fake.viewed, []);
    fake.confirm = "이 기록의 결과 보기";
    await f.command("autograde.viewLatestResult");
    assert.equal(fake.historyReads, 1);
    assert.deepEqual(fake.viewed, ["bsub_new"]);
    assert.equal(readHome().assignment?.receiptCheck, "uncertain");
    await f.command("autograde.submitCurrentCommit"); // Did not choose a replay.
    assert.equal(fake.keys.length, 1);
    fake.confirm = "같은 요청으로 다시 보내기";
    fake.response = "refused";
    await f.command("autograde.submitCurrentCommit");
    assert.equal(readHome().assignment?.receiptCheck, "uncertain");
    fake.response = "ack";
    fake.afterAck = async () => ui.assignments.map(item => ({...item, latestSubmission: fake.receipt}));
    await f.command("autograde.submitCurrentCommit");
    assert.equal(fake.keys.length, 3);
    assert.equal(new Set(fake.keys).size, 1);
    assert.equal(readHome().assignment?.receiptCheck, undefined);
    assert.equal(readHome().assignment?.latestSubmission?.id, "bsub_new");
    assert.deepEqual(fake.viewed, ["bsub_new", "bsub_new"]);
  } finally {bundleTest = undefined; await f.dispose();}
});

for (const action of ["viewLatestResult", "submitCurrentCommit"]) for (const scenario of [
  "latest", "historical", "not yet committed", "outage", "newer outage", "legacy outage",
  "wrong size", "wrong prior", "newer changed", "other session", "replaced monitor",
]) {
  test(`${action} checks a lost acknowledgement without another POST: ${scenario}`, async () => {
    const f = await fixture();
    try {
      await homeInputs.claim("AK1-2345-6789-ABCD", ui.serverOrigin);
      const folder = path.join(f.workspace, ui.studentKey, "lab");
      await mkdir(folder);
      await writeWorkspaceMarker(folder, {schemaVersion: 1, serviceBaseUrl: ui.serverOrigin, assignmentId: "lab"});
      await writeFile(path.join(folder, "answer.cpp"), "int main() {}");
      const prior = {id: "bsub_previous", assignmentId: "lab", state: "published", score: 100, maxScore: 100};
      ui.assignments = [{id: "lab", title: "기초", ready: true, deliveryMode: "bundle", latestSubmission: prior}];
      const fake = bundleTest = {response: "lost", keys: [], viewed: [], sending: [], historyReads: 0,
        confirm: "본인 작업물 확인 후 제출"} as NonNullable<typeof bundleTest>;
      await f.command("autograde.submitCurrentCommit");
      assert.equal(readHome().assignment?.receiptCheck, "uncertain");
      fake.prompts = [];
      const inspect = scenario === "not yet committed" || scenario === "legacy outage";
      fake.confirm = inspect ? "접수 여부 확인" : "같은 요청으로 다시 보내기";
      if (scenario === "newer outage") fake.failRead = "submission";
      if (scenario === "legacy outage") fake.failRead = "history";
      if (scenario === "latest") {
        await writeFile(path.join(folder, "answer.cpp"), "int main() { return 1; }");
        fake.confirm = "변경한 답안 새로 제출";
      }
      const requests: string[][] = [];
      fake.lookup = async (task, key) => {
        requests.push([task, key]);
        if (scenario === "not yet committed") return {kind: "pending"};
        if (scenario === "legacy outage") return {kind: "legacy"};
        if (scenario === "outage") throw new actualApi.ApiError("sensitive", 503, "receipt_unavailable");
        if (scenario === "other session") tokens.generation++;
        if (scenario === "replaced monitor") fake.replaceMonitor!();
        const submission = scenario === "wrong size" ? {...fake.receipt!, sourceSize: -1} : fake.receipt!;
        if (scenario === "historical") fake.newer = {...prior, id: "bsub_other", score: 45};
        const latestId = scenario === "wrong prior" ? prior.id :
          (scenario === "historical" || scenario.startsWith("newer")) ? "bsub_other" : submission.id;
        return {kind: "confirmed", submission, latestId};
      };
      await f.command("autograde." + action);
      const recheck = action === "submitCurrentCommit" && inspect;
      assert.deepEqual(requests, Array(recheck ? 2 : 1).fill(["lab", fake.keys[0]]));
      assert.deepEqual(fake.prompts, recheck ? [["접수 여부 확인", "같은 요청으로 다시 보내기"]] : []);
      assert.equal(fake.keys.length, 1);
      assert.equal(fake.historyReads, scenario === "legacy outage" ? 1 : 0);
      const resolved = scenario === "latest" || scenario === "historical";
      assert.deepEqual(fake.viewed, resolved ? ["bsub_new"] : []);
      assert.equal(readHome().assignment?.receiptCheck, resolved ? undefined : "uncertain");
      assert.equal(readHome().assignment?.latestSubmission?.id, scenario === "historical" ? "bsub_other" :
        scenario === "latest" ? "bsub_new" : prior.id);
      const log = [...ui.errors, ...ui.information, ...ui.warnings].join(" ");
      assert(!log.includes(fake.keys[0]!));
      assert(!log.includes("sensitive"));
      if (!resolved) assert(!log.includes("bsub_new"));
      if (scenario.endsWith("outage")) assert.match(ui.warnings.join(" "), /다시 보내지 않았습니다.*연결이 복구/);
      if (scenario === "latest" && action === "submitCurrentCommit") assert.match(log, /수정한 내용이 있다면 따로 제출/);
    } finally {bundleTest = undefined; await f.dispose();}
  });
}

for (const scenario of ["new admission", "replay", "automatic retry", "lookup failure",
  "concurrent refresh", "replaced monitor", "changed session"]) {
  test("confirmed receipt and latest submission stay separate: " + scenario, async () => {
    const f = await fixture();
    try {
      await homeInputs.claim("AK1-2345-6789-ABCD", ui.serverOrigin);
      const folder = path.join(f.workspace, ui.studentKey, "lab");
      await mkdir(folder);
      await writeWorkspaceMarker(folder, {schemaVersion: 1, serviceBaseUrl: ui.serverOrigin, assignmentId: "lab"});
      await writeFile(path.join(folder, "answer.cpp"), "int main() {}");
      const task = {id: "lab", title: "기초", ready: true, deliveryMode: "bundle"};
      const prior = {id: "bsub_previous", assignmentId: "lab", state: "published", score: 100, maxScore: 100};
      const other = {...prior, id: "bsub_other_window", score: 60};
      ui.assignments = [{...task, latestSubmission: prior}];
      const fake = bundleTest = {response: "lost", keys: [], viewed: [], sending: [], historyReads: 0,
        confirm: "본인 작업물 확인 후 제출"} as NonNullable<typeof bundleTest>;
      if (scenario !== "automatic retry") {
        await f.command("autograde.submitCurrentCommit");
        assert.equal(readHome().assignment?.receiptCheck, "uncertain");
        fake.confirm = "같은 요청으로 다시 보내기";
      }
      if (scenario === "new admission") {
        fake.lookup = async () => ({kind: "pending"});
      }
      fake.response = "ack";
      fake.replayed = scenario !== "new admission";
      let lookups = 0;
      fake.afterAck = async () => {
        lookups++;
        if (scenario === "lookup failure") throw new Error("sensitive service failure");
        if (scenario === "changed session") tokens.generation++;
        if (scenario === "replaced monitor") fake.replaceMonitor!();
        if (scenario === "concurrent refresh") {
          ui.assignments = [{...task, latestSubmission: other}];
          await f.command("autograde.refreshAssignments");
        }
        return [{...task, latestSubmission: scenario === "replay" || scenario === "automatic retry" ? other : fake.receipt}];
      };
      await f.command("autograde.submitCurrentCommit");
      assert.equal(lookups, scenario === "new admission" ? 0 : 1);
      assert.equal(fake.keys.length, scenario === "automatic retry" ? 1 : 2);
      assert.equal(new Set(fake.keys).size, 1);
      assert.deepEqual(fake.viewed, scenario === "new admission" ? ["bsub_new"] : []);
      if (scenario === "changed session") {
        assert.doesNotMatch([...ui.warnings, ...ui.information].join(" "), /bsub_new/);
        return;
      }
      assert.equal(readHome().assignment?.receiptCheck, undefined);
      const keepOther = ["replay", "automatic retry", "concurrent refresh"].includes(scenario);
      assert.equal(readHome().assignment?.latestSubmission?.id, keepOther ? other.id : "bsub_new");
      if (scenario === "lookup failure") {
        assert.match(ui.warnings.join(" "), /bsub_new.*최신 제출 여부/);
        assert.doesNotMatch([...ui.warnings, ...ui.errors].join(" "), /sensitive/);
      }
    } finally {bundleTest = undefined; await f.dispose();}
  });
}

test("a mismatched receipt cannot activate old results and modified files require separate consent", async () => {
  const f = await fixture();
  try {
    await homeInputs.claim("AK1-2345-6789-ABCD", ui.serverOrigin);
    const folder = path.join(f.workspace, ui.studentKey, "lab");
    await mkdir(folder);
    await writeWorkspaceMarker(folder, {schemaVersion: 1, serviceBaseUrl: ui.serverOrigin, assignmentId: "lab"});
    const code = path.join(folder, "answer.cpp");
    await writeFile(code, "int main() {}");
    ui.assignments = [{id: "lab", title: "기초", ready: true, deliveryMode: "bundle"}];
    const fake = bundleTest = {response: "mismatch", keys: [], viewed: [], sending: [], historyReads: 0,
      confirm: "본인 작업물 확인 후 제출"} as NonNullable<typeof bundleTest>;
    await f.command("autograde.submitCurrentCommit");
    assert.equal(readHome().assignment?.receiptCheck, "uncertain");
    assert.deepEqual(fake.viewed, []);
    await writeFile(code, "int main() { return 1; }");
    fake.confirm = "같은 요청으로 다시 보내기";
    await f.command("autograde.submitCurrentCommit");
    assert.equal(fake.keys.length, 1);
    fake.confirm = "변경한 답안 새로 제출";
    fake.response = "ack";
    await f.command("autograde.submitCurrentCommit");
    assert.equal(new Set(fake.keys).size, 2);
    assert.equal(readHome().assignment?.receiptCheck, undefined);
    assert.deepEqual(fake.viewed, ["bsub_new"]);
  } finally {bundleTest = undefined; await f.dispose();}
});

for (const scenario of ["teacher submit", "teacher cancel", "teacher withdrawn", "teacher pending duplicate",
    "teacher published duplicate", "student interrupted duplicate", "teacher interrupted duplicate",
    "student interrupted web", "teacher interrupted web", "student interrupted new", "teacher interrupted new",
    "student interrupted stale",
    "teacher unresolved", "teacher lost", "teacher stale", "teacher expired",
    "teacher blocked", "student blocked", "teacher lost then blocked", "blocked replay", "stale replay",
    "student remote change", "student local change", "out-of-order refresh", "open newest"] as const) {
  test("review the latest classroom receipt before any new upload: " + scenario, async () => {
    const f = await fixture();
    try {
      await homeInputs.claim("AK1-2345-6789-ABCD", ui.serverOrigin);
      const folder = path.join(f.workspace, ui.studentKey, "lab");
      await mkdir(folder);
      await writeWorkspaceMarker(folder, {schemaVersion: 1, serviceBaseUrl: ui.serverOrigin, assignmentId: "lab"});
      await writeFile(path.join(folder, "answer.cpp"), "int main() {}");
      const task = {id: "lab", title: "기초", ready: true, deliveryMode: "bundle"};
      ui.assignments = [task];
      await f.command("autograde.refreshAssignments");
      await f.command("autograde.openAssignment"); // Bind the folder before any submissions.
      const newer = {...task, latestSubmission: {id: "bsub_other", assignmentId: "lab", state: "published",
        score: 60, maxScore: 100}};
      const fake: NonNullable<typeof bundleTest> = bundleTest = {
        response: "ack", confirm: "본인 작업물 확인 후 제출", prompts: [], keys: [], viewed: [], sending: [],
        historyReads: 0, expected: [],
      };
      const unconfirmed = (error: unknown) => error instanceof classroom.ClassroomActionError &&
        error.resultCode === "submission_unconfirmed";
      switch (scenario) {
        case "teacher blocked":
        case "student blocked":
        case "teacher lost then blocked": {
          const uncertain = scenario === "teacher lost then blocked";
          fake.response = uncertain ? "lost then blocked" : "blocked";
          if (scenario === "student blocked") await f.command("autograde.submitCurrentCommit");
          else await assert.rejects(teacherSubmit(), unconfirmed);
          assert.deepEqual(fake.expected, [null]);
          assert.equal(fake.keys.length, 1);
          assert.equal(readHome().assignment?.receiptCheck, uncertain ? "uncertain" : undefined);
          assert.match(ui.errors.join(" "), /중복 접수.*교수자.*전산 담당자/);
          assert.doesNotMatch(ui.errors.join(" "), /sensitive/);
          assert.equal(ui.errors.join(" ").includes("접수 여부 확인"), uncertain);
          break;
        }
        case "stale replay":
        case "blocked replay": {
          const prior = scenario === "stale replay" ? "bsub_prior" : null;
          if (prior) ui.assignments = [{...newer, latestSubmission: {...newer.latestSubmission, id: prior}}];
          fake.response = "lost";
          await f.command("autograde.submitCurrentCommit");
          assert.equal(readHome().assignment?.receiptCheck, "uncertain");
          ui.assignments = [newer];
          ui.errors.length = 0;
          const checks: string[] = [];
          fake.lookup = async (_task, key) => {checks.push(key); return {kind: "pending"};};
          fake.confirm = "같은 요청으로 다시 보내기";
          fake.response = scenario === "stale replay" ? "changed" : "blocked";
          await f.command("autograde.submitCurrentCommit");
          assert.deepEqual(fake.expected, [prior, prior]);
          assert.equal(new Set(fake.keys).size, 1);
          assert.equal(readHome().assignment?.receiptCheck, "uncertain");
          if (scenario === "blocked replay") assert.match(ui.errors.join(" "), /교수자.*전산 담당자.*접수 여부 확인/);
          else assert.match(ui.warnings.join(" "), /제출 기록이 바뀌어 추가 접수하지 않았습니다/);
          await f.command("autograde.viewLatestResult");
          assert.deepEqual(checks, [fake.keys[0], fake.keys[0]]);
          assert.equal(fake.keys.length, 2);
          break;
        }
        case "open newest":
          await f.command("autograde.submitCurrentCommit");
          ui.assignments = [newer];
          await f.command("autograde.viewLatestResult");
          assert.deepEqual(fake.viewed, ["bsub_new", "bsub_other"]);
          assert.equal(readHome().assignment?.latestSubmission?.score, 60);
          assert.equal(fake.keys.length, 1);
          break;
        case "teacher submit":
          ui.assignments = [newer];
          assert.deepEqual(await teacherSubmit(), {status: "completed", result_code: "submission_received",
            result: {submission_id: "bsub_new"}});
          assert.deepEqual(fake.expected, ["bsub_other"]);
          break;
        case "teacher cancel":
          fake.confirm = undefined;
          assert.deepEqual(await teacherSubmit(), {status: "failed", result_code: "cancelled"});
          assert.equal(fake.keys.length, 0);
          break;
        case "teacher withdrawn":
          ui.assignments = [];
          await assert.rejects(teacherSubmit(), /scope_changed/);
          assert.deepEqual(fake.prompts, []);
          assert.equal(fake.keys.length, 0);
          break;
        case "student interrupted web":
        case "teacher interrupted web":
        case "student interrupted new":
        case "teacher interrupted new":
        case "student interrupted stale": {
          const teacher = scenario.startsWith("teacher");
          const resubmit = scenario.endsWith("new");
          const stale = scenario.endsWith("stale");
          await writeFile(path.join(folder, "main.py"), "print(42)\n");
          ui.assignments = [{...task, environmentPackage: "python-3.12", latestSubmission: {
            id: "bsub_web", state: "infra_failed", gradingInterrupted: true, assignmentId: task.id,
            receivedAt: "2026-09-01T00:00:00Z",
            ...(teacher ? {} : {sourceDigest: "sha256:" + "f".repeat(64), sourceSize: 123}),
          }}];
          fake.confirm = resubmit ? "현재 답안 새로 제출" : "기존 접수 확인";
          if (stale) fake.onPrompt = async () => {
            ui.assignments = [newer];
            await f.command("autograde.refreshAssignments");
          };
          if (!teacher) await f.command("autograde.submitCurrentCommit");
          else if (resubmit) assert.deepEqual(await teacherSubmit(), {status: "completed",
            result_code: "submission_received", result: {submission_id: "bsub_new"}});
          else await assert.rejects(teacherSubmit(), unconfirmed);
          assert.deepEqual(fake.prompts, [["기존 접수 확인", "현재 답안 새로 제출"]]);
          assert.match(fake.promptDetail!, /채점 중단 · 접수 유지 · 접수번호 bsub_web/);
          assert.match(fake.promptDetail!, /기존 답안과 현재 파일이 같은지 확인할 수 없습니다/);
          assert.doesNotMatch(ui.information.join(" "), /같은 답안이 이미/);
          assert.deepEqual(fake.expected, resubmit ? ["bsub_web"] : []);
          assert.deepEqual(fake.viewed, stale ? [] : [resubmit ? "bsub_new" : "bsub_web"]);
          assert.equal(fake.keys.length, resubmit ? 1 : 0);
          assert.equal(fake.historyReads, 0);
          if (stale) assert.match(ui.warnings.join(" "), /최근 제출이 변경/);
          break;
        }
        case "teacher pending duplicate":
        case "teacher published duplicate":
        case "student interrupted duplicate":
        case "teacher interrupted duplicate": {
          await f.command("autograde.submitCurrentCommit");
          const interrupted = scenario.includes("interrupted");
          ui.assignments = [{...task, latestSubmission: {...fake.receipt!,
            ...(interrupted ? {state: "infra_failed", gradingInterrupted: true} :
              {state: scenario === "teacher pending duplicate" ? "queued" : "published"})}}];
          fake.confirm = "기존 접수 확인";
          if (scenario === "student interrupted duplicate") await f.command("autograde.submitCurrentCommit");
          else await assert.rejects(teacherSubmit(), unconfirmed);
          assert.deepEqual(fake.prompts?.at(-1), ["기존 접수 확인", "같은 답안 새로 제출"]);
          assert.equal(fake.promptDetail?.includes("채점 중단 · 접수 유지 · 접수번호 bsub_new"), interrupted);
          assert.equal(fake.promptDetail?.includes("교수자에게 접수번호를 알려"), interrupted);
          assert.deepEqual(fake.expected, [null]);
          assert.deepEqual(fake.viewed, ["bsub_new", "bsub_new"]);
          break;
        }
        case "teacher unresolved":
          fake.response = "lost";
          await f.command("autograde.submitCurrentCommit");
          fake.lookup = async () => ({kind: "pending"});
          fake.confirm = "같은 요청으로 다시 보내기";
          await assert.rejects(teacherSubmit(), unconfirmed);
          assert.equal(fake.prompts?.length, 1);
          assert.equal(fake.keys.length, 1);
          assert.equal(readHome().assignment?.receiptCheck, "uncertain");
          break;
        case "teacher lost":
          fake.response = "lost";
          await assert.rejects(teacherSubmit(), unconfirmed);
          assert.equal(readHome().assignment?.receiptCheck, "uncertain");
          fake.lookup = async () => ({kind: "confirmed", submission: fake.receipt!, latestId: "bsub_new"});
          await f.command("autograde.viewLatestResult");
          assert.equal(readHome().assignment?.receiptCheck, undefined);
          assert.deepEqual(fake.viewed, ["bsub_new"]);
          assert.deepEqual(fake.expected, [null]);
          break;
        case "teacher expired": {
          let expired = false;
          fake.onPrompt = async () => { expired = true; };
          await assert.rejects(teacherSubmit(() => {
            if (expired) throw new classroom.ClassroomActionError("scope_changed");
          }), /scope_changed/);
          assert.equal(fake.keys.length, 0);
          break;
        }
        case "teacher stale":
        case "student remote change":
        case "student local change":
          fake.onPrompt = async () => {
            ui.assignments = [newer];
            if (scenario === "student local change") await f.command("autograde.refreshAssignments");
          };
          fake.response = "changed";
          if (scenario === "teacher stale") await assert.rejects(teacherSubmit(), unconfirmed);
          else await f.command("autograde.submitCurrentCommit");
          assert.equal(fake.keys.length, scenario === "student local change" ? 0 : 1);
          assert.equal(readHome().assignment?.latestSubmission?.score, 60);
          assert.equal(readHome().assignment?.receiptCheck, undefined);
          assert.match(ui.warnings.join(" "), /제출 기록이 바뀌어 추가 접수하지 않았습니다/);
          break;
        case "out-of-order refresh":
          fake.pendingLookup = async () => {
            ui.assignments = [newer];
            await f.command("autograde.refreshAssignments");
            return [task];
          };
          await f.command("autograde.refreshAssignments");
          assert.equal(readHome().assignment?.latestSubmission?.id, "bsub_other");
          assert.equal(fake.keys.length, 0);
          break;
      }
    } finally {bundleTest = undefined; await f.dispose();}
  });
}

test("actual activation keeps cancel and export-before-end separate from quitting or deleting local code", async () => {
  const f = await fixture(true);
  try {
    const code = path.join(f.workspace, "main.cpp"); await writeFile(code, "student code");
    await f.command("autograde.endLearningSession"); assert.equal(ui.quits, 0); assert.equal(ui.exports, 0);
    ui.choice = "먼저 내보내기"; await f.command("autograde.endLearningSession");
    assert.equal(ui.exports, 1); assert.equal(ui.exportRoot, f.workspace); assert.equal(ui.quits, 0);
    assert.equal(await readFile(code, "utf8"), "student code");
  } finally {await f.dispose();}
});

test("actual claim success locks reauthentication and account/address replacement for this shared session", async () => {
  const f = await fixture();
  try {
    await f.command("autograde.redeemAssignmentClaim"); assert.equal(ui.claims, 0);
    assert.ok(ui.homeForms.includes("claim"));
    await homeInputs.claim("AK1-2345-6789-ABCD", ui.serverOrigin); assert.equal(ui.claims, 1);
    assert.deepEqual(ui.errors, []);
    const binding = JSON.parse(await readFile(path.join(f.root, SHARED_AUTH_USED), "utf8"));
    assert.equal(binding.authenticated, true); assert.equal(binding.studentKey, "20211001");
    assert.equal(ui.identityReads, 1);
    assert.equal(ui.materialRoot?.(), path.join(f.root, "materials", "20211001"));
    assert.equal(ui.contentRoot?.(), path.join(f.root, "materials", "20211001"));
    await f.command("autograde.exportLearning"); assert.equal(ui.exportRoot, path.join(f.workspace, "20211001"));
    await f.command("autograde.redeemAssignmentClaim"); await f.command("autograde.signIn"); await f.command("autograde.configureServiceAddress");
    await assert.rejects(homeInputs.configureServer("https://other.invalid"), /새 IDE 세션/);
    assert.equal(ui.claims, 1); assert.equal(ui.signins, 0); assert.match(ui.errors.join(" "), /새 IDE 세션/);
  } finally {await f.dispose();}
});

test("actual reload blocks authentication but allows own code export and full IDE shutdown while offline", async () => {
  const f = await fixture(true);
  try {
    await f.command("autograde.redeemAssignmentClaim"); await f.command("autograde.signIn");
    assert.equal(ui.claims, 0); assert.equal(ui.signins, 0);
    await f.command("autograde.exportLearning"); assert.equal(ui.exportRoot, f.workspace);
    tokens.loggedIn = true; ui.failRevoke = true; ui.choice = "실습 종료";
    ui.choices = ["실습 종료", "미저장 변경 폐기 선택", "미저장 변경을 폐기하고 종료"];
    await f.command("autograde.signOut");
    assert.equal(ui.revoked, 1); assert.equal(tokens.loggedIn, false); assert.equal(ui.quits, 1);
    // The actual process supervisor, not extension deactivation, owns deletion.
    extension.deactivate(); assert.equal((await lstat(f.workspace)).isDirectory(), true);
  } finally {await f.dispose();}
});

test("next_start actual lifecycle explains deferred file cleanup while revoking login and quitting", async () => {
  const f = await fixture(false, "next_start");
  try {
    assert.match(ui.information.join(" "), /코드·자료는 다음 IDE 실행 시 정리/);
    await homeInputs.claim("AK1-2345-6789-ABCD", ui.serverOrigin);
    await writeFile(path.join(f.workspace, "main.cpp"), "local work retained until launcher cleanup");
    ui.choices = ["실습 종료", "미저장 변경 폐기 선택", "미저장 변경을 폐기하고 종료"];
    await f.command("autograde.endLearningSession");
    assert.equal(ui.revoked, 1); assert.equal(tokens.loggedIn, false); assert.equal(ui.quits, 1);
    assert.match(ui.warningDetails.join(" "), /코드·자료는 다음 IDE 실행 시 정리/);
    assert.doesNotMatch(ui.warningDetails.join(" "), /지금 종료하면 로컬 코드|창 닫기·강제 종료도 로컬 파일을 삭제/);
    assert.equal(await readFile(path.join(f.workspace, "main.cpp"), "utf8"), "local work retained until launcher cleanup");
  } finally {await f.dispose();}
});

test("shared Git claim and submit use the selected child repository, not the outer disposable workspace", async () => {
  const f = await fixture();
  try {
    ui.assignments = [{id: "git-1", title: "Git 과제", repository: {ready: true, name: "student-repo", cloneUrl: "https://github.com/example/student-repo.git"}}];
    await f.command("autograde.redeemAssignmentClaim");
    await homeInputs.claim("AK1-2345-6789-ABCD", ui.serverOrigin); assert.deepEqual(ui.errors, []);
    const repository = path.join(f.workspace, "20211001", "student-repo"); assert.equal((await lstat(repository)).isDirectory(), true);
    await f.command("autograde.submitCurrentCommit");
    assert.equal(ui.inspected, repository); assert.match(ui.errors.join(" "), /synthetic inspection stop/);
  } finally {await f.dispose();}
});

test("ending a shared session during assignment refresh cannot restore signed-in commands", async () => {
  const f = await fixture();
  try {
    await homeInputs.claim("AK1-2345-6789-ABCD", ui.serverOrigin);
    ui.assignments = [{id: "git-1", title: "Git 과제", repository: {ready: true}}];
    const authContexts: unknown[] = [];
    ui.choices = ["실습 종료", "미저장 변경 폐기 선택", "미저장 변경을 폐기하고 종료"];
    commands.set("setContext", async (key, value) => {
      if (key === "autograde.authenticated") authContexts.push(value);
      if (key === "autograde.hasDownloadableAssignments" && value === true) {
        await f.command("autograde.endLearningSession");
      }
    });
    await f.command("autograde.refreshAssignments");
    assert.equal(ui.quits, 1);
    assert.equal(tokens.loggedIn, false);
    assert.deepEqual(authContexts, [false]);
    assert.doesNotMatch(ui.information.join(" "), /수락한 실습과제 1개/);
  } finally {await f.dispose();}
});

test("a Git submit confirmation is valid only for the identity that inspected the repository", async () => {
  const f = await fixture();
  try {
    ui.changeStudentOnSubmit = true;
    ui.assignments = [{id: "git-1", title: "Git 과제", repository: {ready: true, name: "student-repo",
      cloneUrl: "https://github.com/example/student-repo.git", githubRepositoryId: 101, targetRef: "refs/heads/main"}}];
    await homeInputs.claim("AK1-2345-6789-ABCD", ui.serverOrigin);
    await f.command("autograde.submitCurrentCommit");
    assert.match(ui.information.join(" "), /현재 commit을 제출/);
    assert.deepEqual(ui.submittedRepositories, []);
    assert.match(ui.errors.join(" "), /로그인.*변경/);
  } finally {await f.dispose();}
});

test("a previous tree item's repository ID never replaces the live assignment's repository", async () => {
  const f = await fixture();
  try {
    const repository = {ready: true, name: "student-repo", cloneUrl: "https://github.com/example/student-repo.git",
      githubRepositoryId: 101, targetRef: "refs/heads/main"};
    ui.assignments = [{id: "git-1", title: "현재 과제", repository}];
    await homeInputs.claim("AK1-2345-6789-ABCD", ui.serverOrigin);
    await commands.get("autograde.submitCurrentCommit")?.({assignment: {
      id: "git-1", title: "이전 과제", repository: {...repository, githubRepositoryId: 999},
    }});
    assert.deepEqual(ui.submittedRepositories, [101]);
    assert.match(ui.information.join(" "), /현재 과제의 현재 commit을 제출/);
    assert.doesNotMatch(ui.information.join(" "), /이전 과제/);
    assert.deepEqual(ui.errors, []);
  } finally {await f.dispose();}
});

test("inline claim rejects a stale rendered server before any authentication", async () => {
  const f = await fixture();
  try {
    await assert.rejects(homeInputs.claim("AK1-2345-6789-ABCD", "https://previous.invalid"), /서버나 로그인이 변경/);
    assert.equal(ui.claims, 0); assert.equal(tokens.loggedIn, false);
  } finally {await f.dispose();}
});

test("inline claim rechecks origin and identity after asynchronous workspace preparation", async () => {
  for (const change of ["origin", "identity"]) {
    const f = await fixture();
    try {
      const pending = homeInputs.claim("AK1-2345-6789-ABCD", ui.serverOrigin);
      if (change === "origin") ui.serverOrigin = "https://other.invalid";
      else tokens.generation++;
      await assert.rejects(pending, /서버나 로그인이 변경/);
      assert.equal(ui.claims, 0); assert.equal(tokens.loggedIn, false);
    } finally {await f.dispose();}
  }
});

test("a downloaded workspace cannot enable automatic discovery over a disabled machine setting", async () => {
  const f = await fixture();
  try {
    ui.configuration["discovery.enabled"] = {defaultValue: false, workspaceValue: true};
    assert.equal(vscode.workspace.getConfiguration().get("discovery.enabled", false), true);
    await f.command("autograde.discoverServers");
    assert.deepEqual(ui.scannedProfiles, []);
    assert.match(ui.errors.join(" "), /자동 검색을 비활성화/);
    assert.ok(ui.configurationReads.includes("discovery.enabled"));
  } finally {await f.dispose();}
});

test("discovery consumes installed/global institution trust and ignores a workspace's endpoint override", async () => {
  const f = await fixture();
  try {
    const trusted = {institutionId: "school", displayName: "학교", apiUrl: "https://api.example.test", portalUrl: "https://portal.example.test"};
    const untrusted = {...trusted, apiUrl: "https://evil.example.test", portalUrl: "https://evil-portal.example.test"};
    ui.configuration["discovery.enabled"] = {defaultValue: false, globalValue: true};
    ui.configuration["discovery.trustedServers"] = {defaultValue: [], globalValue: [trusted], workspaceValue: [untrusted]};
    await f.command("autograde.discoverServers");
    assert.deepEqual(ui.scannedProfiles, [[trusted]]);
    assert.ok(ui.configurationReads.includes("discovery.trustedServers"));
  } finally {await f.dispose();}
});


test("device authentication binds the same student directory before enabling student actions", async () => {
  const f = await fixture();
  try {
    await f.command("autograde.signIn");
    assert.equal(ui.signins, 1); assert.equal(ui.identityReads, 1); assert.deepEqual(ui.errors, []);
    assert.equal((await lstat(path.join(f.workspace, "20211001"))).isDirectory(), true);
    assert.equal(ui.contentRoot?.(), path.join(f.root, "materials", "20211001"));
    await f.command("autograde.exportLearning"); assert.equal(ui.exportRoot, path.join(f.workspace, "20211001"));
  } finally {await f.dispose();}
});

for (const failure of ["missing identity", "unsafe identity"] as const) {
  test(`claim with ${failure} does not download, expose student actions or fall back to the shared parent`, async () => {
    const f = await fixture();
    try {
      ui.identityError = failure === "missing identity"; ui.studentKey = failure === "unsafe identity" ? "../outside" : "20211001";
      ui.assignments = [{id: "git-1", title: "Git 과제", repository: {ready: true, name: "student-repo", cloneUrl: "https://github.com/example/student-repo.git"}}];
      await assert.rejects(homeInputs.claim("AK1-2345-6789-ABCD", ui.serverOrigin));
      assert.equal(tokens.loggedIn, false);
      await assert.rejects(lstat(path.join(f.workspace, "student-repo")), {code: "ENOENT"});
      await assert.rejects(lstat(path.join(f.workspace, "20211001")), {code: "ENOENT"});
      assert.throws(() => ui.materialRoot?.(), /학생 인증/);
    } finally {await f.dispose();}
  });
}
