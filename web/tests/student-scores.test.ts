import test from "node:test";
import assert from "node:assert/strict";
import {beforeHistoryWindow, canStartAssignment, historicalComparison, newerSubmission, previousBest, scoreChange, scoreFollowUp, scoreRefreshSeconds, scoreRows, scoreRowState, visibleCourseAssignments} from "../src/features/student/scoreboard.ts";
import type {CourseData, Receipt} from "../src/features/student/model.ts";

const row: Receipt = {assignment_id: "a1", assignment_key: "p1", title: "Practice", submission_id: "s2", received_at: "2026-11-01T01:00:00Z", state: "queued", code_version: "c".repeat(64), score: null, max_score: null, published_at: null, version: 2, previous_best_id: "s1", previous_best_score: 9, previous_best_max_score: 10};
const overview = (): CourseData["overview"] => ({assignments: [
  {assignment_id: "a1", assignment_key: "p1", title: "Practice", opens_at: null, due_at: null, accepted_at: null},
  {assignment_id: "a2", assignment_key: "p2", title: "Next practice", opens_at: null, due_at: null, accepted_at: null},
], latest: [{...row}], history: [{...row}], latest_truncated: false, assignments_truncated: false, history_truncated: false, limit: 100});

test("fast score reads are bounded by the receipt, including an incomplete publication", () => {
  const at = Date.parse(row.received_at);
  for (const state of ["received", "accepted", "queued", "running", "graded", "published"]) {
    const pending = {...row, state};
    assert.equal(scoreRefreshSeconds(at + 59_999, pending), state === "running" ? 1 : 3);
    assert.equal(scoreRefreshSeconds(at + 60_000, pending), state === "running" ? 1 : 3);
    assert.equal(scoreRefreshSeconds(at + 119_999, pending), state === "running" ? 1 : 3);
    assert.equal(scoreRefreshSeconds(at + 120_000, pending), 15);
  }
  const published = {...row, state:"published", score:0, max_score:10, published_at:row.received_at};
  assert.equal(scoreRefreshSeconds(at, published), 15);
  assert.equal(scoreRefreshSeconds(at, {...published, published_at:null}), 3);
  assert.equal(scoreRefreshSeconds(at, undefined, row.received_at), 3);
  assert.equal(scoreRefreshSeconds(at + 60_000, undefined, row.received_at), 15);
  for (const publication_wait of ["manual", "after_deadline"] as const) {
    assert.equal(scoreRefreshSeconds(at + 5000, {...row, state:"graded", publication_wait}), 15);
    assert.equal(scoreRefreshSeconds(at + 61_000, {...row, state:"graded", publication_wait}), 15);
  }
  assert.equal(scoreRefreshSeconds(at, {...row, received_at:"invalid"}), 15);
  assert.equal(scoreRefreshSeconds(at - 1, row), 15);
  assert.equal(scoreRefreshSeconds(at, undefined), 15);
  for (const state of ["result_pending", "rejected", "infra_failed", "assessment_failed", "failed", "unknown"]) {
    assert.equal(scoreRefreshSeconds(at, {...row, state}), 15);
  }
});

