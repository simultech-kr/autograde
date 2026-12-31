import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import * as path from "node:path";
import test from "node:test";
import { LEARNING_HOME_COMMAND, learningHomeAction, learningHomeBlockedReason, learningHomeCommand, learningNextStep, renderLearningHome, shouldOpenLearningHome, type LearningHomeAction } from "../learningHome";

const ready = { authenticated: true, trusted: true, hasWorkspace: true, serviceBaseUrl: "https://grade.example.test" };

test("the student's activity report stays visible when window sharing is unavailable", () => {
  const live = {...ready, screenShareSupported:true, classroomStatus:"sharing" as const};
  const unavailable = {...live,screenShareUnavailable:"이 수업에서는 IDE 창 공유를 사용하지 않습니다."};
  const html=renderLearningHome(unavailable,"n");
  assert.match(html,/이 수업에서는 IDE 창 공유를 사용하지 않습니다/);
  assert.match(html,/활동 공유/);
  assert.doesNotMatch(html,/data-action="screenShare"/);
  assert.equal(learningHomeBlockedReason("screenShare",unavailable),unavailable.screenShareUnavailable);
  assert.match(renderLearningHome(live,"n"),/data-action="screenShare"/);
});
test("home waits for this upload's receipt even if a published submission is cached", () => {
  const latest = {id: "old-ack", state: "published", score: 95, maxScore: 100,
    previousBest: {submissionId: "older", receivedAt: "2026-12-01T00:00:00Z", score: 92, maxScore: 100}};
  for (const latestSubmission of [latest, undefined]) {
    const assignment = {id: "a", title: "A", deliveryMode: "bundle", latestSubmission};
    const sending = {...ready, hasAssignmentFolder: true, assignment: {...assignment, receiptCheck: "sending" as const}};
    const uncertain = {...sending, assignment: {...assignment, receiptCheck: "uncertain" as const}};
    const waiting = renderLearningHome(sending, "n");
    const check = renderLearningHome(uncertain, "n");
    for (const html of [waiting, check]) {
      assert.doesNotMatch(html, /old-ack|이번 제출 점수|이전 제출 중 최고점|공개 기록 없음|\/ 100점|공식 제출 전|이번 제출 결과 확인/);
      assert.match(html, /data-action="history">제출 이력/);
    }
    assert.match(waiting, /답안 전송 중/);
    assert.doesNotMatch(waiting, /data-action="(?:submit|result)"/);
    for (const action of ["submit", "result"] as const) assert.match(learningHomeBlockedReason(action, sending)!, /접수 응답/);
    assert.equal(learningNextStep(uncertain).action, "result");
    assert.equal(learningHomeCommand("result"), "autograde.viewLatestResult");
    assert.match(check, /접수 확인 필요/);
    assert.match(check, /점검이 끝난 뒤 이 창에서 접수 여부를 확인하세요.*답안을 다시 보내지 않습니다/);
    assert.match(check, /data-action="result" class="primary">접수 여부 확인<\/button><button type="button" data-action="submit">다시 제출 검토/);
    assert.doesNotMatch(check, /data-action="submit" class="primary"/);
    assert.equal(learningHomeBlockedReason("submit", uncertain), undefined);
    for (const context of [{hasAssignmentFolder: false}, {hasWorkspace: false}, {trusted: false}]) {
      const limited = renderLearningHome({...uncertain, ...context}, "n");
      assert.doesNotMatch(limited, /data-action="submit"/);
      assert.match(limited, /data-action="result" class="primary">접수 여부 확인/);
    }
  }
});

test("missing best information stays unclaimed and processing errors direct students to the receipt", () => {
  const render = (state: string, hasAssignmentFolder = true) => renderLearningHome({...ready, hasAssignmentFolder,
    assignment: {id: "a", title: "A", deliveryMode: "bundle",
      latestSubmission: {id: "new-ack", state, score: 0, maxScore: 100}}}, "n");
  for (const state of ["infra_failed", "assessment_failed", "failed", "rejected"]) {
    for (const attached of [true, false]) {
      const failed = render(state, attached);
      assert.match(failed, /접수번호 <code>new-ack/);
      assert.match(failed, /접수번호를 교수자에게/);
      assert.match(failed, /이번 제출 점수<\/dt><dd>결과 확인 필요/);
      assert.doesNotMatch(failed, /0 \/ 100점|공식 제출을 다시 진행|공개 기록 없음|이전 최고점|data-action="submit" class="primary"/);
    }
  }
  const published = render("published");
  assert.match(published, /이번 제출 점수<\/dt><dd>0 \/ 100점/);
  assert.doesNotMatch(published, /공개 기록 없음|이전 제출 중 최고점|이전 최고점/);
});

