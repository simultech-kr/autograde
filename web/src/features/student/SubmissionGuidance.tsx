"use client";

import {assignmentLabel} from "../results/assignmentLabels.ts";
import {useId, useLayoutEffect, useRef, useState} from "react";
import {StudentApiError, studentRequest} from "./client.ts";
import {submissionState, timeText, type CourseData, type Receipt} from "./model.ts";
import {feedbackPath, parseGuidance, type Guidance, type GuidanceTarget} from "./workbench.ts";
import s from "./student.module.css";
import w from "./workbench.module.css";

export type GuidanceActions = {
  onDenied?: () => void;
  onGuidanceChange?: (notice:string) => void;
  onMutationStart?: () => boolean;
  onMutationEnd?: () => void;
};

type GuidanceProps = GuidanceActions & {data:CourseData; receipt:Receipt; history?:boolean; practice?:boolean; stale?:boolean};

export function SubmissionGuidance({data, receipt, stale, history, practice, ...actions}: GuidanceProps) {
  if (stale || receipt.feedback_policy === "score_only") return null;
  const {assignment_id:assignment, instructor_guidance:summary} = receipt;
  const course = data.course.course_key, student = data.student_key;
  // Only the latest row from the current course snapshot belongs in the editor.
  // Earlier comments are available independently in the score history.
  if (practice && (history || data.overview.latest.find(row => row.assignment_id === assignment) !== receipt)) return null;
  const previous = history || practice ? undefined : receipt.previous_guidance_pending;
  const prior = previous && data.overview.history.find(r => r.submission_id === previous.submission_id);
  const showCurrent = summary && receipt.feedback_policy === "details_allowed" && submissionState(receipt).scored;
  const showPrior = previous && (!prior || (prior.assignment_id === assignment && prior.version < receipt.version &&
    prior.feedback_policy === "details_allowed" && submissionState(prior).scored));
  const scope = JSON.stringify([course,student,data.csrf,assignment,receipt.submission_id,receipt.version,
    receipt.received_at,receipt.code_version,receipt.score,receipt.max_score,receipt.published_at]);
  const name = assignmentLabel(receipt).label;
  return <>
    {showCurrent && <GuidancePanel key={scope} {...actions} name={name} csrf={data.csrf}
      target={{course, student, assignment, submission:receipt.submission_id, revision:summary.revision, receipt}}
      location={practice ? "practice" : history ? "history" : "current"} />}
    {showPrior && <GuidancePanel key={scope + previous.submission_id} {...actions} name={name} csrf={data.csrf}
      target={{course, student, assignment, submission:previous.submission_id, revision:previous.revision,
        receipt:prior, earlierThan:receipt.version}}
      location="previous" count={previous.count} />}
  </>;
}

type PanelProps = GuidanceActions & {
  name:string; csrf:string; target:GuidanceTarget; location:"current" | "previous" | "history" | "practice"; count?:number;
};

