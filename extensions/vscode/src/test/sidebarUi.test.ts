import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import * as path from "node:path";
import test from "node:test";
import { runInNewContext } from "node:vm";

import type { Assignment } from "../types";
import { AssignmentDocumentState } from "../assignmentDocument";

interface ModuleLoader {
  _load(request: string, parent: unknown, isMain: boolean): unknown;
}

class TreeItem {
  public id?: string;
  public description?: string;
  public tooltip?: unknown;
  public contextValue?: string;
  public iconPath?: unknown;
  public command?: {
    command: string;
    title: string;
    arguments?: unknown[];
  };

  public constructor(
    public readonly label: string,
    public readonly collapsibleState: number,
  ) {}
}

class EventEmitter<T> {
  public readonly event = (): void => {};

  public fire(_value: T): void {}
}

class ThemeIcon {
  public constructor(public readonly id: string) {}
}

class MarkdownString {
  public constructor(public readonly value: string) {}
}

const moduleLoader = require("node:module") as ModuleLoader;
const originalLoad = moduleLoader._load;
moduleLoader._load = function loadWithVscodeStub(
  request: string,
  parent: unknown,
  isMain: boolean,
): unknown {
  if (request === "vscode") {
    return {
      EventEmitter,
      MarkdownString,
      ThemeIcon,
      TreeItem,
      TreeItemCollapsibleState: { None: 0, Collapsed: 1 },
    };
  }
  return originalLoad.call(this, request, parent, isMain);
};
const { AssignmentTreeItem, AssignmentsTreeProvider } = require("../tree") as typeof import("../tree");
moduleLoader._load = originalLoad;

interface MenuContribution {
  readonly command: string;
  readonly when?: string;
  readonly group?: string;
}

interface CommandContribution {
  readonly command: string;
  readonly title: string;
  readonly shortTitle?: string;
  readonly enablement?: string;
}

interface WelcomeContribution {
  readonly view: string;
  readonly contents: string;
  readonly when?: string;
}

interface ExtensionManifest {
  readonly activationEvents?: readonly string[];
  readonly contributes?: {
    readonly commands?: readonly CommandContribution[];
    readonly menus?: {
      readonly "view/title"?: readonly MenuContribution[];
      readonly "view/item/context"?: readonly MenuContribution[];
    };
    readonly viewsWelcome?: readonly WelcomeContribution[];
  };
}

test("assignment claim code is directly reachable from every sidebar authentication state", async () => {
  const manifest = await readManifest();
  const commandId = "autograde.redeemAssignmentClaim";
  assert.ok(manifest.activationEvents?.includes(`onCommand:${commandId}`));

  const command = manifest.contributes?.commands?.find((item) => item.command === commandId);
  assert.ok(command);
  assert.match(command.shortTitle ?? "", /수령 코드/);
  assert.match(command.enablement ?? "", /isWorkspaceTrusted/);

  const titleMenu = manifest.contributes?.menus?.["view/title"]
    ?.find((item) => item.command === commandId);
  assert.ok(titleMenu);
  assert.match(titleMenu.when ?? "", /view\s*==\s*autograde\.assignments/);
  assert.match(titleMenu.when ?? "", /isWorkspaceTrusted/);
  assert.doesNotMatch(titleMenu.when ?? "", /!?autograde\.authenticated/);
  assert.match(titleMenu.group ?? "", /^1_assignment/);

  const welcome = (manifest.contributes?.viewsWelcome ?? [])
    .filter((item) => item.view === "autograde.assignments");
  assert.ok(welcome.length >= 2);
  for (const state of welcome) {
    assert.match(state.contents, /\[[^\]]*수령 코드[^\]]*\]\(command:autograde\.redeemAssignmentClaim\)/);
  }
  assert.match(welcome.find((item) => item.when?.includes("!autograde.authenticated"))?.contents ?? "", /수령 코드/);
});