test("local-only classrooms hide discovery even if the panel was open and keep manual settings", () => {
  const state = {...ready, authenticated: false, discoveryEnabled: false};
  const html = renderLearningHome(state, "safe", {discoveryOpen: true});
  assert.doesNotMatch(html, /id="server-discovery"|data-action="discoverServer"|수업 서버 찾기/);
  assert.match(html, /id="server-settings"/);
  assert.match(html, /id="claim-code"/);
  assert.match(learningHomeBlockedReason("discoverServer", state) ?? "", /사용하지 않습니다/);
  assert.match(renderLearningHome({...state, discoveryEnabled: true}, "safe"), /id="server-discovery"/);
});
const expected = {
  portal: "autograde.openStudentPortal",
  downloads: "autograde.openServerDownloads",
  configure: "autograde.configureServiceAddress", connection: "autograde.checkServerConnection",
  discoverServer: "autograde.discoverServers",
  claim: "autograde.redeemAssignmentClaim", open: "autograde.openAssignment",
  accepted: "autograde.acceptedAssignmentHistory", submit: "autograde.submitCurrentCommit",
  result: "autograde.viewLatestResult", history: "autograde.submissionHistory",
  exam: "autograde.openExamMode",
  materials: "autograde.studentMaterials",
  content: "autograde.syncContent",
  extensions: "autograde.manageCourseExtensions",
  importPython: "autograde.importPython",
  remoteLearning: "autograde.remoteLearning", localPractice: "autograde.localPractice", closeRemotePractice: "autograde.closeRemotePractice",
  exportLearning: "autograde.exportLearning",
  checkpointSave: "autograde.saveLearningCheckpoint", checkpointRestore: "autograde.restoreLearningCheckpoint",
  endSession: "autograde.endLearningSession",
};

test("learning home accepts only known actions with no arguments or arbitrary command IDs", () => {
  for (const [action, command] of Object.entries(expected)) {
    assert.equal(learningHomeAction({type: "learningAction", action}), action);
    assert.equal(learningHomeCommand(action as LearningHomeAction), command);
  }
  for (const message of [undefined, null, [], "submit", 1, {type: "learningAction"},
    {type: "learningAction", action: "__proto__"}, {type: "learningAction", action: "constructor"},
    {type: "learningAction", action: "workbench.action.terminal.new"},
    {type: "learningAction", action: "submit", arguments: ["unsafe"]},
    {type: "learningAction", action: "configure", command: "evil"},
    {type: "other", action: "submit"}]) assert.equal(learningHomeAction(message), undefined);
});

test("automatic home never takes over normal hosts, existing folders, workspace files or editors", () => {
  for (const appName of ["Autograde IDE", "Autograde IDE Dev"]) {
    assert.equal(shouldOpenLearningHome(appName, 0, false, 0), true);
    assert.equal(shouldOpenLearningHome(appName, 1, false, 0), false);
    assert.equal(shouldOpenLearningHome(appName, 0, true, 0), false);
    assert.equal(shouldOpenLearningHome(appName, 0, false, 1), false);
  }
  for (const name of ["Visual Studio Code", "Visual Studio Code - Insiders", "Code - OSS", "Autograde IDE Preview", "Autograde IDE other"]) {
    assert.equal(shouldOpenLearningHome(name, 0, false, 0), false);
  }
});