test("the previous best is a receipt identity, while change uses only the adjacent version", () => {
  const first = {...row, state:"published", published_at:row.received_at, version:1, score:9, max_score:10, submission_id:"s1"};
  const second = {...first, version:2, score:7.1, submission_id:"s2"};
  const third = {...first, version:3, score:7.2, submission_id:"s3", previous_best_at:first.received_at};
  // Equal receipt times, out-of-order rows and other assignments must not affect matching.
  const other = {...second, submission_id:"s4", assignment_id:"a2", score:10};
  const history = [third, other, first, second];
  assert.equal(previousBest(third, history), first);
  assert.deepEqual(scoreChange(third, history), {version:2, delta:0.1});
  assert.deepEqual(scoreChange(second, history), {version:1, delta:-1.9});
  assert.deepEqual(scoreChange({...third,score:7.1}, history), {version:2, delta:0});
  assert.equal(scoreChange(first, history), undefined);
  assert.equal(scoreChange(third, [first,other]), undefined);
  for (const bad of [{state:"queued"}, {published_at:null}, {score:null}, {score:-1}, {score:11}, {max_score:11}]) {
    assert.equal(scoreChange(third, [first,{...second,...bad}]), undefined);
    assert.equal(scoreChange({...third,...bad}, history), undefined);
  }
  for (const bad of [{assignment_id:"a2"}, {submission_id:"s2"}, {version:4}, {score:8}, {max_score:11},
    {published_at:null}, {state:"graded"}, {received_at:"2026-11-02T01:00:00Z"}]) {
    assert.equal(previousBest(third, [{...first,...bad}]), undefined);
  }
});

test("an older recovered receipt compares only complete earlier public versions, breaking ties by receipt order", () => {
  const first = {...row, state:"published", published_at:row.received_at, version:1, score:2, max_score:10, submission_id:"s1"};
  const recovered = {...first, version:2, score:4, submission_id:"s2", previous_best_id:undefined};
  const latest = {...first, version:3, score:6, submission_id:"s3"};
  const history = [latest, recovered, first];
  const comparison = historicalComparison(recovered, history)!;
  assert.equal(comparison.score, 4);
  assert.equal(comparison.previous_best_score, 2);
  assert.equal(previousBest(comparison, history), first);
  assert.equal(historicalComparison(first, history)!.previous_best_id, undefined);
  assert.equal(historicalComparison(recovered, [latest, recovered]), undefined);
  assert.equal(historicalComparison(latest, [first, first]), undefined);
  assert.equal(historicalComparison(latest, [first, {...recovered, assignment_id:"other"}]), undefined);
  const equal = {...recovered, score:first.score};
  assert.equal(historicalComparison(latest, [equal, first])!.previous_best_id, "s2");
  assert.equal(historicalComparison(latest, [first, equal])!.previous_best_id, "s2");
  for (const hidden of [{state:"graded"}, {published_at:null}, {score:11}]) {
    assert.equal(historicalComparison(latest, [first, {...recovered, ...hidden}])!.previous_best_id, "s1");
  }
  assert.equal(historicalComparison(recovered, [{...first, score:0}])!.previous_best_score, 0);
  assert.equal(historicalComparison(recovered, [{...first, state:"queued"}])!.previous_best_id, undefined);
});

test("an old receipt beyond a full targeted history is distinct from a delayed new result", () => {
  const data = overview(), older = {...row, received_at:"2026-10-31T01:00:00Z"};
  data.history = Array.from({length:100}, (_, n) => ({...row, version:101-n, submission_id:"s"+(101-n)}));
  assert.equal(beforeHistoryWindow(data, older), false);
  data.history_truncated = true;
  assert.equal(beforeHistoryWindow(data, older), true);
  assert.equal(beforeHistoryWindow(data, row), false);
  assert.equal(beforeHistoryWindow(data, {...row, received_at:"2026-11-02T01:00:00Z"}), false);
  assert.equal(beforeHistoryWindow(data, {...older, assignment_id:"other"}), false);
  assert.equal(beforeHistoryWindow({...data, history:[]}, older), false);
});

test("student score rows distinguish missing, queued, private and public results", () => {
  const data = overview(), rows = scoreRows(data);
  assert.equal(scoreRowState(rows[0]).label, "채점 대기");
  assert.equal(scoreRowState(rows[0]).scored, false);
  assert.equal(rows[0].receipt?.previous_best_score, 9);
  assert.equal(scoreRowState(rows[1]).label, "공식 제출 전");
  for (const state of ["graded", "result_pending"]) {
    data.latest[0] = {...row, state, score: 3, max_score: 10};
    const waiting = scoreRowState(scoreRows(data)[0]);
    assert.equal(waiting.scored, false);
    assert.equal(waiting.label, "채점 완료 · 공개 대기");
    assert.match(waiting.hint, /다시 제출할 필요는 없습니다/);
  }
  data.latest[0] = {...data.latest[0], state: "published", published_at: "2026-11-01T01:02:00Z"};
  assert.equal(scoreRowState(scoreRows(data)[0]).scored, true);
  assert.equal(scoreRows(data)[0].receipt?.score, 3);
});