test("service address setup is directly reachable from every sidebar state", async () => {
  const manifest = await readManifest();
  const commandId = "autograde.configureServiceAddress";
  assert.ok(manifest.activationEvents?.includes(`onCommand:${commandId}`));

  const command = manifest.contributes?.commands?.find((item) => item.command === commandId);
  assert.ok(command);
  assert.match(command.shortTitle ?? "", /서버 주소/);

  const titleMenu = manifest.contributes?.menus?.["view/title"]
    ?.find((item) => item.command === commandId);
  assert.ok(titleMenu);
  assert.match(titleMenu.when ?? "", /view\s*==\s*autograde\.assignments/);
  assert.doesNotMatch(titleMenu.when ?? "", /!?autograde\.authenticated/);

  const welcome = (manifest.contributes?.viewsWelcome ?? [])
    .filter((item) => item.view === "autograde.assignments");
  for (const state of welcome) {
    assert.match(
      state.contents,
      /\[[^\]]*서버 주소[^\]]*\]\(command:autograde\.configureServiceAddress\)/,
    );
  }
});

test("server reachability monitoring starts with VS Code and is manually reachable", async () => {
  const manifest = await readManifest();
  const commandId = "autograde.checkServerConnection";
  assert.ok(manifest.activationEvents?.includes("onStartupFinished"));
  assert.ok(manifest.activationEvents?.includes(`onCommand:${commandId}`));

  const command = manifest.contributes?.commands?.find((item) => item.command === commandId);
  assert.ok(command);
  assert.match(command.shortTitle ?? "", /서버 연결 확인/);
  assert.equal(command.enablement, undefined, "reachability checks must not require authentication");

  const titleMenu = manifest.contributes?.menus?.["view/title"]
    ?.find((item) => item.command === commandId);
  assert.ok(titleMenu);
  assert.match(titleMenu.when ?? "", /view\s*==\s*autograde\.assignments/);
  assert.doesNotMatch(titleMenu.when ?? "", /authenticated/);

  const welcome = (manifest.contributes?.viewsWelcome ?? [])
    .filter((item) => item.view === "autograde.assignments");
  for (const state of welcome) {
    assert.match(
      state.contents,
      /\[[^\]]*서버 연결 확인[^\]]*\]\(command:autograde\.checkServerConnection\)/,
    );
  }

  const source = await readFile(path.resolve(__dirname, "../../src/extension.ts"), "utf8");
  assert.match(source, /connectionMonitor\.start\(\)/);
  assert.match(source, /CHECK_SERVER_CONNECTION_COMMAND/);
  assert.match(source, /connectionMonitor\.handleAddressChange\(\)/);
});

test("sidebar title exposes direct signed-out and signed-in actions", async () => {
  const manifest = await readManifest();
  const titleMenus = manifest.contributes?.menus?.["view/title"] ?? [];

  const signIn = titleMenus.find((item) => item.command === "autograde.signIn");
  assert.equal(signIn, undefined, "the pilot uses claim codes instead of the legacy activation login");

  for (const command of [
    "autograde.signOut",
    "autograde.refreshAssignments",
    "autograde.cloneAssignment",
  ]) {
    const menu = titleMenus.find((item) => item.command === command);
    assert.ok(menu, `${command} must be reachable from the Assignments title`);
    assert.match(menu.when ?? "", /view\s*==\s*autograde\.assignments/);
    assert.match(menu.when ?? "", /autograde\.authenticated/);
    assert.match(menu.group ?? "", command === "autograde.signOut" ? /^navigation/ : /^1_assignment/);
  }

  const download = titleMenus.find((item) => item.command === "autograde.cloneAssignment");
  assert.match(download?.when ?? "", /isWorkspaceTrusted/);
  assert.match(download?.when ?? "", /autograde\.hasDownloadableAssignments/);

  const itemMenus = manifest.contributes?.menus?.["view/item/context"] ?? [];
  assert.ok(
    itemMenus.some((item) =>
      item.command === "autograde.cloneAssignment" && (item.group ?? "").startsWith("1_assignment")
    ),
    "download remains in the assignment context menu and labelled child action",
  );
});