test("a restricted folder offers manual workspace trust before the disabled claim", () => {
  const restricted = {...ready, authenticated:false, trusted:false};
  assert.equal(learningHomeCommand("manageTrust"), "workbench.trust.manage");
  assert.equal(learningHomeBlockedReason("manageTrust", restricted), undefined);
  assert.equal(learningHomeAction({type:"learningAction", action:"workbench.trust.manage"}), undefined);
  assert.equal(learningHomeAction({type:"learningAction", action:"manageTrust", arguments:[true]}), undefined);
  for (const sharedSession of [true, false]) {
    const html = renderLearningHome({...restricted, sharedSession}, "safe", {initialForm:"claim"});
    assert.match(html, /data-action="manageTrust" class="primary">작업 영역 신뢰 설정 열기/);
    assert.ok(html.indexOf('data-action="manageTrust"') < html.indexOf('id="claim-code"'));
    assert.match(html, /상위 폴더는 신뢰하지 마세요/);
    assert.match(html, /학습 홈으로 돌아와 수령 코드를 입력/);
    assert.match(html, /id="claim-code"[^>]* disabled/);
    assert.doesNotMatch(html, /workbench\.trust\.|command:|data-action="claim" class="primary"(?! disabled)/);
    assert.match(renderLearningHome({...restricted, sharedSession, busy:true}, "safe"), /data-action="manageTrust" class="primary" disabled/);
    for (const state of [{...restricted, trusted:true}, {...restricted, hasWorkspace:false},
      {...restricted, sharedSession:true, sessionNeedsRestart:true}]) {
      assert.ok(learningHomeBlockedReason("manageTrust", state));
      assert.doesNotMatch(renderLearningHome(state, "safe"), /data-action="manageTrust"/);
    }
  }
});

test("session, trust, workspace and busy restrictions are rechecked independently of button state", () => {
  for (const action of Object.keys(expected) as LearningHomeAction[]) {
    if (action === "endSession") continue;
    const connected = {...ready, hasAssignmentFolder:true, localPracticeAvailable: true, remoteNeedsClose:true,
      assignment:{id:"a",title:"A",deliveryMode:"bundle",environmentPackage:"python-3.12",remotePracticeEnabled:true}};
    assert.equal(learningHomeBlockedReason(action, connected), undefined);
    assert.match(learningHomeBlockedReason(action, {...ready, busy: true})!, /이전 작업/);
  }
  for (const action of ["open", "accepted", "submit", "result", "history", "materials", "content", "extensions", "checkpointSave", "checkpointRestore"] as const) {
    assert.match(learningHomeBlockedReason(action, {...ready, authenticated: false})!, /수령 코드/);
  }
  for (const action of ["claim", "open", "submit", "exportLearning", "extensions", "checkpointSave", "checkpointRestore"] as const) {
    assert.match(learningHomeBlockedReason(action, {...ready, trusted: false})!, /신뢰/);
  }
  assert.match(learningHomeBlockedReason("submit", {...ready, hasWorkspace: false})!, /작업 영역/);
  assert.equal(learningHomeBlockedReason("materials", {...ready, trusted: false, hasWorkspace: false}), undefined);
  for (const action of ["configure", "connection", "downloads", "discoverServer"] as const) {
    assert.equal(learningHomeBlockedReason(action, {authenticated: false, trusted: false, hasWorkspace: false}), undefined);
  }
});

