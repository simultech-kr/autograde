import {portalTime} from "../../lib/portalTime.ts";
import {remainingSeconds} from "./model.ts";
import s from "./student.module.css";

export type Deadline = {dueAt: string | null; now: number};

function duration(seconds: number) {
  const minutes = Math.floor(seconds / 60);
  if (minutes >= 1440) return Math.floor(minutes / 1440) + "일 " + Math.floor(minutes % 1440 / 60) + "시간";
  if (minutes >= 60) return Math.floor(minutes / 60) + "시간 " + minutes % 60 + "분";
  return minutes + "분 " + String(seconds % 60).padStart(2,"0") + "초";
}

// Reuse the portal's server-adjusted clock. Only the threshold crossing is
// announced. Renewing a login never changes this assignment's deadline.
export function SubmissionDeadline({deadline, preview = false}: {deadline: Deadline; preview?: boolean}) {
  const {dueAt, now} = deadline;
  const seconds = remainingSeconds(dueAt, now);
  const urgent = Boolean(dueAt && seconds > 0 && seconds <= 120);
  return <div className={s.submissionDeadline} data-urgent={urgent || undefined}
    data-testid={preview ? "web-submission-deadline" : "practice-editor-deadline"}>
    <span>제출 마감 {dueAt ? <time dateTime={dueAt}>{portalTime(dueAt,"second")} KST</time> : "미설정"}</span>
    {dueAt && <strong role="timer" aria-live="off">{seconds ? duration(seconds) + " 남음" : "마감됨"}</strong>}
    <span role="status">{urgent && (preview
      ? "마감이 임박했습니다. 코드를 확인하고 공식 제출하세요."
      : "마감이 임박했습니다. ‘제출 전 확인하기’ 다음에 공식 제출하세요.")}</span>
  </div>;
}
