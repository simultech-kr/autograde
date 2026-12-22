import type { GradingProgress } from "../../lib/contracts/instructor";
import { formatTime } from "./query";
import styles from "./dashboard.module.css";

function duration(seconds: number) {
  if (seconds < 60) return `${seconds}초`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}분 ${seconds % 60}초`;
  return `${Math.floor(seconds / 3600)}시간 ${Math.floor(seconds / 60) % 60}분`;
}

export function GradingStatus({ progress: p, scope, asOf, inactive, pendingView, changed, onPending, operations }: {
  progress: GradingProgress; scope: string; asOf: string; inactive: boolean; pendingView: boolean;
  changed: boolean; onPending: () => void; operations: boolean;
}) {
  const pending = p.waiting + p.running;
  const other = p.submitted - pending - p.completed;
  const elapsed = p.oldest_pending_at ? Math.floor((Date.parse(asOf) - Date.parse(p.oldest_pending_at)) / 1000) : -1;
  if (!pending && !p.awaiting_publication && !changed) return null;
  return (
    <section className={styles.grading} aria-label="채점 진행 현황" data-testid="grading-progress">
      <div className={styles.gradingHeading}>
        <strong>채점 진행 현황</strong>
        <span>{scope} · 학생별 최신 제출 기준</span>
        <span>{inactive ? "자동 확인 멈춤 · " : ""}{formatTime(asOf)} 기준</span>
      </div>
      <div className={styles.gradingStats} role="status" aria-atomic="true">
        <span>채점 대기 <b>{p.waiting}건</b></span>
        <span>채점 중 <b>{p.running}건</b></span>
        <span>채점 완료 <b>{p.completed}건</b>{p.awaiting_publication > 0 && ` (공개 대기 ${p.awaiting_publication}건 포함)`}</span>
        {other > 0 && <span>거절·처리 오류 등 <b>{other}건</b></span>}
      </div>
      {p.submitted > 0 && <progress aria-label="최신 제출 중 채점 완료" max={p.submitted} value={p.completed} />}
      <div className={styles.gradingFoot}>
        <span>{pending ? <>
          {elapsed >= 0 && <strong>가장 오래된 미완료 제출 · 접수 후 {duration(elapsed)} </strong>}
          {elapsed >= 120
            ? <>완료 건수가 늘지 않으면 {operations
              ? <><a href="/instructor/operations">서버·실습실 운영</a>에서 채점 작업자를 확인하세요.</>
              : "운영자에게 채점 작업자 점검을 요청하세요."}</>
            : "접수된 답안은 다시 제출할 필요가 없습니다."}
        </> : p.awaiting_publication ? "채점 완료 후 공개를 기다리는 점수는 학생에게 보이지 않습니다."
          : "현재 채점을 기다리거나 채점 중인 제출이 없습니다."}</span>
        {pending > 0 && !pendingView && <button type="button" className={styles.secondary}
          data-testid="show-pending" onClick={onPending}>대기·채점 중 {pending}건 보기</button>}
      </div>
    </section>
  );
}