test("rendered home is theme-aware, responsive, nonce-protected and never persists submitted codes", () => {
  const html = renderLearningHome(ready, "safe-nonce");
  for (const action of Object.keys(expected).filter(action => !["endSession", "materials", "content", "importPython", "localPractice", "remoteLearning", "closeRemotePractice"].includes(action))) assert.ok(html.includes(`data-action="${action}"`));
  assert.match(html, /data-action="downloads" class="primary"/);
  assert.doesNotMatch(html, /data-action="(?:materials|content)"/);
  assert.match(html, /var\(--vscode-editor-background\)/);
  assert.match(html, /var\(--vscode-focusBorder\)/);
  assert.match(html, /@media \(max-width: 420px\)/);
  assert.match(html, /aria-live="polite"/);
  assert.match(html, /default-src 'none'; style-src 'nonce-safe-nonce'; script-src 'nonce-safe-nonce'/);
  assert.match(html, /차단하지 않습니다/);
  assert.match(html, /로그인 정보는 저장하지 않습니다/);
  assert.match(html, /파일명·경로·코드 내용·다른 프로그램·브라우저 활동은 이 기능으로 수집하지 않습니다/);
  assert.match(html, /변경된 코드를 30초마다/);
  assert.match(html, /자동 저장은 공식 제출이나 채점을 시작하지 않습니다/);
  assert.match(html, /공식 제출 여부와 점수는 서버의 제출 접수·채점 기록으로만/);
  assert.match(renderLearningHome({ ...ready, classroomStatus: "retrying" }, "safe"), /연결 지연 · 재시도 대기/);
  const requests = renderLearningHome({...ready, classroomCommandStatus: '<img src=x onerror=evil>'}, "safe");
  assert.match(requests, /교수자 요청/); assert.match(requests, /수락하거나 거절/);
  assert.match(requests, /&lt;img src=x onerror=evil&gt;/); assert.doesNotMatch(requests, /<img/);
  assert.doesNotMatch(html, /command:|localStorage|sessionStorage|setState|fetch\(/);
  assert.match(html, /id="claim-code" type="password" maxlength="128" autocomplete="off"/);
  assert.match(html, /form-action 'none'/);
  assert.doesNotMatch(html, / disabled/);
  const unauthenticated = renderLearningHome({authenticated: false, trusted: false, hasWorkspace: false}, "safe");
  assert.match(unauthenticated, /수령 코드 연결 필요/);
  assert.match(unauthenticated, /제한 모드/);
  assert.match(unauthenticated, /data-action="submit" class="primary" disabled/);
  assert.match(renderLearningHome(ready, '"><img src=x onerror=evil>'), /nonce="&quot;&gt;&lt;img/);
});

test("shared-session notice distinguishes temporary work from retained exports and server submissions", () => {
  const html = renderLearningHome({...ready, sharedSession: true, sessionNeedsRestart: true}, "safe");
  assert.match(html, /data-action="endSession"/); assert.match(html, /완전히 종료하면/);
  assert.match(html, /제출본과 별도로 내보낸 폴더·ZIP은 보존/); assert.match(html, /새 학생으로 다시 연결할 수 없습니다/);
  assert.doesNotMatch(renderLearningHome(ready, "safe"), /data-action="endSession"/);
  assert.equal(learningHomeBlockedReason("exportLearning", {...ready, authenticated: false}), undefined);
  assert.equal(learningHomeBlockedReason("endSession", {authenticated: false, trusted: false, hasWorkspace: false, sharedSession: true}), undefined);
});

test("next_start home explains launch-time workspace cleanup and authenticated server recovery", () => {
  const html = renderLearningHome({...ready, sharedSession: true, cleanupMode: "next_start"}, "safe");
  assert.match(html, /코드·자료는 다음 IDE 실행 시 정리/);
  assert.match(html, /로그인 정보와 IDE 임시 기록을 정리/);
  assert.match(html, /비정상 종료 후 새 수령 코드로 같은 과제를 연결하면 서버 작업 저장본을 새 폴더로 복원/);
  assert.match(html, /별도로 내보낸 폴더·ZIP은 보존/);
  assert.doesNotMatch(html, /완전히 종료하면.*코드·자료|창 닫기·강제 종료도 로컬 실습 내용과 로그인 정보를 삭제/);
});

test("shared home blocks identity replacement and keeps local export and exit available after expiry", () => {
  const fresh = {...ready, authenticated: false, sharedSession: true};
  assert.equal(learningHomeBlockedReason("claim", fresh), undefined);
  for (const action of ["claim", "configure", "discoverServer"] as const) {
    assert.match(learningHomeBlockedReason(action, {...fresh, authenticated: true})!, /공용 실습을 종료/);
    assert.match(learningHomeBlockedReason(action, {...fresh, sessionNeedsRestart: true})!, /새 세션/);
  }
  assert.match(learningHomeBlockedReason("history", {...fresh, sessionNeedsRestart: true})!, /새 세션/);
  assert.equal(learningHomeBlockedReason("exportLearning", {...fresh, sessionNeedsRestart: true}), undefined);
  assert.equal(learningHomeBlockedReason("endSession", {...fresh, busy: true}), undefined);
  assert.match(learningHomeBlockedReason("endSession", ready)!, /공용 실습 실행기/);
});

test("configured reachability, claim authentication and trust are independent of classroom discovery", () => {
  const student = {...ready, authenticated: false, serverConnection: "connected" as const};
  for (const status of ["idle", "searching", "complete", "unavailable"] as const) {
    const html = renderLearningHome({...student, discovery:{status, servers:[]}}, "safe");
    assert.match(html, /채점 서버 연결됨<\/strong><code>https:\/\/grade.example.test/);
    assert.match(html, /수령 코드 연결 필요 · 신뢰한 작업 영역/);
    assert.doesNotMatch(html, /수령 코드 연결됨|등록된 수업 서버를 찾지 못했습니다/);
    assert.match(html, /id="server-discovery" class="settings">/);
    assert.ok(html.indexOf('id="claim-code"') < html.indexOf('id="server-discovery"'));
    assert.ok(html.indexOf('id="claim-code"') < html.indexOf('data-action="downloads"'));
    assert.match(html, /id="claim-code"(?![^>]* disabled)/);
    assert.equal(html.match(/id="claim-code"/g)?.length, 1);
  }
  const restricted = renderLearningHome({...student, trusted:false, sharedSession:true}, "safe");
  assert.match(restricted, /채점 서버 연결됨/);
  assert.match(restricted, /수령 코드 연결 필요 · 제한 모드/);
  assert.match(restricted, /id="claim-code"[^>]* disabled/);
  const receiving = renderLearningHome({...ready, serverConnection:"disconnected"}, "safe");
  assert.match(receiving, /채점 서버 연결 실패/);
  assert.match(receiving, /수령 코드 연결됨/);
  assert.match(receiving, /id="connection-help">네트워크/);
  const unconfigured = renderLearningHome({...student, serviceBaseUrl:""}, "safe");
  assert.match(unconfigured, /채점 서버 주소 설정 필요/);
  assert.match(unconfigured, /id="server-discovery" class="settings" open/);
  assert.match(unconfigured, /id="claim-code"[^>]* disabled/);
  assert.doesNotMatch(unconfigured, /채점 서버 연결됨/);
  assert.doesNotMatch(renderLearningHome({...ready, sharedSession:true}, "safe"), /id="claim-code"/);
});

test("server discovery lists only bounded IDs, escapes metadata, and provides progress and manual fallback", () => {
  const initial = renderLearningHome({...ready, authenticated: false}, "safe");
  assert.match(initial, /수업 서버 찾기/);
  assert.match(initial, /data-action="discoverServer"/);
  assert.match(initial, /서버 주소 설정에서 직접 연결/);
  const entry = {id: "school-1", displayName: '<img src=x onerror="evil">', apiUrl: 'https://api.example.test/"', portalUrl: "https://portal.example.test"};
  const found = renderLearningHome({...ready, discovery: {status: "complete", servers: [entry, {...entry, id: 'bad" onclick="evil'}]}}, "safe");
  assert.match(found, /data-discovery-id="school-1"/);
  assert.match(found, /&lt;img/);
  assert.doesNotMatch(found, /<img|data-discovery-id="bad|onclick="evil/);
  assert.match(found, /type:'learningDiscoverySelect', nonce, id:button.dataset.discoveryId/);
  assert.doesNotMatch(found, /postMessage\([^\n]*apiUrl/);
  const searching = renderLearningHome({...ready, discovery: {status: "searching", servers: [entry]}}, "safe");
  assert.match(searching, /aria-busy="true"/);
  assert.match(searching, /data-action="discoverServer" disabled/);
  assert.match(searching, /data-discovery-id="school-1" disabled/);
  const empty = renderLearningHome({...ready, discovery: {status: "complete", servers: []}}, "safe");
  assert.match(empty, /주변 검색으로 찾은 서버가 없습니다/);
  const unavailable = renderLearningHome({...ready, discovery: {status: "unavailable", servers: []}}, "safe");
  assert.match(unavailable, /자동 검색을 사용할 수 없습니다/);
  const current = renderLearningHome({...ready, serviceBaseUrl: entry.apiUrl, studentPortalBaseUrl: entry.portalUrl,
    discovery: {status: "complete", servers: [entry]}}, "safe");
  assert.match(current, /현재 설정한 주소/);
  assert.match(current, /data-discovery-id="school-1">연결 확인/);
  assert.doesNotMatch(current, /data-discovery-id="school-1" disabled/);
  const busyCurrent = renderLearningHome({...ready, busy: true, serviceBaseUrl: entry.apiUrl, studentPortalBaseUrl: entry.portalUrl,
    discovery: {status: "complete", servers: [entry]}}, "safe");
  assert.match(busyCurrent, /data-discovery-id="school-1" disabled[^>]*>연결 확인/);
});

test("managed learning policy is a launch hint, not a verified sandbox", () => {
  const html = renderLearningHome({...ready, learningPolicy: "restricted"}, "safe");
  assert.match(html, /IDE AI 제한 시작 설정/);
  assert.match(html, /OS 샌드박스가 아니며/);
  assert.match(html, /정책 준수 인증이 아닙니다/);
});

test("manual home and all delegated actions remain contributed commands", async () => {
  const manifest = JSON.parse(await readFile(path.join(__dirname, "../../package.json"), "utf8")) as {
    activationEvents: string[]; contributes: {commands: {command: string}[]; menus: {"view/title": {command: string}[]}};
  };
  assert.ok(manifest.activationEvents.includes(`onCommand:${LEARNING_HOME_COMMAND}`));
  for (const command of [LEARNING_HOME_COMMAND, ...Object.values(expected)]) {
    assert.ok(manifest.contributes.commands.some(item => item.command === command), command);
  }
  assert.ok(manifest.contributes.menus["view/title"].some(item => item.command === LEARNING_HOME_COMMAND));
});

test("connected bundle defaults to local practice and keeps official submission and enabled server practice distinct", () => {
  const assignment = {id:"a",title:"A",deliveryMode:"bundle",environmentPackage:"python-3.12"};
  const state = {...ready, hasAssignmentFolder:true, assignment};
  const html = renderLearningHome(state, "n");
  assert.match(html, /data-action="localPractice" class="primary">이 컴퓨터에서 연습 실행/);
  assert.match(html, /data-action="submit">공식 제출 · 서버 채점/);
  assert.doesNotMatch(html, /data-action="remoteLearning"/);
  assert.match(learningHomeBlockedReason("remoteLearning", state)!, /교수자/);
  assert.match(renderLearningHome({...state, assignment:{...assignment, remotePracticeEnabled:true}}, "n"), /data-action="remoteLearning">서버 실습 선택/);
  assert.doesNotMatch(renderLearningHome({...state, assignment:{...assignment, remotePracticeEnabled:true}}, "n"), /data-action="remoteLearning" class="primary"/);
});

test("browser Python work imports only into the current trusted, locally runnable Python bundle", () => {
  const assignment = {id:"a", title:"Python 예제", deliveryMode:"bundle", environmentPackage:"python-3.12"};
  const opened = {...ready, assignment, hasAssignmentFolder:true, localPracticeAvailable:true};
  const html = renderLearningHome(opened, "n");
  assert.equal(learningHomeBlockedReason("importPython", opened), undefined);
  assert.equal(html.match(/data-action="importPython"/g)?.length, 1);
  assert.match(html, /<button type="button" data-action="importPython" aria-describedby="python-import-help">연습한 \.py 가져오기<\/button>/);
  assert.match(html, /id="python-import-help">[^<]+<code>main\.py<\/code>와 비교.+확인.+저장하지 않은 변경.+자동 실행이나 공식 제출은 하지 않습니다/);
  assert.match(html, /data-action="localPractice" class="primary"/);
  assert.match(html, /data-action="submit">공식 제출 · 서버 채점/);
  assert.match(renderLearningHome({...opened, sharedSession:true}, "n"), /저장한 코드가 서버에 자동 백업/);
  assert.match(renderLearningHome({...opened, busy:true}, "n"), /data-action="importPython"[^>]* disabled/);
  for (const change of [
    {authenticated:false}, {trusted:false}, {hasWorkspace:false}, {sessionNeedsRestart:true, sharedSession:true},
    {hasAssignmentFolder:false}, {hasAssignmentFolder:undefined}, {assignment:undefined},
    {localPracticeAvailable:false}, {localPracticeAvailable:undefined},
    {assignment:{...assignment, deliveryMode:"git"}}, {assignment:{...assignment, environmentPackage:"cpp"}},
    {assignment:{...assignment, environmentPackage:undefined}},
  ]) {
    const state = {...opened, ...change};
    assert.ok(learningHomeBlockedReason("importPython", state));
    assert.doesNotMatch(renderLearningHome(state, "n"), /data-action="importPython"|id="python-import-help"/);
  }
});