test("bounded data never labels an unlisted receipt as non submission", () => {
  const data = overview(); data.latest_truncated = true;
  const rows = scoreRows(data);
  assert.equal(rows[0].missingIsUnknown, false);
  assert.equal(rows[1].missingIsUnknown, true);
  assert.equal(scoreRowState(rows[1]).label, "제출 기록 추가 확인 필요");
});

test("latest receipts outside the bounded assignment page remain visible once", () => {
  const data = overview(); data.assignments = data.assignments.slice(1);
  const rows = scoreRows(data);
  assert.deepEqual(rows.map(item => item.assignment_id), ["a1", "a2"]);
  assert.equal(rows[0].receipt?.submission_id, "s2");
  assert.deepEqual(scoreRows({...data, assignments: [], latest: []}), []);
});

test("a newer attempt must be another version of this scoped assignment", () => {
  const newer = {...row, submission_id:"s3", version:3};
  const data = {assignment_scope:"a1", overview:overview()} as CourseData;
  data.overview.latest = [{...newer, assignment_id:"a2"}];
  assert.equal(newerSubmission(data,row), undefined);
  for (const other of [row, {...newer,version:2}, {...newer,version:1}, {...newer,submission_id:"s2"}]) {
    data.overview.latest = [other];
    assert.equal(newerSubmission(data,row), undefined);
  }
  data.overview.latest = [newer];
  assert.equal(newerSubmission(data,null), undefined);
  assert.equal(newerSubmission({...data, assignment_scope:"a2"},row), undefined);
  assert.equal(newerSubmission(data,row),newer);
});

test("revision needs a valid published partial score and the same currently accessible assignment", () => {
  const data=overview(), now=Date.parse(row.received_at);
  const scored={...row,state:"published",published_at:row.received_at,score:3,max_score:10};
  const assignment={...data.assignments[0],due_at:row.received_at};
  assert.equal(scoreFollowUp(assignment,row,now-1),null);
  assert.equal(scoreFollowUp(assignment,{...scored,score:11},now-1),null);
  assert.equal(scoreFollowUp(assignment,scored,now-1),"retry");
  assert.equal(scoreFollowUp(assignment,scored,now),"closed");
  assert.equal(scoreFollowUp(assignment,{...scored,score:10},now),"complete");
  assert.equal(scoreFollowUp(data.assignments[1],scored,now),"unavailable");
  assert.equal(scoreFollowUp({...assignment,opens_at:row.received_at},scored,now-1),"unavailable");
  assert.equal(scoreFollowUp(undefined,scored,now),"unavailable");
  assert.equal(scoreFollowUp(data.assignments[0],scored,now),"retry");
});

test("a cached Python web grant cannot suggest a new submission past the deadline", () => {
  const data = overview(), now = Date.parse(row.received_at);
  const assignment = {...data.assignments[0], environment_package:"python-3.12" as const, due_at:row.received_at, web_submission_revision:"a".repeat(64)};
  const [entry] = scoreRows({...data, assignments:[assignment], latest:[]});
  assert.match(scoreRowState(entry,now-1).hint, /\.py 파일/);
  assert.match(scoreRowState(entry,now).hint, /마감이 지났습니다/);
  assert.doesNotMatch(scoreRowState({...entry,missingIsUnknown:true},now-1).hint, /\.py 파일/);
});