test("compact toolbar keeps at most two persistent navigation buttons and exposes diagnostics", async () => {
  const menus = (await readManifest()).contributes?.menus?.["view/title"] ?? [];
  assert.ok(menus.filter(item => item.group?.startsWith("navigation")).length <= 2);
  const downloads = menus.find(item => item.command === "autograde.openServerDownloads");
  assert.ok(downloads?.group?.startsWith("navigation"));
  assert.doesNotMatch(downloads?.when ?? "", /authenticated/);
  assert.ok(menus.some(item => item.command === "autograde.downloadDiagnostics" && item.when?.includes("authenticated")));
});

test("sidebar welcome content offers authentication-aware clickable controls", async () => {
  const manifest = await readManifest();
  const welcome = (manifest.contributes?.viewsWelcome ?? [])
    .filter((item) => item.view === "autograde.assignments");
  const signedOut = welcome.find((item) => item.when?.includes("!autograde.authenticated"));
  const signedIn = welcome.find((item) =>
    item.when?.includes("autograde.authenticated") && !item.when.includes("!autograde.authenticated")
  );

  assert.ok(signedOut, "signed-out students need a dedicated welcome state");
  assert.match(signedOut.contents, /command:autograde\.redeemAssignmentClaim/);
  assert.doesNotMatch(signedOut.contents, /command:autograde\.signIn/);

  assert.ok(signedIn, "signed-in students need a dedicated welcome state");
  assert.match(signedIn.contents, /\[[^\]]+\]\(command:autograde\.refreshAssignments\)/);
  assert.doesNotMatch(
    signedIn.contents,
    /command:autograde\.cloneAssignment/,
    "an empty assignment list must not offer a download action that is guaranteed to fail",
  );
  for (const state of [signedOut, signedIn]) {
    assert.match(state.contents, /\[학습 홈\]\(command:autograde\.openLearningHome\)/);
  }
});

test("sidebar messages never suppress empty-state login and learning-home controls", async () => {
  const source = await readFile(path.resolve(__dirname, "../../src/extension.ts"), "utf8");
  const start = source.indexOf("const updateAuthenticationUI = async");
  const end = source.indexOf("return authenticated;", start);
  const assignment = source.slice(start, end).match(/treeView\.message\s*=[\s\S]*?;/)?.[0];
  assert.ok(assignment, "authentication UI must explicitly update the sidebar message");
  const treeProvider = new AssignmentsTreeProvider();
  const treeView: { message?: string } = { message: "previous session message" };
  const context = { treeView, treeProvider, authenticated: false, sharedSession: false };

  // Execute the production assignment: VS Code hides viewsWelcome for any nonempty message.
  runInNewContext(assignment, context);
  assert.equal(treeView.message, undefined, "signed-out students must see claim and home links");

  context.authenticated = true;
  runInNewContext(assignment, context);
  assert.equal(treeView.message, undefined, "an authenticated empty list must show welcome actions");

  treeProvider.setAssignments([{ id: "a", title: "Practice A" }]);
  runInNewContext(assignment, context);
  assert.match(treeView.message ?? "", /현재 수령 코드로 연결된 과제/);

  context.sharedSession = true;
  runInNewContext(assignment, context);
  assert.match(treeView.message ?? "", /공용 실습/);
  context.sharedSession = false;

  treeProvider.clear();
  runInNewContext(assignment, context);
  assert.equal(treeView.message, undefined, "clearing assignments must restore welcome actions");

  treeProvider.setAssignments([{ id: "stale", title: "Previous session" }]);
  context.authenticated = false;
  runInNewContext(assignment, context);
  assert.equal(treeView.message, undefined, "a signed-out transition must clear the old message");
});

