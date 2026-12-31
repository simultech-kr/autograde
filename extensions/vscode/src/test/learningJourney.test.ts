import assert from "node:assert/strict";
import test from "node:test";
import { publicSubmissionScore, receiptProgress, submissionLabel, submissionTime } from "../learningJourney";
import { normalizeAssignments, normalizeSubmission } from "../helpers";
import { learningNextStep, renderLearningHome } from "../learningHome";
import { resultHtml } from "../resultSummary";
import { studentPortalUrl, configuredStudentPortalBase } from "../studentPortalLink";

const ready = {authenticated: true, trusted: true, hasWorkspace: true, hasAssignmentFolder: true};
const assignment = {id: "b_a", title: "Iterator <practice>", courseLabel: "COME2201", courseKey: "come2201"};

test("receipt states and public scores cannot turn an ungraded resubmission into a completed score", () => {
  for (const state of ["received", "accepted", "queued", "running", "graded", "rejected", "infra_failed", "unknown"]) {
    assert.equal(publicSubmissionScore({state, score: 100, maxScore: 100}), undefined);
  }
  assert.equal(publicSubmissionScore({state: "published", score: 80, maxScore: 100}), "80 / 100점");
  for (const [score, maxScore] of [[NaN, 100], [10, 0], [-1, 10], [11, 10], [Infinity, Infinity]]) {
    assert.equal(publicSubmissionScore({state: "published", score, maxScore}), undefined);
  }
  assert.equal(submissionLabel("received"), "제출 접수");
  assert.equal(submissionLabel("accepted"), "제출 접수");
  assert.equal(submissionLabel("queued"), "채점 대기");
  assert.equal(submissionLabel("published"), "결과 공개");
  assert.equal(submissionLabel(), "공식 제출 전");
  assert.equal(submissionLabel("infra_failed"), "처리 확인 필요");
  assert.deepEqual(receiptProgress("rejected").filter(item => item.current || item.complete), []);
  assert.equal(receiptProgress("queued").find(item => item.current)?.label, "채점 대기");
});

test("home uses connected assignment, retains previous best separately and explains next action", () => {
  assert.equal(learningNextStep({...ready, authenticated: false}).action, "claim");
  assert.equal(learningNextStep(ready).action, "downloads");
  assert.equal(learningNextStep({...ready, assignment, hasAssignmentFolder: false}).action, "open");
  assert.equal(learningNextStep({...ready, assignment}).action, "submit");
  assert.equal(learningNextStep({...ready, authenticated: false, sharedSession: true, sessionNeedsRestart: true}).action, "endSession");
  const pending = {...assignment, latestSubmission: {id: "bsub_new", state: "queued", score: 100, maxScore: 100,
    receivedAt: "2026-10-29T04:50:00Z", previousBest: {submissionId: "bsub_old", receivedAt: "2026-10-28T04:00:00Z", score: 95, maxScore: 100}}};
  assert.equal(learningNextStep({...ready, assignment: pending}).action, "result");
  const html = renderLearningHome({...ready, assignment: pending}, "nonce");
  assert.match(html, /Iterator &lt;practice&gt;/);
  assert.doesNotMatch(html, /100 \/ 100점/);
  assert.match(html, /이번 제출 점수<\/dt><dd>아직 공개되지 않음/);
  assert.match(html, /이전 제출 중 최고점<\/dt><dd>95 \/ 100점/);
  assert.match(html, /접수번호 <code>bsub_new/);
  assert.match(html, /13:50:00/);
  assert.match(html, /과제·자료·제출 도구/);
  assert.match(html, /자동 저장은 공식 제출이나 채점을 시작하지 않습니다/);
});

test("a confirmed receipt offers a read before a new upload even without a local folder", () => {
  for (const state of ["received", "verifying", "accepted", "queued", "running", "graded", "result_pending", "published"]) {
    for (const hasAssignmentFolder of [true, false]) {
      const latestSubmission = {id: "bsub_new", state};
      const current = {...ready, hasAssignmentFolder, assignment: {...assignment, latestSubmission}};
      assert.equal(learningNextStep(current).action, "result");
      const home = renderLearningHome(current, "n");
      const actions = home.split('aria-labelledby="submit"')[1]?.split("</section>")[0]!;
      assert.match(actions, /data-action="result" class="primary">이번 제출 결과 확인/);
      assert.doesNotMatch(home, /data-action="submit" class="primary"/);
      if (!hasAssignmentFolder) {
        assert.match(actions, /data-action="submit" disabled/);
        assert.match(home, /폴더 없이 조회 가능/);
      }
      if (state !== "published") {
        assert.match(home, /다시 제출할 필요는 없습니다/);
        assert.match(actions, /수정한 답안 제출/);
      }
    }
  }
});

test("neither current nor newer submissions can be listed as the previous best", () => {
  for (const previousBest of [
    {submissionId: "current", receivedAt: "2026-10-28T04:00:00Z", score: 99, maxScore: 100},
    {submissionId: "newer", receivedAt: "2026-10-30T04:00:00Z", score: 99, maxScore: 100},
  ]) {
    const latestSubmission = {id: "current", state: "queued", receivedAt: "2026-10-29T04:00:00Z", previousBest};
    const home = renderLearningHome({...ready, assignment: {...assignment, latestSubmission}}, "n");
    const panel = resultHtml(assignment, {...latestSubmission, rubric: [], diagnostics: []}, "current", "내 제출");
    for (const html of [home, panel]) assert.doesNotMatch(html, /99 \/ 100점/);
  }
});

