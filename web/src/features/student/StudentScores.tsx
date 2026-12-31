"use client";
import {assignmentLabel} from "../results/assignmentLabels.ts";
import {useEffect, useRef, useState, type MouseEvent, type ReactNode} from "react";
import {scoreText, studentAddress, submissionState, timeText, validScore, type Assignment, type CourseData, type Receipt} from "./model";
import {activeGradingSeconds, assignmentOpen, beforeHistoryWindow, canStartAssignment, historicalComparison, newerSubmission, previousBest, scoreChange, scoreFollowUp, scoreRows, scoreRowState, submissionChannel, type ScoreRow} from "./scoreboard";
import {PortalLink} from "../../components/PortalLocation.tsx";
import s from "./student.module.css";
import w from "./workbench.module.css";
import {useStudentListHistory} from "./useStudentListHistory";
import {StudentGradebook} from "./StudentGradebook.tsx";
import {webAttempt, type WebReceipt} from "./webSubmission.ts";
import {PendingReceipt} from "./PendingReceipt.tsx";
import {SubmissionGuidance, type GuidanceActions} from "./SubmissionGuidance.tsx";
import {StudentApiError, studentRequest} from "./client.ts";
import {criterionVerdict, feedbackPath, parseSubmissionFeedback, type SubmissionFeedback} from "./workbench.ts";

type ScoresProps = GuidanceActions & {
  data: CourseData;
  records?: ReactNode;
  sourceAction?: (receipt:Receipt) => ReactNode;
  navigationScope?: string;
  webReceipt?: WebReceipt | null;
  now?: number;
  stale?: boolean;
  onOpenAssignment?: (id: string) => void;
  onOpenRecord?: (id: string) => void;
  reportAction?: (assignment:Assignment, receipt?:Receipt) => ReactNode;
  reopenSource?: (assignment:Assignment, receipt:Receipt) => "tab" | "server" | undefined;
};

function revealHistory(event: MouseEvent<HTMLAnchorElement>) {
  if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  const entry = document.getElementById(event.currentTarget.hash.slice(1)) as HTMLDetailsElement | null;
  if (!entry) return;
  const group = entry.parentElement?.closest("details");
  if (group) group.open = true;
  entry.open = true;
  entry.querySelector("summary")?.focus({preventScroll:true});
}

type ComparisonProps = {receipt: Receipt; history: Receipt[]};

export function ScoreChange({receipt, history}: ComparisonProps) {
  const change = scoreChange(receipt, history);
  if (!change) return null;
  const amount = change.delta.toLocaleString("ko-KR", {maximumFractionDigits:20, signDisplay:"exceptZero"});
  return <small className={w.change} data-score-change={Math.sign(change.delta)}>직전 버전 {change.version} 대비 <strong>{change.delta === 0 ? "변동 없음" : amount + "점"}</strong></small>;
}

export function PreviousBest({receipt: row, history, historical}: ComparisonProps & {historical?: boolean}) {
  const receipt = historical ? historicalComparison(row, history) : row;
  if (!receipt) return <div><dt>이전 제출 중 최고점</dt><dd>—</dd>
    <small>이전 제출 기록이 일부만 표시되어 최고점을 확인할 수 없습니다.</small></div>;
  const match = previousBest(receipt, history);
  const scored = receipt.previous_best_id && validScore(receipt.previous_best_score, receipt.previous_best_max_score);
  return <div>
    <dt>이전 제출 중 최고점</dt>
    <dd>{scored ? scoreText(receipt.previous_best_score, receipt.previous_best_max_score) : "—"}</dd>
    {(!scored || receipt.previous_best_at) && <small>{scored && receipt.previous_best_at ? timeText(receipt.previous_best_at, "second") + " KST" : "공개된 이전 점수 없음"}</small>}
    {match && <a className={w.bestLink} data-previous-best href={`#history-${match.submission_id}`} onClick={revealHistory}
      aria-label={`${assignmentLabel(receipt).label} · 이전 최고점 버전 ${match.version} 보기`}>버전 {match.version} 보기</a>}
  </div>;
}

