import type { GradingActivity, GradingPhase, GradingProgress } from "../../lib/contracts/instructor";
import { interruptedSubmissionsURL } from "./downloads";
import { formatTime } from "./query";
import styles from "./dashboard.module.css";

function duration(seconds: number) {
  if (seconds < 60) return `${seconds}초`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}분 ${seconds % 60}초`;
  return `${Math.floor(seconds / 3600)}시간 ${Math.floor(seconds / 60) % 60}분`;
}

function Phase({ phase, label }: { phase: GradingPhase; label: string }) {
  return <div>
    <dt>{label} {phase.count}건</dt>
    <dd>{phase.oldest_seconds !== null ? <>최장 <strong>{duration(phase.oldest_seconds)}</strong></>
      : phase.count ? null : "—"}
      {phase.delayed > 0 && <span>2분 이상 {phase.delayed}건</span>}
      {phase.unknown > 0 && <span>시간 미확인 {phase.unknown}건</span>}
    </dd>
  </div>;
}

function Activity({ activity, pending }: { activity: GradingActivity; pending: number }) {
  const {waiting, running, finished_last_120s: finished} = activity;
  const older = waiting.count + running.count - pending;
  return <div className={styles.activity} data-testid="grading-activity">
    <div className={styles.activityTitle}>
      <strong>전체 제출 처리 시간</strong>
      {older > 0 && <span>이전 제출 {older}건도 처리 중</span>}
    </div>
    <dl>
      <Phase phase={waiting} label="대기"/>
      <Phase phase={running} label="채점 실행"/>
      <div><dt>최근 2분간 채점 완료</dt><dd><strong>{finished}건</strong></dd></div>
    </dl>
  </div>;
}

function Advice({ activity, operations }: { activity: GradingActivity; operations: boolean }) {
  const { waiting, running, unconfirmed, finished_last_120s: finished } = activity;
  const long = (waiting.oldest_seconds ?? 0) > 300 || (running.oldest_seconds ?? 0) > 300;
  const check = long || running.delayed || (waiting.delayed && !finished);
  return <span data-testid="grading-advice">
    {unconfirmed > 0 && <strong>답안 보관 확인 필요 {unconfirmed}건 · 접수번호를 대조하세요. </strong>}
    {waiting.unknown + running.unknown > 0 && <>시각을 확인할 수 없는 제출이 있습니다. 서버 시계를 확인하세요. </>}
    {check ? <>
      {operations ? <>{waiting.delayed > 0 && "채점 작업자 상태를 확인하세요. "}
        {running.delayed > 0 && "채점 실행 시간 제한과 작업자 로그를 확인하세요. "}
        <a href="/instructor/operations">서버·실습실 운영 열기</a></> :
        <>운영자에게 {[waiting.delayed > 0 && "작업자 상태", running.delayed > 0 && "실행 시간 제한"].filter(Boolean).join("와 ")} 점검을 요청하세요.</>}
    </> : waiting.delayed > 0 ? <>최근에 완료된 채점이 있습니다. 대기 건수가 줄어드는지 확인하세요.</> : null}
    {!unconfirmed && <> 접수된 답안은 다시 제출할 필요가 없습니다.</>}
  </span>;
}

export function GradingStatus({ progress: p, courseKey, scope, asOf, inactive, pendingView, changed, onPending, operations }: {
  progress: GradingProgress; courseKey: string; scope: string; asOf: string; inactive: boolean; pendingView: boolean;
  changed: boolean; onPending: () => void; operations: boolean;
}) {
  const pending = p.waiting + p.running;
  const interrupted = p.interrupted;
  const recovery = interrupted && interruptedSubmissionsURL(courseKey);
  const other = p.submitted - pending - p.completed - (interrupted?.latest ?? 0);
  const elapsed = p.oldest_pending_at ? Math.floor((Date.parse(asOf) - Date.parse(p.oldest_pending_at)) / 1000) : -1;
  if (!interrupted && !pending && !p.activity && !p.awaiting_publication && !changed) return null;
  return (
    <section className={styles.grading} aria-label="채점 진행 현황" data-testid="grading-progress">
      <div className={styles.gradingHeading}>
        <strong>채점 진행 현황</strong>
        <span>{scope}</span>
        <span>{inactive ? "자동 확인 멈춤 · " : ""}{formatTime(asOf)} 기준</span>
      </div>
      <div className={styles.gradingStats} role="status" aria-atomic="true">
        <strong>학생별 최신 제출</strong>
        <span>채점 대기 <b>{p.waiting}건</b></span>
        <span>채점 중 <b>{p.running}건</b></span>
        <span>채점 완료 <b>{p.completed}건</b>{p.awaiting_publication > 0 && ` (공개 대기 ${p.awaiting_publication}건 포함)`}</span>
        {Boolean(interrupted?.latest) && <span>채점 중단 <b>{interrupted?.latest}건</b></span>}
        {other > 0 && <span>거절·처리 오류 등 <b>{other}건</b></span>}
      </div>
      {p.submitted > 0 && <progress aria-label="최신 제출 중 채점 완료" max={p.submitted} value={p.completed} />}
      {interrupted && <div className={styles.interruption} data-testid="grading-interruption">
        <div role="status" aria-atomic="true">
          <strong>채점 중단 · 최신 제출 {interrupted.latest}건 · 이전 제출 {interrupted.earlier}건</strong>
          {interrupted.latest > 0
            ? "재제출을 요청하기 전에 접수한 답안과 중단 원인을 확인하세요."
            : "더 최근에 제출한 답안이 있습니다. 이전 접수는 개별적으로 확인하세요."}
        </div>
        {recovery && <a className={styles.secondary} href={recovery}>분반 전체 중단 내역</a>}
      </div>}
      {p.activity && <Activity activity={p.activity} pending={pending} />}
      <div className={styles.gradingFoot}>
        <div>
          {pending > 0 && elapsed >= 0 && <strong>최신 제출 중 최장 경과 · 접수 후 {duration(elapsed)} </strong>}
          {inactive ? "최근 조회 시점의 기록입니다. 새로고침 후 확인하세요."
          : p.activity ? <Advice activity={p.activity} operations={operations} />
          : pending ? elapsed >= 120
            ? <>완료 건수가 늘지 않으면 {operations
              ? <><a href="/instructor/operations">서버·실습실 운영</a>에서 채점 작업자를 확인하세요.</>
              : "운영자에게 채점 작업자 점검을 요청하세요."}</>
            : "접수된 답안은 다시 제출할 필요가 없습니다."
          : p.awaiting_publication ? "채점 완료 후 공개를 기다리는 점수는 학생에게 보이지 않습니다."
          : interrupted ? null : "현재 채점을 기다리거나 채점 중인 제출이 없습니다."}
        </div>
        {pending > 0 && !pendingView && <button type="button" className={styles.secondary}
          data-testid="show-pending" onClick={onPending}>대기·채점 중인 최신 제출 {pending}건 보기</button>}
      </div>
    </section>
  );
}
