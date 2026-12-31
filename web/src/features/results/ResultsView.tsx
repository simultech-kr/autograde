import type { ReactNode } from "react";
import { MetricCard, StatusBadge, type StatusTone } from "../../components/InstructorUI";
import type { Assignment, ResultRow, Summary } from "../../lib/contracts/instructor";
import { assignmentDownloadsURL, submissionClassroomURL, submissionDownloadURL } from "./downloads";
import { assignmentLabel, assignmentLabels, assignmentTitle } from "./assignmentLabels";
import { formatTime, reviewSuffix, type ResultsQuery } from "./query";
import styles from "./dashboard.module.css";

export function SummaryCards({ summary }: { summary: Summary }) {
  return (
    <section aria-label="제출 요약" className={styles.metrics}>
      <MetricCard
        label="제출한 학생"
        value={summary.submitted_students}
        unit="명"
        description={`수강생 ${summary.active_students.toLocaleString("ko-KR")}명 중 · 중복 제외`}
      />
      <MetricCard
        label="미제출"
        value={summary.unsubmitted}
        unit="건"
        description="공개 과제 · 학생 × 과제 기준"
      />
      <MetricCard
        label="접수·채점 중"
        value={summary.pending}
        unit="건"
        description="아직 점수가 확정되지 않은 제출"
      />
      <MetricCard
        label="채점 완료"
        value={summary.completed}
        unit="건"
        description="공개 대기와 결과 공개 포함 · 만점 미달 포함"
      />
      <MetricCard
        label="확인 필요"
        value={summary.attention}
        unit="건"
        description="오류·만점 미달 등 · 완료와 중복 가능"
      />
    </section>
  );
}

export function ResultsOverview({ summary, assignmentLabel, stale }: { summary: Summary; assignmentLabel: string; stale?: boolean }) {
  return (
    <details className={styles.summary} data-testid="results-summary">
      <summary>
        <span><strong>{stale ? "갱신 전 목록 요약" : "제출 요약"}</strong><span className={styles.summaryScope}>{summary.scope === "course" ? "수업·분반 전체" : assignmentLabel}</span></span>
        {!stale && <span className={styles.summaryCounts}>제출 학생 <strong>{summary.submitted_students.toLocaleString("ko-KR")}명</strong> · 접수·채점 중 <strong>{summary.pending.toLocaleString("ko-KR")}건</strong> · 확인 필요 <strong>{summary.attention.toLocaleString("ko-KR")}건</strong></span>}
        <span className={styles.summaryIndicator} aria-hidden="true">⌄</span>
      </summary>
      <div className={styles.summaryBody}>
        <SummaryCards summary={summary} />
        <p className={styles.summaryNote}>
          명: 중복 제외 학생 · 건: 학생 × 과제 최신 상태 · 상태·학생 검색은 집계 제외 · 누적 제출 {summary.submission_attempts.toLocaleString("ko-KR")}회
        </p>
      </div>
    </details>
  );
}

const pendingStates = new Set(["received", "accepted", "queued", "running"]);
const completedStates = new Set(["graded", "published"]);
const failedStates = new Set(["rejected", "infra_failed", "assessment_failed", "failed"]);

// A lifecycle badge and a grade are different facts. In particular, an older
// grade must never make an in-flight or failed submission look successful.
export function resultPresentation(row: ResultRow): { tone: StatusTone; label: string; scored: boolean; note: string } {
  if (!row.submission_id) return { tone: "neutral", label: "미제출", scored: false, note: "제출 없음" };
  if (pendingStates.has(row.state)) return { tone: "info", label: row.status_label, scored: false, note: "점수 미확정" };
  if (row.interrupted && row.state === "infra_failed")
    return { tone: "warning", label: "채점 중단", scored: false, note: "점수 미확정 · 접수 확인" };
  if (failedStates.has(row.state)) return { tone: "error", label: row.status_label, scored: false, note: "오류 · 이력 확인" };
  if (completedStates.has(row.state) && row.score !== null && row.max_score !== null) {
    const partial = row.score < row.max_score;
    return {
      tone: partial || row.attention ? "warning" : "success",
      label: `${row.status_label}${partial ? " · 보완 필요" : row.attention ? " · 확인 필요" : ""}`,
      scored: true,
      note: partial ? "만점 미달 · 평가 항목 확인" : row.attention ? "제출 이력 확인" : "만점",
    };
  }
  return { tone: "warning", label: row.status_label, scored: false, note: "결과 확인 필요" };
}