export function StudentScores({data, navigationScope, webReceipt, now, stale, onOpenAssignment, onOpenRecord, onDenied, reportAction, reopenSource, records, sourceAction, ...guidance}: ScoresProps) {
  const params = typeof window !== "undefined" ? new URLSearchParams(window.location.search) : undefined;
  const initialOption = params?.has("assignment") ? "practice" : params?.get("tab") === "gradebook" ? "gradebook" : undefined;
  const {option: view, choose} = useStudentListHistory(navigationScope, "scores/" + data.course.course_key, ["practice", "gradebook"], {initialOption});
  function setView(next: "practice" | "gradebook") {
    const url = new URL(window.location.href);
    const previousTarget = next === "gradebook" ? "assignment" : "tab";
    if (url.searchParams.has(previousTarget)) {
      url.searchParams.delete(previousTarget);
      window.history.replaceState(window.history.state, "", url);
    }
    choose(next);
  }
  const rows = scoreRows(data.overview);
  const serverNow = Math.max(now ?? 0, Date.parse(data.server_time));
  const attempt = webReceipt && webAttempt(data, webReceipt);
  const newer = newerSubmission(data, attempt);
  const historical = !!attempt && !data.overview.latest.includes(attempt);
  if (webReceipt && !attempt && !stale && beforeHistoryWindow(data.overview, webReceipt)) return <section role="status">
    <h2>최근 제출 기록보다 오래된 답안입니다</h2>
    <p>이 과제의 최근 {data.overview.history.length}건보다 앞선 답안입니다. 전체 제출 이력에서 접수번호를 확인하세요. 다시 제출할 필요는 없습니다.</p>
    {records}
  </section>;
  if (webReceipt && !attempt) return <section role="status">
    <h2>접수한 답안의 상태를 확인하고 있습니다</h2>
    <p>{stale ? "서버 응답이 지연되고 있습니다. 상태를 새로고침해 주세요." :
      Date.parse(data.server_time) - Date.parse(webReceipt.received_at) >= activeGradingSeconds * 1000
      ? "접수번호는 발급됐지만 같은 번호의 기록이 아직 보이지 않습니다. ‘공식 제출 이력’에도 없다면 교수자에게 접수번호를 알려 주세요."
      : "접수번호가 일치하는 채점 기록을 기다리고 있습니다. 이 화면에서 자동으로 갱신됩니다."} 같은 답안을 다시 보낼 필요는 없습니다.</p>
    {records}
  </section>;
  if (attempt) rows[0] = {...rows[0], receipt:attempt, missingIsUnknown:false};
  const published = rows.filter(row => scoreRowState(row, serverNow).scored).length;
  const targeted = data.assignment_scope != null;
  return <>{!targeted && <div className={w.resultSwitch} aria-label="성적 종류"><button aria-pressed={view === "practice"} onClick={()=>setView("practice")}>실습 제출 결과</button><button aria-pressed={view === "gradebook"} onClick={()=>setView("gradebook")}>시험·출석 성적</button></div>}
    {!targeted && view === "gradebook" ? <StudentGradebook publication={data.gradebook} /> : <section aria-labelledby="student-score-heading">
    <div className={s.sectionHeading}><div><h2 id="student-score-heading">{targeted ? "선택한 과제 결과" : "실습 과제별 점수"}</h2>{!targeted && <p data-recent-records className={s.muted}>이번 제출 점수 공개 {published}개 · 조회 중인 과제 {rows.length}개</p>}</div></div>
    {records}
    {!rows.length && <p className={s.empty}>점수를 확인할 공개 과제가 없습니다.</p>}
    <div className={w.results} data-recent-records>{rows.map((row,index) => {
      const state = scoreRowState(row, serverNow, stale), receipt = row.receipt;
      const next = receipt && scoreFollowUp(row.assignment, receipt, serverNow);
      const waiting = receipt && state.stage >= 0 && state.stage < 4;
      const report = row.assignment?.report_enabled ? reportAction?.(row.assignment,receipt) : null;
      const canStart = canStartAssignment(row,serverNow,stale);
      const showRecord = !targeted && !stale && row.missingIsUnknown && row.assignment;
      const {heading, detail, label:name} = assignmentLabel(row);
      const newest = !stale && !historical && index === 0 && !!receipt;
      const context = [stale ? "마지막 확인 기록" : attempt && newer ? `웹에서 제출한 버전 ${attempt.version} · 이후 제출이 있습니다` : attempt ? "웹에서 제출한 버전" : newest ? "가장 최근 제출" : "", detail].filter(Boolean).join(" · ");
      return <article className={w.result} key={row.assignment_id} data-score-assignment={row.assignment_id} data-newest={newest} aria-labelledby={`score-title-${row.assignment_id}`}>
        <div className={w.resultHeading}><div>{context && <p className={s.eyebrow}>{context}</p>}<h3 id={`score-title-${row.assignment_id}`} aria-label={name} tabIndex={-1}>{heading}</h3>{receipt && !waiting && <p className={w.caption}>{timeText(receipt.received_at, "second")} KST 제출 · 버전 {receipt.version}</p>}</div><span className={s.badge} role={attempt ? undefined : "status"} aria-label={name} data-tone={state.tone}>{state.label}</span></div>
        {waiting && !attempt && <PendingReceipt receipt={receipt} state={state} dueAt={row.due_at} checkedAt={data.server_time} stale={stale} />}
        {newer && !stale && onOpenRecord && <div className={w.resultActions}>
          <button type="button" className={s.secondary} onClick={() => onOpenRecord(row.assignment_id)}>
            최신 제출 보기 · 버전 {newer.version}
          </button>
        </div>}
        <dl className={w.scorePair}>
          <div><dt>{receipt && (stale || historical) ? `버전 ${receipt.version} 점수` : "이번 제출 점수"}</dt><dd>{state.scored && receipt ? scoreText(receipt.score, receipt.max_score) : receipt ? "점수 미확정" : "—"}</dd>
            {receipt && <ScoreChange receipt={receipt} history={data.overview.history} />}</div>
          {receipt && <PreviousBest receipt={receipt} history={data.overview.history} historical={historical} />}
        </dl>
        {state.tone === "error" && receipt && !attempt && <p>접수번호 <code className={s.mono}>{receipt.submission_id}</code></p>}
        {!state.scored && !waiting && !(attempt?.grading_interrupted && !stale) && <p>{state.hint}</p>}
        {(canStart || showRecord || report) && <div className={w.resultActions}>
          {canStart && <PortalLink data-testid="score-open-assignment" className={s.secondary}
            href={studentAddress("course", data.course.course_key, row.assignment_id)}
            aria-label={name + " · 과제 열기"}
            onFollow={onOpenAssignment && (() => onOpenAssignment(row.assignment_id))}>과제 열기</PortalLink>}
          {showRecord && <PortalLink className={s.secondary}
            href={studentAddress("scores", data.course.course_key, row.assignment_id)}
            aria-label={name + " · 이 과제 제출 기록 확인"}
            onFollow={onOpenRecord && (() => onOpenRecord(row.assignment_id))}>이 과제 제출 기록 확인</PortalLink>}
          {report}
        </div>}
        {targeted && receipt && !stale && sourceAction?.(receipt)}
        {receipt && <SubmissionGuidance data={data} receipt={receipt} stale={stale} onDenied={onDenied} {...guidance} />}
        {receipt && <ReceiptFeedback data={data} receipt={receipt} canRevise={next === "retry"} stale={stale} onDenied={onDenied}
          offerHint={Boolean(attempt && receipt.submission_id === attempt.submission_id && !historical && !webReceipt?.replayed)} />}
        {next && !historical && <ScoreFollowUp row={row} next={next} courseKey={data.course.course_key} now={serverNow}
          source={row.assignment && receipt ? reopenSource?.(row.assignment, receipt) : undefined}
          stale={stale} onOpenAssignment={onOpenAssignment} />}
        {receipt && <p className={w.caption}>이전 최고점은 버전 {receipt.version}보다 앞선 공개 점수 중 가장 높은 점수입니다.{data.overview.history.some(item => item.assignment_id === receipt.assignment_id && item.submission_id === receipt.submission_id && item.version === receipt.version) && <> <a href={`#history-${receipt.submission_id}`} onClick={revealHistory}>이 제출의 코드 버전·접수 이력</a></>}</p>}
      </article>;
    })}</div>
  </section>}</>;
}

