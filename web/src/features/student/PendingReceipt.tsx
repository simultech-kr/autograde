import {scoreText, submissionState, timeText, type CourseData, type Receipt} from "./model.ts";
import type {WebReceipt} from "./webSubmission.ts";
import {activeGradingSeconds, newerSubmission} from "./scoreboard.ts";
import s from "./student.module.css";

type PendingProps = {
  receipt: Receipt;
  checkedAt: string;
  dueAt?: string | null;
  stale?: boolean;
  state: {stage: number; hint: string};
};

/** Elapsed time is measured at the last server check, never a countdown. */
function elapsedLabel(seconds: number) {
  return seconds < 60 ? `${seconds}초` : seconds < 3600 ? `${Math.floor(seconds / 60)}분` : `${Math.floor(seconds / 3600)}시간`;
}

// This is the focus target after a successful POST. Announce changes of stage
// or score, not the time each background poll completed.
export function WebSubmissionProgress({receipt, attempt, data, stale, recovering}: {
  receipt: WebReceipt; attempt?: Receipt; data: CourseData | null; stale: boolean; recovering: boolean;
}) {
  const matched = !stale && attempt && data?.student_key === receipt.student_key &&
    data.course.course_key === receipt.course_key && data.assignment_scope === receipt.assignment_id &&
    attempt.submission_id === receipt.submission_id && attempt.assignment_id === receipt.assignment_id ? attempt : null;
  const state = matched ? submissionState(matched) : null;
  const newer = data && newerSubmission(data, matched);
  const elapsed = matched && data
    ? Math.floor((Date.parse(data.server_time) - Date.parse(receipt.received_at)) / 1000) : 0;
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
      {matched && state ? <><strong>{newer && "웹 제출 "}버전 {matched.version} · {state.label}</strong>
        {state.scored ? <> · {!newer && "이번 제출 "}<strong>{scoreText(matched.score, matched.max_score)}</strong></> :
          state.stage >= 0 || matched.grading_interrupted ? <> · {state.hint}</> : null}
        {newer && <><br /><strong>최신 제출 버전 {newer.version} · {submissionState(newer).label}</strong></>}</> :
        recovering ? "접수는 유지됩니다. 같은 답안을 다시 보내지 않고 처리 상태만 자동으로 조회합니다." :
        stale ? "현재 처리 상태를 확인할 수 없습니다. 접수번호를 보관하세요." : null}
    </p>
    {state && <WaitAdvice seconds={elapsed} stage={state.stage} showElapsed />}
    <div><span>접수번호 <code className={s.mono}>{receipt.submission_id}</code></span>
      {state?.scored && <button type="button" className={s.quiet} onClick={() =>
        document.getElementById("score-title-" + receipt.assignment_id)?.focus()}>
        {newer && matched ? `버전 ${matched.version} 점수와 이전 최고점 보기` : "점수와 이전 최고점 보기"}
      </button>}
    </div>
  </section>;
}

function WaitAdvice({seconds, stage, showElapsed}: {seconds:number; stage:number; showElapsed?:boolean}) {
  if (stage < 0 || stage >= 4) return null;
  const longWait = seconds >= activeGradingSeconds;
  // Publication can intentionally wait for a deadline or the instructor.
  // It is not a slow grading job, even if the receipt is several days old.
  if (!Number.isFinite(seconds) || seconds < (stage === 3 ? activeGradingSeconds : 30)) return null;
  return <p>
    {showElapsed && stage < 3 && <>확인 시점 기준 접수 후 {elapsedLabel(seconds)} 경과 · </>}
    {longWait ? <>이 화면을 떠나도 접수는 유지됩니다. ‘내 점수’의 ‘공식 제출 이력’에서 접수번호로 확인하세요.
      {stage < 3 && " 상태가 계속 바뀌지 않으면 교수자에게 접수번호를 알려 주세요."}</>
      : "동시에 제출한 답안이 많으면 채점이 길어질 수 있습니다."}
  </p>;
}

/** Use the same server snapshot as the status, never the workstation clock or an ETA. */
export function PendingReceipt({receipt, checkedAt, dueAt, stale, state}: PendingProps) {
  const received = Date.parse(receipt.received_at), checked = Date.parse(checkedAt);
  const beforeDeadline = dueAt && received < Date.parse(dueAt) && Date.parse(dueAt) <= checked;
  const seconds = Math.floor((checked - received) / 1000);
  return <div className={s.pendingReceipt} data-stale={stale || undefined}>
    <div>
      <strong>{stale ? "마지막 접수 기록" : beforeDeadline ? "마감 전 공식 제출 접수 완료" : "공식 제출 접수 완료"} · 버전 {receipt.version}</strong>
      {!stale && state.stage < 3 && seconds > 0 && <span>확인 시점 기준 접수 후 {elapsedLabel(seconds)}</span>}
    </div>
    <p>{stale ? "최신 처리 상태를 확인하지 못했습니다. ‘상태 새로고침’으로 확인하세요." : state.hint}</p>
    {!stale && <WaitAdvice seconds={seconds} stage={state.stage} />}
    <div>
      <time dateTime={receipt.received_at}>{timeText(receipt.received_at, "second")} KST</time>
      <span>접수번호 <code className={s.mono}>{receipt.submission_id}</code></span>
    </div>
  </div>;
}