export function refreshPresentation(state: {
  changed: boolean; paused: boolean; automatic: boolean; failed: boolean; loading: boolean; lastSuccess: string;
}): { tone: StatusTone; label: string } {
  if (state.changed) return { tone: "warning", label: "새 결과 반영 필요" };
  if (state.failed) return { tone: "error", label: state.lastSuccess ? "조회 실패 · 마지막 확인 결과 표시" : "조회 실패 · 결과 확인 필요" };
  if (state.paused) return { tone: "neutral", label: "자동 확인 일시 정지" };
  if (state.loading && state.lastSuccess) return { tone: "info", label: "새로 확인 중 · 마지막 확인 결과 표시" };
  if (!state.automatic) return { tone: "neutral", label: "수동 확인 모드" };
  if (!state.lastSuccess) return { tone: "info", label: state.loading ? "첫 결과 확인 중" : "서버 응답 확인 대기" };
  return { tone: "info", label: "자동 확인 켜짐" };
}

function Score({ value, max }: { value: number | null; max: number | null }) {
  if (value === null || max === null) return <span className={styles.muted}>—</span>;
  return (
    <span className={styles.scoreValue}>
      <strong>{value.toLocaleString("ko-KR", { maximumFractionDigits: 20 })}</strong>
      <span className={styles.scoreMax}> / {max.toLocaleString("ko-KR", { maximumFractionDigits: 20 })}점</span>
    </span>
  );
}

export function AssignmentDownloadsLink({ courseKey, assignment }: { courseKey: string; assignment?: Assignment }) {
  const url = assignment ? assignmentDownloadsURL(courseKey, assignment.assignment_id) : null;
  if (!url || !assignment) return null;
  return (
    <a className={styles.assignmentDownloadsLink} href={url} data-testid="assignment-downloads">
      등록 파일·제출물 다운로드
      <span className="sr-only">: {assignmentLabel(assignment).label}</span>
    </a>
  );
}

function GuidanceLink({ row, title, detail }: { row: ResultRow; title: string; detail: string }) {
  const guidance = row.instructor_guidance;
  if (!guidance && !row.can_write_guidance) return null;
  const acknowledged = guidance?.acknowledged_at;
  return (
    <a className={styles.guidanceLink} href={detail + "#submission-guidance"} data-testid="submission-guidance">
      <span>{!guidance ? "피드백 작성" : acknowledged ? "피드백 · 학생 확인" : "피드백 확인 대기"}</span>
      {acknowledged && <time dateTime={acknowledged}>{formatTime(acknowledged)}</time>}
      <span className="sr-only"> · {row.student_key}, {title}, 현재 표시된 제출{guidance && ", 피드백 열기"}</span>
    </a>
  );
}