function ScoreFollowUp({row, next, courseKey, now, stale, onOpenAssignment, source}: Pick<ScoresProps, "stale" | "onOpenAssignment"> & {
  now: number;
  row: ScoreRow; next: NonNullable<ReturnType<typeof scoreFollowUp>>; courseKey: string; source?: "tab" | "server";
}) {
  if (stale) return <p className={w.feedbackFooter}>상태를 새로고침해 이번 점수와 제출 기한을 확인하세요.</p>;
  if (next === "complete") {
    const review = row.assignment?.assignment_id === row.receipt?.assignment_id && row.assignment &&
      assignmentOpen(row.assignment, now) && submissionChannel(row.assignment) === "browser";
    return <div className={w.feedbackFooter}>
      <p>자동채점 만점입니다. 과제에 별도 요구사항이 있는지 확인하세요.</p>
      {review && <PortalLink className={s.secondary} href={studentAddress("course", courseKey, row.assignment_id)}
        aria-label={assignmentLabel(row).label + " · 복습하러 가기"}
        onFollow={onOpenAssignment && (() => onOpenAssignment(row.assignment_id))}>복습하러 가기</PortalLink>}
    </div>;
  }
  if (next === "closed") return <p className={w.feedbackFooter}>제출이 마감되었습니다. 공개된 결과로 복습하고, 추가 제출이 필요하면 교수자에게 문의하세요.</p>;
  if (next === "unavailable") return <p className={w.feedbackFooter}>현재 과제의 제출 가능 여부를 확인할 수 없습니다. 수업의 실습 과제 목록에서 일정을 확인하세요.</p>;
  const channel = submissionChannel(row.assignment);
  return <div className={w.feedbackFooter}>
    <p>{row.due_at ? `${timeText(row.due_at)} KST 마감 · ` : ""}{channel === "browser"
      ? source === "tab" ? `과제로 돌아가 ‘제출한 파일로 수정 · 버전 ${row.receipt?.version}’을 선택하세요. 이 탭에서 선택한 파일로 이어서 실습합니다.`
        : source === "server" ? `과제로 돌아가 ‘서버 제출본으로 이어서 실습 · 버전 ${row.receipt?.version}’을 선택하세요. 수정 후 다시 제출해야 점수가 바뀝니다.`
        : "과제로 돌아가 브라우저에서 코드를 수정하세요. 저장한 파일로 이어가려면 ‘웹에서 다시 제출’에서 .py 파일을 선택하세요."
      : channel === "file" ? "코드를 수정해 저장한 뒤 과제로 돌아가 웹 또는 IDE에서 제출하세요."
      : channel === "zip" ? "연습 ZIP에서 수정한 main.py를 과제 폴더에 옮기고 IDE에서 공식 제출하세요."
      : "IDE에서 코드를 수정하고 저장한 뒤 공식 제출하세요."}</p>
    <PortalLink className={s.secondary} href={studentAddress("course", courseKey, row.assignment_id)}
      aria-label={assignmentLabel(row).label + " · 과제로 돌아가기"}
      onFollow={onOpenAssignment && (() => onOpenAssignment(row.assignment_id))}>과제로 돌아가기</PortalLink>
  </div>;
}