test("course and score cards agree on which Python actions have been granted", () => {
  const data = overview(), now = Date.parse(row.received_at);
  for (const [web,zip,expected,excluded] of [
    [true,true,/브라우저에서 실습/,/IDE에서 공식 제출/],
    [true,false,/\.py 파일/,/브라우저에서 실습|연습 ZIP/],
    [false,true,/연습 ZIP.*IDE에서 공식 제출/,/브라우저에서 실습|웹에서 공식 제출/],
    [false,false,/IDE/,/브라우저에서 실습|웹에서 공식 제출|연습 ZIP/],
  ] as const) {
    const assignment = {...data.assignments[0],environment_package:"python-3.12" as const,has_submission:false,
      web_submission_revision:web?"a".repeat(64):undefined,practice_zip:zip};
    const list = {...data,assignments:[assignment],latest:[],latest_truncated:true};
    const [entry] = scoreRows(list);
    const [card] = visibleCourseAssignments(list,"open",now);
    assert.equal(canStartAssignment(entry,now),true);
    assert.equal(card.state.hint,scoreRowState(entry,now).hint);
    assert.match(card.state.hint,expected);
    assert.doesNotMatch(card.state.hint,excluded);
  }
});

test("first-attempt prompts are suppressed outside the open window or with an uncertain result", () => {
  const data = overview(), now = Date.parse(row.received_at);
  const assignment = {...data.assignments[0],opens_at:row.received_at,environment_package:"python-3.12" as const,
    practice_zip:true,web_submission_revision:"a".repeat(64)};
  const list = {...data,assignments:[assignment],latest:[]};
  const [entry] = scoreRows(list);
  assert.equal(canStartAssignment(entry,now-1),false);
  assert.equal(canStartAssignment(entry,now),true);
  assert.equal(canStartAssignment(entry,now,true),false);
  assert.equal(canStartAssignment({...entry,missingIsUnknown:true},now),false);
  assert.equal(canStartAssignment({...entry,assignment:undefined},now),false);
  assert.equal(canStartAssignment({...entry,receipt:row},now),false);
  assert.equal(canStartAssignment(entry,NaN),false);
  assert.deepEqual(visibleCourseAssignments(list,"open",now-1),[]);
  assert.equal(scoreRowState(entry,now-1).label,"공개 예정");
  assert.match(scoreRowState(entry,now,true).hint,/새로고침/);
  assert.doesNotMatch(visibleCourseAssignments(list,"all",now,null,true)[0].state.hint,/브라우저에서 실습/);
});

test("assignment filters distinguish active grading, provisional scores, and publication", () => {
  const data = overview();
  const visible = (filter: string) => visibleCourseAssignments(data, filter, Date.now()).map(item => item.assignment.assignment_id);
  for (const [state, expected] of [["queued", "pending"], ["graded", "awaiting_publication"], ["published", "completed"]]) {
    data.latest[0] = {...row, state, score: 0, max_score: 10, published_at: state === "published" ? row.received_at : null};
    for (const filter of ["pending", "awaiting_publication", "completed"])
      assert.deepEqual(visible(filter), filter === expected ? ["a1"] : []);
  }
});

test("open assignments stay selectable when the course receipt list is truncated", () => {
  const data = overview();
  data.latest_truncated = true;
  const untouched = {...data.assignments[1], has_submission: false};
  const now = Date.parse(row.received_at);
  data.assignments = [untouched,
    {...untouched, assignment_id: "past", due_at: row.received_at},
    {...untouched, assignment_id: "older", has_submission: true},
    {...untouched, assignment_id: "unknown", has_submission: undefined}];
  assert.deepEqual(visibleCourseAssignments(data, "open", now).map(item => item.assignment.assignment_id), ["a2"]);
  const rest = scoreRows(data).filter(item => !item.receipt);
  assert.deepEqual(rest.map(item => item.assignment_id), data.assignments.map(item => item.assignment_id));
  assert.deepEqual(rest.map(item => item.missingIsUnknown), [false, false, true, true]);
});