// A course is omitted in the synthetic preview so sample receipts stay inert.
export function ResultsTable({ rows, courseKey = "", assignments = rows, caseIndex, studentResultsHref, query, empty, snapshotAt }: {
  rows: ResultRow[]; courseKey?: string; assignments?: Pick<Assignment, "assignment_id" | "title">[];
  caseIndex?: number | null; studentResultsHref?: string | null; query?: ResultsQuery; empty?: ReactNode; snapshotAt?: string;
}) {
  const labels = assignmentLabels(assignments);
  const caseAnchor = caseIndex != null && Number.isInteger(caseIndex) && caseIndex >= 1 && caseIndex <= 50
    ? `#review-case-${caseIndex}` : "";
  if (!rows.length) {
    if (empty !== undefined) return empty;
    return (
      <div className={styles.empty}>
        <h3>표시할 결과가 없습니다</h3>
        <p>선택한 과제와 상태, 학생 검색 조건을 확인해 주세요.</p>
      </div>
    );
  }

  // Grading progress can advance before a teacher replaces the rows they are reading.
  // Keep scores, submission links and their labels together, even on narrow cards.
  const statusLabel = snapshotAt ? "조회 당시 제출" : "최신 제출";
  const scoreLabel = snapshotAt ? "조회 당시 점수" : "최신 제출 점수";
  return (
    <table className={styles.table} data-snapshot-at={snapshotAt} role="table">
      <caption className={styles.tableCaption}>
        {snapshotAt
          ? <span className={styles.snapshotNote}><time dateTime={snapshotAt}>{formatTime(snapshotAt)} KST</time> 조회본 · 점수와 제출 ZIP은 이 시점 기준입니다.</span>
          : "1행 = 학생 1명 × 과제 1개 · 최신 제출 기준 · 시각은 한국 표준시(KST)"}
      </caption>
      <thead role="rowgroup">
        <tr role="row">
          <th scope="col" role="columnheader">학생</th>
          <th scope="col" role="columnheader">실습 과제</th>
          <th scope="col" role="columnheader">{statusLabel}</th>
          <th scope="col" role="columnheader">{scoreLabel}</th>
          <th scope="col" role="columnheader">이전 최고점<span className={styles.secondaryLine}>현재 제출 제외 · 공개된 결과</span></th>
          <th scope="col" role="columnheader">검토</th>
        </tr>
      </thead>
      <tbody role="rowgroup">
        {rows.map(row => {
          const title = labels.get(row.assignment_id) || assignmentTitle(row);
          const presentation = resultPresentation(row);
          // Use the displayed receipt, including when a newer result is waiting
          // to be applied. Never resolve a student's mutable "latest" receipt.
          const downloadURL = submissionDownloadURL(courseKey, row.submission_id);
          const localDetail = downloadURL && row.detail_url === `/courses/${courseKey}/instructor/submissions/${row.submission_id}`
            ? row.detail_url : null;
          const detail = localDetail ? localDetail + reviewSuffix(query, row.assignment_id) : query ? null : row.detail_url;
          const guidanceEligible = localDetail && row.assignment_ready && row.state === "published" && presentation.scored;
          const classroomURL = row.assignment_ready && row.state !== "unsubmitted"
            ? submissionClassroomURL(courseKey, row.assignment_id, row.submission_id) : null;
          return (
          <tr key={row.row_key} role="row" data-testid="result-row" data-row-key={row.row_key}>
            <th scope="row" role="rowheader" data-label="학생">
              <strong>{row.student_name || row.student_key}</strong>
              {row.student_name && <span className={styles.secondaryLine}>{row.student_key}</span>}
              {classroomURL && (
                <a className={styles.studentResultsLink} href={classroomURL} target="_blank" rel="noopener noreferrer"
                  data-testid="submission-classroom">
                  실습 교실에서 확인<span aria-hidden="true"> ↗</span>
                  <span className="sr-only"> · {row.student_key}, {title}, 새 탭에서 열기</span>
                </a>
              )}
              {studentResultsHref && row.semester_student_id !== undefined && (
                <a className={styles.studentResultsLink} href={`${studentResultsHref}&student=${row.semester_student_id}`}
                  data-testid="student-all-assignments">
                  전체 과제 보기<span className="sr-only">: {row.student_key}</span>
                </a>
              )}
            </th>
            <td role="cell" data-label="실습 과제">
              <strong className={styles.assignmentTitle}>{title}</strong>
              {!row.assignment_ready && <span className={styles.secondaryLine}>비공개 · 제출 이력만</span>}
              <details className={styles.assignmentTechnical}>
                <summary>과제 기술 정보</summary>
                <dl>
                  <dt>과제 ID</dt><dd>{row.assignment_id}</dd>
                  <dt>과제 키</dt><dd>{row.assignment_key}</dd>
                  <dt>릴리스 ID</dt><dd>{row.release_id}</dd>
                </dl>
              </details>
            </td>
            <td role="cell" data-label={statusLabel}>
              <StatusBadge tone={presentation.tone}>
                {presentation.label}
              </StatusBadge>
              {row.received_at && <time className={styles.secondaryLine} dateTime={row.received_at}>{formatTime(row.received_at)}</time>}
              <span className={styles.secondaryLine}>누적 제출 {row.submission_count.toLocaleString("ko-KR")}회</span>
            </td>
            <td role="cell" data-label={scoreLabel} data-testid="current-score" className={styles.score}>
              <Score value={presentation.scored ? row.score : null} max={presentation.scored ? row.max_score : null} />
              <span className={styles.secondaryLine}>{snapshotAt
                ? <span className={styles.snapshotNote}>조회 당시 기록</span> : presentation.note}</span>
            </td>
            <td role="cell" data-label="이전 최고점 (현재 제출 제외)" data-testid="previous-best" className={styles.previousBest}>
              {row.previous_best ? (
                <>
                  <Score value={row.previous_best.score} max={row.previous_best.max_score} />
                  <time className={styles.secondaryLine} dateTime={row.previous_best.received_at}>{formatTime(row.previous_best.received_at)}</time>
                </>
              ) : <span className={styles.muted}>공개된 이전 점수 없음</span>}
            </td>
            <td role="cell" data-label="검토">
              {detail || downloadURL ? (
                <div className={styles.reviewActions}>
                  {detail && (
                    <a className={styles.detailLink} href={caseAnchor ? detail.split("#", 1)[0] + caseAnchor : detail}>
                      {row.interrupted && localDetail && !caseAnchor ? "답안·복구 확인" : "이력·코드 확인"}
                      <span className="sr-only">: {row.student_key}, {title}</span>
                      <span aria-hidden="true"> ↗</span>
                    </a>
                  )}
                  {downloadURL && (
                    <a className={styles.detailLink} href={downloadURL} data-testid="submission-download">
                      {snapshotAt ? "조회본 ZIP 받기" : "제출 ZIP 받기"}
                      <span className="sr-only">: {row.student_key}, {title}, 현재 표시된 제출</span>
                    </a>
                  )}
                  {guidanceEligible && detail && <GuidanceLink row={row} title={title} detail={detail} />}
                </div>
              ) : <span className={styles.muted}>—</span>}
            </td>
          </tr>
          );
        })}
      </tbody>
    </table>
  );
}