type FeedbackProps = Pick<ScoresProps, "data" | "stale" | "onDenied"> & {
  receipt: Receipt; canRevise?: boolean; history?: boolean; offerHint?: boolean; records?: boolean;
};

export function ReceiptFeedback(props: FeedbackProps) {
  const {data, receipt, history, stale} = props;
  if (!submissionState(receipt).scored) return null;
  if (receipt.feedback_policy === "score_only") return <p className={w.resultNotice}><strong>총점만 공개</strong> · 이 제출의 평가 항목과 수정 힌트는 공개되지 않습니다.</p>;
  if (stale) return <p className={w.resultNotice}>수업 정보를 새로고침하면 공개된 평가 항목을 확인할 수 있습니다.</p>;
  if (history && !receipt.feedback_policy) return <p className={w.resultNotice}>이 버전의 평가 항목 공개 여부를 확인할 수 없습니다. 수업 정보를 새로고침하세요.</p>;
  // Only the just-submitted, explicitly released attempt may request a hint automatically.
  // Lists, history and earlier attempts retain their on-demand disclosure.
  const offerHint = Boolean(props.offerHint && props.canRevise && !history && receipt.feedback_policy === "details_allowed");
  // Remount before rendering, so a session change cannot expose a previous response even for one frame.
  const key = JSON.stringify([data.student_key, data.csrf, data.course.course_key, receipt.assignment_id, receipt.submission_id,
    receipt.version, receipt.code_version, receipt.published_at, receipt.score, receipt.max_score, receipt.feedback_policy, offerHint]);
  return <FeedbackDetails key={key} {...props} offerHint={offerHint} />;
}

