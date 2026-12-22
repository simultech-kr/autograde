import {scoreText, submissionState, timeText, type CourseData, type Receipt} from "./model.ts";
import type {WebReceipt} from "./webSubmission.ts";
import s from "./student.module.css";

type PendingProps = {
  receipt: Receipt;
  checkedAt: string;
  dueAt?: string | null;
  stale?: boolean;
  state: {stage: number; hint: string};
};

// This is the focus target after a successful POST. Announce changes of stage
// or score, not the time each background poll completed.
export function WebSubmissionProgress({receipt, attempt, data, stale, recovering}: {
  receipt: WebReceipt; attempt?: Receipt; data: CourseData | null; stale: boolean; recovering: boolean;
}) {
  const matched = !stale && attempt && data?.student_key === receipt.student_key &&
    data.course.course_key === receipt.course_key && data.assignment_scope === receipt.assignment_id &&
    attempt.submission_id === receipt.submission_id && attempt.assignment_id === receipt.assignment_id ? attempt : null;
  const state = matched ? submissionState(matched) : null;
  const due = data?.overview.assignments.find(item => item.assignment_id === receipt.assignment_id)?.due_at;
  const onTime = !stale && data && due && Date.parse(receipt.received_at) < Date.parse(due) &&
    Date.parse(due) <= Date.parse(data.server_time);
  return <section className={s.pendingReceipt} data-stale={stale || undefined} tabIndex={-1}
    data-web-receipt data-testid="web-submission-receipt" data-submission-id={receipt.submission_id}>
    <div>
      <strong>{receipt.replayed ? "공식 제출 접수 확인 · 기존 접수번호" : onTime ? "마감 전 공식 제출 접수 완료" : "웹 공식 제출 접수 완료"}</strong>
      <time dateTime={receipt.received_at}>{timeText(receipt.received_at,"second")} KST</time>
    </div>
    <p role="status" aria-atomic="true">
      {matched && state ? <><strong>버전 {matched.version} · {state.label}</strong>
        {state.scored ? <> · 이번 제출 <strong>{scoreText(matched.score, matched.max_score)}</strong></> :
          state.stage >= 0 ? <> · {state.hint}</> : null}</> :
        recovering ? "접수는 유지됩니다. 같은 답안을 다시 보내지 않고 처리 상태만 자동으로 조회합니다." :
        stale ? "현재 처리 상태를 확인할 수 없습니다. 접수번호를 보관하세요." : null}
    </p>
    <div><span>접수번호 <code className={s.mono}>{receipt.submission_id}</code></span>
      {state?.scored && <button type="button" className={s.quiet} onClick={() =>
        document.getElementById("score-title-" + receipt.assignment_id)?.focus()}>점수와 이전 최고점 보기</button>}
    </div>
  </section>;
}

/** Use the same server snapshot as the status, never the workstation clock or an ETA. */
export function PendingReceipt({receipt, checkedAt, dueAt, stale, state}: PendingProps) {
  const received = Date.parse(receipt.received_at), checked = Date.parse(checkedAt);
  const beforeDeadline = dueAt && received < Date.parse(dueAt) && Date.parse(dueAt) <= checked;
  const seconds = Math.floor((checked - received) / 1000);
  const elapsed = seconds < 60 ? `${seconds}초` : seconds < 3600 ? `${Math.floor(seconds / 60)}분` : `${Math.floor(seconds / 3600)}시간`;
  return <div className={s.pendingReceipt} data-stale={stale || undefined}>
    <div>
      <strong>{stale ? "마지막 접수 기록" : beforeDeadline ? "마감 전 공식 제출 접수 완료" : "공식 제출 접수 완료"} · 버전 {receipt.version}</strong>
      {!stale && state.stage < 3 && seconds > 0 && <span>확인 시점 기준 접수 후 {elapsed}</span>}
    </div>
    <p>{stale ? "최신 처리 상태를 확인하지 못했습니다. ‘상태 새로고침’으로 확인하세요." : state.hint}</p>
    <div>
      <time dateTime={receipt.received_at}>{timeText(receipt.received_at, "second")} KST</time>
      <span>접수번호 <code className={s.mono}>{receipt.submission_id}</code></span>
    </div>
  </div>;
}
