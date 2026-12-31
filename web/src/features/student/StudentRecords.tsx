"use client";

import {assignmentLabel} from "../results/assignmentLabels.ts";
import {useId, useLayoutEffect, useRef, useState, type ReactNode} from "react";
import {PortalLink} from "../../components/PortalLocation.tsx";
import {StudentApiError, studentRequest} from "./client.ts";
import {parseRecordPage, recordPageSize, recordsPath, scoreText, studentAddress, StudentContractError,
  submissionState, timeText, type CourseData, type RecordPage, type RecordQuery, type Receipt} from "./model.ts";
import {assignmentOpen} from "./scoreboard.ts";
import {ReceiptFeedback} from "./StudentScores.tsx";
import {SubmissionGuidance, type GuidanceActions} from "./SubmissionGuidance.tsx";
import s from "./student.module.css";
import r from "./records.module.css";

type Props = GuidanceActions & {data:CourseData; now:number; onOpen:(id:string)=>void; background?:boolean;
  sourceAction?:(receipt:Receipt)=>ReactNode};
type Failure = {message:string; retry?:RecordQuery};

function first(kind:RecordQuery["kind"], assignment?:string): RecordQuery {
  return {kind, assignment, page:1};
}
function move(page:RecordPage, change:number): RecordQuery {
  return {kind:page.kind, assignment:page.assignment, version:page.version, page:page.page + change};
}

export function StudentRecords(props:Props) {
  const {data} = props;
  const {assignments_truncated,latest_truncated,history_truncated} = data.overview;
  if (!assignments_truncated && !latest_truncated && !history_truncated) return null;
  // A different seat, section or assignment must never render the old page even for one frame.
  return <RecordBrowser {...props}
    key={JSON.stringify([data.student_key,data.csrf,data.course.course_key,data.assignment_scope])} />;
}