test("graded and result-pending receipts identify the same current step and next action in home and details", () => {
  for (const state of ["graded", "result_pending"]) {
    const label = "채점 완료 · 공개 대기";
    const receipt = {id: "submission", state, score: 81, maxScore: 100};
    const home = renderLearningHome({...ready, assignment: {...assignment, latestSubmission: receipt}}, "nonce");
    const detail = resultHtml(assignment, {...receipt, rubric: [], diagnostics: []}, receipt.id, "이번 제출");
    assert.equal(submissionLabel(state), label);
    assert.equal(receiptProgress(state).find(step => step.current)?.label, label);
    for (const html of [home, detail]) {
      assert.match(html, /<li aria-current="step">채점 완료 · 공개 대기<\/li>/);
      assert.match(html, /다시 제출할 필요는 없습니다/);
      assert.match(html, state === "result_pending" ? /공개 결과를 준비 중/ : /교수자가 결과를 공개한 뒤/);
      assert.doesNotMatch(html, /81 \/ 100점/);
    }
  }
  assert.equal(receiptProgress("running").find(step => step.current)?.label, "채점 중");
  assert.equal(receiptProgress("published").find(step => step.current)?.label, "결과 공개");
});

for (const code of ["worker_interrupted", "sandbox_execution_failed"]) {
test(`only affected bundle receipts show the same manual recovery guidance in home and results for ${code}`, () => {
  const raw = {submission_id:"bsub_current", state:"infra_failed", delivery_mode:"bundle",
    failure:{code,message:"PRIVATE_DIAGNOSTIC"},score:0,max_score:100};
  const latestSubmission = normalizeSubmission({submission:raw})!;
  assert.equal(latestSubmission.gradingInterrupted, true);
  assert.equal(normalizeSubmission({...raw, delivery_mode:"git"})?.gradingInterrupted, undefined);
  assert.equal(normalizeSubmission({...raw, state:"running"})?.gradingInterrupted, undefined);
  assert.equal(normalizeSubmission({...raw, failure:{code:"workspace_preparation_failed"}})?.gradingInterrupted, undefined);
  const state = {...ready, assignment:{...assignment, latestSubmission}, hasAssignmentFolder:false};
  assert.equal(learningNextStep(state).action, "result");
  const home = renderLearningHome(state, "nonce");
  const detail = resultHtml(assignment, {...latestSubmission, rubric:[], diagnostics:[]}, latestSubmission.id, "이번 제출");
  for (const html of [home, detail]) {
    assert.match(html, /채점 중단 · 접수 유지/);
    assert.match(html, /bsub_current/);
    assert.match(html, /0점으로 처리되지.*자동으로 재개되지.*교수자에게 접수번호.*같은 답안.*다시 확인/);
    assert.doesNotMatch(html, /PRIVATE_DIAGNOSTIC|0 \/ 100점|공식 제출을 다시 진행/);
  }
});
}

test("student portal uses an explicit web origin and never converts an API port or accepts credentials", () => {
  assert.equal(configuredStudentPortalBase({globalValue: "https://school.example", workspaceValue: "https://attacker.example"}), "https://school.example");
  assert.equal(configuredStudentPortalBase({workspaceValue: "https://attacker.example", workspaceFolderValue: "https://other.example"}), "");
  assert.equal(studentPortalUrl("https://school.example:20010/", "come2201"), "https://school.example:20010/app/student?course_key=come2201");
  assert.equal(studentPortalUrl("https://school.example:20000"), "https://school.example:20000/app/student");
  assert.equal(studentPortalUrl("http://127.0.0.1:18183"), "http://127.0.0.1:18183/app/student");
  assert.equal(studentPortalUrl("https://school.example", "bad&token=secret"), "https://school.example/app/student");
  for (const origin of ["https://user:password@school.example", "https://school.example/student", "https://school.example?token=secret", "https://school.example#secret", "file:///tmp/student", "javascript:alert(1)", "http://192.168.0.2:20010", "http://school.example", ""]) {
    assert.throws(() => studentPortalUrl(origin));
  }
});

test("receipt time is server-provided and validated rather than guessed from the client clock", () => {
  assert.equal(normalizeSubmission({submission_id: "s", state: "queued", received_at: "invalid"})?.receivedAt, undefined);
  assert.equal(normalizeSubmission({submission_id: "s", state: "queued", received_at: "2026-10-29T04:50:00Z"})?.receivedAt, "2026-10-29T04:50:00Z");
  assert.match(submissionTime(undefined), /서버 제공 시각 없음/);
  assert.match(submissionTime("2026-10-29T04:50:00Z"), /13:50:00/);
  assert.equal(normalizeAssignments([{assignment_id:"a",title:"Lab",course_key:"come2201"}])[0]?.courseKey, "come2201");
});