test("extension keeps authentication and download availability contexts in sync", async () => {
  const source = await readFile(path.resolve(__dirname, "../../src/extension.ts"), "utf8");
  const authenticationStart = source.indexOf("const updateAuthenticationUI = async");
  const refreshStart = source.indexOf("const refreshAssignments = async", authenticationStart);
  const authControllerStart = source.indexOf("const auth = new AuthenticationController", refreshStart);

  assert.ok(authenticationStart >= 0 && refreshStart > authenticationStart);
  assert.ok(authControllerStart > refreshStart);
  const authenticationWiring = source.slice(authenticationStart, refreshStart);
  assert.match(
    authenticationWiring,
    /"setContext",\s*"autograde\.authenticated",\s*authenticated/,
  );
  assert.match(
    authenticationWiring,
    /"setContext",\s*"autograde\.hasDownloadableAssignments",\s*false/,
  );

  const refreshWiring = source.slice(refreshStart, authControllerStart);
  assert.match(
    refreshWiring,
    /"setContext",\s*"autograde\.hasDownloadableAssignments",\s*assignments\.some\(isAssignmentDownloadable\)/,
  );
  assert.match(source, /void updateAuthenticationUI\(false\)/);
  assert.match(source, /onDidChangeConfiguration/);
  assert.match(source, /affectsConfiguration\("autograde\.serviceBaseUrl"\)/);
  assert.match(source, /await tokens\.clear\(\)/);
  assert.match(source, /clearSessionUiForAddressChange/);
});