function FeedbackDetails({data, receipt, canRevise, history, onDenied, offerHint, records}: FeedbackProps) {
  const [expanded, setExpanded] = useState(false), [loading, setLoading] = useState(false), [error, setError] = useState("");
  const [feedback, setFeedback] = useState<SubmissionFeedback | null>(null), controller = useRef<AbortController | null>(null);
  useEffect(() => {
    if (offerHint) void read(false);
    return () => controller.current?.abort();
  }, [offerHint]);
  async function read(showAll = true) {
    if (loading) return;
    if (showAll) setExpanded(true);
    if (feedback) return;
    const request = new AbortController(); controller.current?.abort(); controller.current = request; setLoading(true); setError("");
    try {
      const raw = await studentRequest(feedbackPath(data.course.course_key,receipt.submission_id),undefined,request.signal);
      const parsed = parseSubmissionFeedback(raw,data.course.course_key,data.student_key,receipt.submission_id,receipt.assignment_id);
      if (parsed.score !== receipt.score || parsed.max_score !== receipt.max_score || Date.parse(parsed.published_at) !== Date.parse(receipt.published_at!) ||
          (parsed.source_sha256 != null && parsed.source_sha256 !== receipt.code_version)) throw new Error("채점 결과가 갱신되었습니다. 수업 정보를 새로고침한 뒤 상세 결과를 다시 확인하세요.");
      if (!request.signal.aborted) setFeedback(parsed);
    } catch (failure) {
      if (request.signal.aborted) return;
      if (failure instanceof StudentApiError && [401,403].includes(failure.status)) {
        setError("로그인 또는 수강 권한 확인이 필요합니다. 다시 로그인하세요.");
        onDenied?.();
      } else if (!showAll) {
        // Leave the score and explicit details button usable after a failed background request.
        setError("수정 힌트를 불러오지 못했습니다. 평가 항목을 눌러 다시 확인하세요.");
      } else if (failure instanceof StudentApiError) {
        setError(failure.status === 404 ? "현재 이 버전의 결과를 볼 수 없습니다. 수업 정보를 새로고침하고 공개 상태를 확인하세요." : "상세 결과를 불러오지 못했습니다. 잠시 후 다시 시도하세요.");
      } else setError(failure instanceof Error ? failure.message : "상세 결과를 확인하지 못했습니다. 다시 시도하세요.");
    }
    finally {if (!request.signal.aborted) setLoading(false);}
  }
  const fullScore = validScore(receipt.score,receipt.max_score) && receipt.score === receipt.max_score;
  const items = feedback?.criteria.map(item=>({...item,verdict:criterionVerdict(item)})).sort((a,b)=>a.verdict.rank-b.verdict.rank) || [];
  const needsWork = items.filter(item=>item.verdict.needsWork).length, passed = items.filter(item=>item.verdict.status === "passed").length, blocked = items.filter(item=>item.verdict.status === "blocked").length;
  const inconsistent = items.some(item=>item.verdict.mismatch) || fullScore && (needsWork > 0 || blocked > 0);
  const first = offerHint && !expanded && !inconsistent && feedback?.feedback_available
    ? items.find(item => item.verdict.needsWork && item.hint.trim()) : undefined;
  const hint = first && Array.from(first.hint.trim());
  const id = `${records ? "records-" : history ? "history-" : ""}feedback-${receipt.submission_id}`;
  return <div>
    {first && hint && <div className={w.firstHint} data-testid="first-correction" aria-label="첫 수정 힌트" role="status">
      <strong>먼저 확인할 부분 · {first.title}</strong>
      <p>{hint.slice(0,240).join("")}{hint.length > 240 && "…"}</p>
      <small>버전 {receipt.version} · 수정할 항목 {needsWork}개</small>
    </div>}
    {!expanded && error && <p className={w.resultNotice} role="status">{error}</p>}
    <div className={w.resultActions}><button className={history ? s.secondary : s.primary} aria-expanded={expanded} aria-controls={id} disabled={loading}
      onClick={()=>expanded ? setExpanded(false) : void read()}>
      {loading ? "평가 항목 확인 중…" : expanded ? "평가 항목 접기" : canRevise ? "평가 항목·수정 힌트 보기" : "평가 항목 보기"}
    </button></div>
    <div id={id} hidden={!expanded} className={w.feedback}>
      {loading && <p role="status">버전 {receipt.version}의 공개 결과를 확인하고 있습니다.</p>}
      {error && <div className={s.error} role="alert"><p>{error}</p><button className={s.secondary} onClick={()=>void read()}>상세 결과 다시 확인</button></div>}
      {feedback && <>
        {inconsistent && <p className={s.warning}>점수와 항목 판정이 서로 맞지 않습니다. 아래 피드백을 확인하고 교수자에게 문의하세요.</p>}
        {!feedback.feedback_available || !items.length && !feedback.diagnostics.length ? <div className={w.resultNotice}><strong>항목별 피드백이 공개되지 않았습니다</strong><p>공개된 총점만 표시합니다. 어떤 부분을 수정해야 하는지 담당 교수자에게 문의하세요.</p></div> : <>
          <div className={w.feedbackStatus} aria-label="평가 항목 요약"><span>충족 {passed}</span><span>수정 필요 {needsWork}</span>{blocked > 0 && <span>재검사 필요 {blocked}</span>}</div>
          <h4>버전 {receipt.version} · 평가 항목과 수정 안내</h4>
          {items.map(item=>{
            const observation = <><h5>확인된 현상</h5><p className={w.feedbackText}>{item.feedback || "공개된 상세 설명이 없습니다."}</p></>;
            const hint = <><h5>수정 힌트</h5><p className={w.feedbackText}>{item.hint || (item.verdict.status === "passed" ? "이 항목은 충족했습니다. 다른 요구사항을 확인하세요." : "별도 힌트가 없습니다. 과제 설명과 이 항목의 피드백을 함께 확인하세요.")}</p></>;
            const hintFirst = item.verdict.needsWork && item.hint.trim().length > 0;
            return <details className={w.criterion} key={item.key} data-status={item.verdict.status} open={item.verdict.needsWork || item.verdict.status === "blocked"}>
              <summary><span>{item.title}<small>{item.verdict.label}</small></span>{validScore(item.score,item.max_score) && <span>{scoreText(item.score,item.max_score)}</span>}</summary>
              <div className={w.criterionBody}>
                {item.location && <p className={s.muted}>확인할 코드 <code>{item.location}</code></p>}
                {hintFirst ? hint : observation}
                {hintFirst ? observation : hint}
              </div>
            </details>;
          })}
          {feedback.diagnostics.length > 0 && <details><summary>추가 피드백 {feedback.diagnostics.length}개</summary>{feedback.diagnostics.map((item,index)=><div className={w.diagnostic} key={index}>{item.location && <code>{item.location}</code>}<p className={w.feedbackText}>{item.message}</p></div>)}</details>}
        </>}
      </>}
    </div>
  </div>;
}