function RecordBrowser({data,now,onOpen,background,sourceAction,...guidance}:Props) {
  const course = data.course.course_key, target = data.assignment_scope || undefined;
  const [query, setQuery] = useState<RecordQuery|null>(null);
  const [parent,setParent] = useState<RecordQuery|null>(null);
  const [page,setPage] = useState<RecordPage|null>(null);
  const [failure,setFailure] = useState<Failure|null>(null);
  const pending = useRef<AbortController|null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const snapshot = useRef(data);
  const moveFocus = useRef(false);
  const id = useId();
  useLayoutEffect(() => () => pending.current?.abort(), []);
  // Revalidate before paint, including when the same student refreshes the course.
  useLayoutEffect(() => {
    if (snapshot.current === data) return;
    // A routine poll must not take focus or collapse feedback a student is reading.
    const silent = background && page && JSON.stringify(snapshot.current.overview) === JSON.stringify(data.overview);
    snapshot.current = data;
    // A slow history read should survive faster checks of the same receipt.
    // Changed overviews and intentional page changes must still supersede it.
    if (!query || (silent && pending.current) || (background && !page)) return;
    // Page one is a fresh snapshot on each poll. Older attempts may change
    // outside the overview window. Never mix later pages across versions.
    const next = background && page?.page === 1 ? first(page.kind,page.assignment) : page ? move(page,0) : query;
    void open(next, parent, silent ? "silent" : background ? "refresh" : undefined);
  });
  useLayoutEffect(() => {
    if (moveFocus.current && (page || failure)) heading.current?.focus();
  }, [page,failure]);

  function close() {
    pending.current?.abort();
    setQuery(null); setPage(null); setFailure(null); setParent(null);
    trigger.current?.focus();
  }
  async function open(next:RecordQuery, back:RecordQuery|null = null, update?: "silent" | "refresh") {
    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    moveFocus.current = !update || (update === "refresh" && !!document.getElementById(id)?.contains(document.activeElement));
    if (update !== "silent") {
      setQuery(next); setPage(null); setFailure(null); setParent(back);
    }
    try {
      const raw = await studentRequest(recordsPath(course,next), undefined, controller.signal);
      if (controller.signal.aborted) return;
      setPage(parseRecordPage(raw,data,next));
    } catch (error) {
      if (controller.signal.aborted) return;
      setPage(null);
      if (error instanceof StudentContractError || error instanceof StudentApiError && [401,403].includes(error.status)) {
        setFailure({message:"로그인과 수강 상태를 다시 확인하세요."});
        guidance.onDenied?.();
      } else if (error instanceof StudentApiError && error.status===409) {
        setFailure({message:"조회하는 동안 기록이 바뀌었습니다. 첫 페이지에서 새 기록을 확인하세요.",
          retry:first(next.kind,next.assignment)});
      } else if (error instanceof StudentApiError && error.status===404) {
        setFailure({message:"현재 이 수업이나 과제의 기록을 확인할 수 없습니다."});
      } else {
        setFailure({message:"기록을 가져오지 못했습니다. 잠시 후 다시 시도하세요.",retry:next});
      }
    } finally {
      if (pending.current === controller) pending.current = null;
    }
  }

  const tasks = first("assignments"), attempts = first("history",target);
  const startWithTasks = !target && (data.overview.assignments_truncated || data.overview.latest_truncated);
  const initial = startWithTasks ? tasks : attempts;
  const pages = page ? Math.ceil(page.total / recordPageSize) : 0;
  const assignmentList = query?.kind==="assignments";
  const title = assignmentList ? "전체 과제와 점수" : query?.assignment ? "이 과제 제출 이력" : "전체 제출 이력";
  const contents = page && new Map(page.latest.map(item => [item.assignment_id,item]));
  const instant = page ? Math.max(now,Date.parse(page.server_time)) : now;

  return <div className={r.records}>
    <div className={r.toolbar}>
      <span>{query ? "목록을 닫으면 최근 기록으로 돌아갑니다." : startWithTasks ? "마감된 과제와 이전 점수까지 확인할 수 있습니다." : "최근 기록보다 앞선 버전도 확인할 수 있습니다."}</span>
      <button type="button" className={s.secondary} ref={trigger} aria-expanded={!!query} aria-controls={id}
        data-testid="student-records-toggle" onClick={() => query ? close() : void open(initial)}>
        {query ? "목록 닫기" : startWithTasks ? "전체 과제 보기" : "전체 제출 이력 보기"}
      </button>
    </div>
    <section id={id} data-testid="student-records" data-records-open={!!query} hidden={!query} aria-labelledby={id+"-title"}>
      {query && <>
        <div className={r.toolbar}>
          <h3 ref={heading} id={id+"-title"} tabIndex={-1}>{title}
            {page && <small>총 {page.total}건{pages>1 && ` · ${page.page} / ${pages}페이지`}</small>}
          </h3>
          {parent ? <button className={s.secondary} onClick={()=>void open(parent.page === 1 ? tasks : parent)}>과제 목록으로 돌아가기</button>
            : !target && <button className={s.secondary} onClick={()=>void open(assignmentList ? attempts : tasks)}>
              {assignmentList ? "전체 제출 이력 보기" : "전체 과제 보기"}</button>}
        </div>
        {failure && <div className={r.toolbar}><p role="alert">{failure.message}</p>
          {failure.retry && <button className={s.primary} onClick={()=>void open(failure.retry!,parent)}>
            {failure.retry.version===query.version ? "다시 시도" : "첫 페이지 다시 보기"}</button>}</div>}
        {!page && !failure && <p role="status">기록을 불러오고 있습니다.</p>}
        {page && <>
          <div className={r.toolbar}>
            <p className={s.muted}>한국 시간 {timeText(page.server_time,"second")} 조회 · {assignmentList ? "진행 중인 과제부터 표시합니다." : "최근 제출부터 표시합니다."}</p>
            {pages>1 && <form className={r.jump} aria-label="페이지 바로 이동" onSubmit={event => {
              event.preventDefault();
              const input = event.currentTarget.elements.namedItem("page") as HTMLInputElement;
              const next = input.valueAsNumber;
              if (Number.isSafeInteger(next) && next>=1 && next<=pages && next!==page.page)
                void open(move(page,next-page.page),parent);
            }}>
              <input name="page" data-testid="records-page" type="number" min={1} max={pages} required
                inputMode="numeric" defaultValue={page.page} aria-label="이동할 페이지" />
              <span>/ {pages}페이지</span><button type="submit" className={s.secondary}>이동</button>
            </form>}
          </div>
          {!page.total && <p className={s.empty} role="status">표시할 기록이 없습니다.</p>}
          {page.assignments.map(task=>{
            const row = contents?.get(task.assignment_id);
            const status = submissionState(row), available = assignmentOpen(task,instant);
            const {detail, label:name} = assignmentLabel(task);
            return <article key={task.assignment_id} className={r.row} data-testid="record-row">
              <div><strong>{name}</strong><small>{available ? "진행 중" : "마감"}{!detail && task.due_at && " · "+timeText(task.due_at)}</small>
                {row && <small>버전 {row.version} · {timeText(row.received_at,"second")} 제출</small>}</div>
              <dl><div><dt>최신 제출</dt><dd>{status.scored && row ? scoreText(row.score,row.max_score) : status.label}</dd></div>
                <div><dt>이전 최고점</dt><dd>{row?.previous_best_id ? scoreText(row.previous_best_score,row.previous_best_max_score) : "—"}</dd></div>
              </dl>
              <div className={r.actions}>
                {row && <button className={s.secondary} data-testid="record-attempts" aria-label={name+" 제출 이력"}
                  onClick={()=>void open(first("history",task.assignment_id),move(page,0))}>제출 이력</button>}
                {available && <PortalLink className={s.secondary} href={studentAddress("course",course,task.assignment_id)}
                  aria-label={name+" 과제 열기"} onFollow={()=>onOpen(task.assignment_id)}>과제 열기</PortalLink>}
              </div>
            </article>;
          })}
          {page.history.map(row=>{
            const status = submissionState(row);
            return <article key={row.submission_id} className={r.attempt} data-testid="record-row">
              <div className={r.toolbar}>
                <div><strong>{assignmentLabel(row).label}</strong>
                  <small>버전 {row.version} · {timeText(row.received_at,"second")} 제출</small></div>
                <strong>{status.scored ? scoreText(row.score,row.max_score) : status.label}</strong>
              </div>
              {row.grading_interrupted && <p className={s.warning}>접수번호 <code>{row.submission_id}</code> · {status.hint}</p>}
              <details><summary>{row.grading_interrupted ? "코드 버전" : "접수번호와 코드 버전"}</summary>
                {!row.grading_interrupted && <p>접수번호 <code>{row.submission_id}</code></p>}
                <p>SHA-256 <code>{row.code_version}</code></p>
              </details>
              {sourceAction?.(row)}
              <SubmissionGuidance data={data} receipt={row} history {...guidance} />
              <ReceiptFeedback data={data} receipt={row} history records onDenied={guidance.onDenied} />
            </article>;
          })}
          {pages>1 && <nav aria-label="학기 기록 페이지" className={r.pager}>
            <button className={s.secondary} disabled={page.page===1} data-testid="records-previous"
              onClick={()=>void open(move(page,-1),parent)}>이전 페이지</button>
            <span>{page.page} / {pages}</span>
            <button className={s.secondary} disabled={page.page===pages} data-testid="records-next"
              onClick={()=>void open(move(page,1),parent)}>다음 페이지</button>
          </nav>}
        </>}
      </>}
    </section>
  </div>;
}