test("a redeemed claim refreshes the authenticated list and targets the returned assignment", async () => {
  const source = await readFile(path.resolve(__dirname, "../../src/extension.ts"), "utf8");
  const claimStart = source.indexOf("const assignmentClaims = new AssignmentClaimController");
  const registrationStart = source.indexOf("context.subscriptions.push", claimStart);

  assert.ok(claimStart >= 0 && registrationStart > claimStart);
  const wiring = source.slice(claimStart, registrationStart);
  assert.match(wiring, /clearStudentSessionResidue/);
  assert.match(wiring, /refreshAssignments\(false\)/);
  assert.match(wiring, /assignment\.id\s*===\s*assignmentId/);
  assert.match(wiring, /isAssignmentDownloadable\(accepted\)/);
  assert.match(wiring, /cloneAssignment\([\s\S]*new AssignmentTreeItem\(accepted\)/);
  assert.match(
    wiring,
    /if \(!assignmentId\)[\s\S]*cloneAssignment\(client, treeProvider, refreshAssignments, undefined, assignmentWorkspaces\)/,
    "a recovered token exchange must still let the student choose a downloadable assignment",
  );
});

test("expanding an assignment exposes a visible file-download child action", () => {
  const assignments: Assignment[] = [
    {
      id: "observer-cpp",
      title: "Observer C++",
      deliveryMode: "bundle",
      status: "open",
      ready: true,
      starterUrl: "/v1/assignments/observer-cpp/starter",
    },
    {
      id: "observer-repository",
      title: "Observer Repository",
      repository: {
        githubRepositoryId: 42,
        fullName: "classroom/observer-student",
        cloneUrl: "https://github.com/classroom/observer-student.git",
        state: "ready",
      },
    },
  ];
  const provider = new AssignmentsTreeProvider();
  provider.setAssignments(assignments);
  const roots = provider.getChildren();

  assert.equal(roots.length, assignments.length);
  for (const root of roots) {
    assert.ok(root instanceof AssignmentTreeItem);
    const download = provider.getChildren(root).find((child) => child.label === "과제 파일 다운로드");
    assert.ok(download, "every assignment's details must include a labelled download action");
    assert.equal(download.command?.command, "autograde.cloneAssignment");
    assert.deepEqual(download.command?.arguments, [root]);
  }
});

async function readManifest(): Promise<ExtensionManifest> {
  const raw = await readFile(path.resolve(__dirname, "../../package.json"), "utf8");
  return JSON.parse(raw) as ExtensionManifest;
}

test("expanded tree uses only the active upload while awaiting a receipt, then restores the published result", () => {
  const provider = new AssignmentsTreeProvider();
  const latest = {id: "old-ack", state: "published", score: 93, maxScore: 100,
    previousBest: {submissionId: "older", receivedAt: "2026-12-01T00:00:00Z", score: 76, maxScore: 100}};
  const base: Assignment = {id: "a", title: "A", deliveryMode: "bundle", latestSubmission: latest};
  provider.setAssignments([base]);
  const expanded = provider.getChildren()[0]!;
  for (const latestSubmission of [latest, undefined]) {
    for (const receiptCheck of ["sending", "uncertain"] as const) {
      const assignment = {...base, receiptCheck, latestSubmission};
      provider.setAssignments([assignment]);
      const item = provider.getChildren()[0]!;
      assert.equal(item.contextValue, "autograde.receiptCheck");
      assert.equal(item.description, receiptCheck === "sending" ? "답안 전송 중" : "접수 확인 필요");
      const details = provider.getChildren(expanded);
      assert.doesNotMatch(details.map(child => [child.label, child.description].join(" ")).join(" "),
        /old-ack|접수번호|\/ 100점|최고점|이번 공식 제출|채점 결과 보기/);
      assert.ok(details.some(child => child.command?.command === "autograde.submissionHistory"));
      assert.ok(!details.some(child => child.command?.command === "autograde.submitCurrentCommit"));
      const actions = details.filter(child => child.command?.command === "autograde.viewLatestResult");
      assert.equal(actions.length, receiptCheck === "sending" ? 0 : 1);
      if (receiptCheck === "uncertain") {
        assert.equal(details[0]?.label, "접수 여부 확인");
        assert.equal(actions[0]?.command?.title, "접수 여부 확인");
        assert.equal(actions[0]?.command?.arguments?.[0].assignment, assignment);
      }
    }
  }
  provider.setAssignments([{...base, latestSubmission: {...latest, id: "new-ack", score: 0}}]);
  assert.equal(provider.getChildren()[0]?.description, "0 / 100점");
  const rows = provider.getChildren(expanded);
  assert.ok(rows.some(row => row.label === "이전 제출 중 최고점" && row.description === "76 / 100점"));
  assert.ok(rows.some(row => row.label === "접수번호" && row.description === "new-ack"));
  provider.setAssignments([{...base, latestSubmission: {...latest, previousBest: undefined}}]);
  assert.ok(!provider.getChildren(expanded).some(row => row.label === "이전 제출 중 최고점"));
  provider.clear();
  assert.deepEqual(provider.getChildren(expanded), []);
});

test("description is one compact child action with session-scoped update indication", async () => {
  const state = new AssignmentDocumentState();
  const metadata = {revision: 2, sha256: "sha256:" + "a".repeat(64), updatedAt: "2026-09-22T04:00:00Z", changeNote: "수정"};
  const assignment: Assignment = {id: "a", title: "A", deliveryMode: "bundle", document: metadata,
    latestSubmission: {id: "s", state: "published", score: 80, maxScore: 100}};
  const provider = new AssignmentsTreeProvider(state);
  provider.setAssignments([assignment]);
  const root = provider.getChildren()[0]!;
  let rows = provider.getChildren(root);
  const row = rows.find(child => child.label === "과제 설명");
  assert.match(String(row?.description), /v2.*새 설명 있음/);
  assert.equal(row?.command?.command, "autograde.viewAssignmentDocument");
  assert.equal(rows.filter(child => child.label === "과제 설명").length, 1);
  assert.ok(rows.some(child => child.label === "채점 결과 보기"));
  state.markRead({...metadata, assignmentId: "a", content: "", history: []}, state.begin("a"));
  rows = provider.getChildren(root);
  assert.doesNotMatch(String(rows.find(child => child.label === "과제 설명")?.description), /새 설명/);
  const menus = (await readManifest()).contributes?.menus?.["view/title"] ?? [];
  assert.ok(!menus.some(item => item.command === "autograde.viewAssignmentDocument"), "no extra toolbar button");
});