function GuidancePanel({name,csrf,target,location,count,onDenied,onGuidanceChange,onMutationStart,onMutationEnd}:PanelProps) {
  const [expanded,setExpanded] = useState(false);
  const [loaded,setLoaded] = useState<Guidance | null>(null);
  const [busy,setBusy] = useState<"read" | "ack" | null>(null);
  const [error,setError] = useState(""), [notice,setNotice] = useState("");
  const controller = useRef<AbortController | null>(null), id = useId();
  useLayoutEffect(() => () => controller.current?.abort(), []);
  // A course poll may arrive between reading a comment and acknowledging it.
  // Never render text from an older revision, even on the transition frame.
  const note = loaded && loaded.revision >= target.revision ? loaded : null;
  const summary = target.receipt?.instructor_guidance;
  const confirmed = note?.acknowledged_at || (summary?.revision === (note?.revision ?? target.revision) && summary.acknowledged_at);
  const path = feedbackPath(target.course,target.submission);
  const previous = location === "previous";
  const version = note?.version ?? target.receipt?.version;
  const label = expanded ? "피드백 접기" : previous ? "이전 피드백 보기" : "교수자 피드백 보기";

  async function request(ack?: Guidance) {
    if (controller.current || (ack && (confirmed || ack !== note))) return;
    if (ack && onMutationStart && !onMutationStart()) {
      setError("진행 중인 작업이 끝나면 다시 시도하세요.");
      return;
    }
    const op = new AbortController();
    controller.current = op;
    setBusy(ack ? "ack" : "read"); setExpanded(true); setError(""); setNotice("");
    let conflict = false;
    try {
      if (ack) {
        try {
          const response = await studentRequest(path + "/guidance/acknowledge",{csrf,revision:String(ack.revision)},op.signal);
          if (op.signal.aborted) return;
          const next = parseGuidance(response,target,ack);
          setLoaded(next);
          onGuidanceChange?.(`버전 ${ack.version} 피드백 확인을 교수자에게 알렸습니다.`);
          return;
        } catch (failure) {
          if (op.signal.aborted) return;
          if (!(failure instanceof StudentApiError && failure.status === 409)) throw failure;
          conflict = true;
          setBusy("read");
        }
      }
      setLoaded(null);
      const result = await studentRequest(path,undefined,op.signal);
      if (op.signal.aborted) return;
      const next = parseGuidance(result,target);
      if (!next) {
        const message = "교수자가 피드백을 철회했거나 공개 범위가 바뀌었습니다.";
        setNotice(message); onGuidanceChange?.(message);
        return;
      }
      if (conflict || next.revision > target.revision) setNotice("교수자가 내용을 수정했습니다. 새 내용을 읽고 확인해 주세요.");
      setLoaded(next);
    } catch (failure) {
      if (op.signal.aborted) return;
      setLoaded(null);
      if (failure instanceof StudentApiError && [401,403].includes(failure.status)) {
        setError("로그인과 수강 권한을 다시 확인해 주세요."); onDenied?.();
      } else if (failure instanceof StudentApiError && failure.status === 404) {
        const message = "이 제출의 피드백을 더 이상 볼 수 없습니다.";
        setNotice(message); onGuidanceChange?.(message);
      } else {
        setError(ack && !conflict ? "확인 여부를 알 수 없습니다. 피드백을 다시 조회해 확인 상태를 확인하세요."
          : "피드백을 불러오지 못했습니다. 잠시 후 다시 시도하세요.");
      }
    } finally {
      controller.current = null;
      if (!op.signal.aborted) setBusy(null);
      if (ack) onMutationEnd?.();
    }
  }

  return <section data-guidance={location} className={w.guidance} aria-label={name + " · " + (previous ? "이전 제출 " : "") + "교수자 피드백"}>
    <div className={w.guidanceHead}>
      <strong>{location === "practice" && <>최신 공식 제출 버전 {version} · </>}
        {previous ? `이전 제출의 미확인 피드백 ${count}건` : confirmed ? "확인한 교수자 피드백" : "새 교수자 피드백"}</strong>
      <button type="button" className={s.secondary} aria-controls={id} aria-expanded={expanded} data-guidance-open
        aria-label={[name,version && `버전 ${version}`,label].filter(Boolean).join(" · ")}
        disabled={!!busy} onClick={()=>{
          if (!expanded) void request();
          else {setExpanded(false);setLoaded(null);setNotice("");setError("");}
        }}>{label}</button>
    </div>
    <div hidden={!expanded} id={id}>
      {busy === "read" && <p role="status">교수자 피드백을 확인하고 있습니다…</p>}
      {notice && <p role="status">{notice}</p>}
      {error && <p role="alert">{error}</p>}
      {loaded && !note && <p role="status">교수자가 피드백을 수정했습니다. 새 내용을 확인하세요.</p>}
      {!busy && !note && (error || loaded) && <button type="button" className={s.secondary} onClick={()=>void request()}>피드백 다시 조회</button>}
      {note && <>
        <p className={w.caption}>버전 {note.version} · {timeText(note.received_at,"second")} KST 제출{previous && " · 이전 답안"}<br />
          교수자 작성 {timeText(note.updated_at,"second")} KST</p>
        <p className={w.guidanceMessage} data-guidance-message>{note.message}</p>
        {confirmed ? <p role="status">교수자에게 확인을 알렸습니다 · {timeText(confirmed,"second")} KST</p>
          : <><p>‘확인했어요’를 누르면 교수자에게 확인 시각이 전달됩니다. 점수는 바뀌지 않습니다.</p>
            <button type="button" data-guidance-ack className={s.primary} disabled={!!busy} onClick={()=>void request(note)}>
              {busy === "ack" ? "확인 알리는 중…" : "확인했어요"}
            </button></>}
      </>}
    </div>
  </section>;
}
