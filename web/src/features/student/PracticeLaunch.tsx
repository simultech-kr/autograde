"use client";

import type {BrowserRun} from "./report.ts";
import {type ReactNode, useEffect, useRef, useState} from "react";
import {createPortal} from "react-dom";
import {StudentApiError, studentRequest} from "./client.ts";
import {coursePath, timeText, type PracticeDraftInfo} from "./model.ts";
import type {DraftScope} from "./practiceDraft.ts";
import {PracticeEditor, type GoogleRenewal} from "./PracticeEditor.tsx";
import type {Deadline} from "./SubmissionDeadline.tsx";
import {decodePracticePackage, type PracticePackage} from "./practicePackage.ts";
import {fetchPracticeZip} from "./workbench.ts";
import {parseRestoredSource, type PythonSource} from "./webSubmission.ts";
import s from "./student.module.css";

export type SubmittedPracticeFile = {id:string; version:number} & (
  {origin:"tab"; code:string} | {origin:"server"; student:string; revision:string}
);

type Props = {
  course: string; assignment: string; csrf: string; title: string; disabled: boolean;
  draft: string | undefined;
  remote?: DraftScope & {head:PracticeDraftInfo|null};
  hasEarlierDraft: boolean;
  selected: PythonSource | null;
  guidance?: ReactNode;
  submitted?: SubmittedPracticeFile;
  previewSlot: HTMLElement | null;
  onPreparing: (active:boolean) => void;
  remainingSeconds: number;
  deadline: Deadline;
  googleRenewal?: GoogleRenewal;
  onRenew?: (password: string, code: string) => Promise<string | null>;
  resume: boolean;
  onResume: () => void;
  onDraft: (code:string, starter:string, acceptedId?:string) => void;
  onStart: () => void;
  onReportRun?: (run: BrowserRun) => void;
  onUse: (code:string) => void;
  onDenied: () => void;
  onStale: (message:string) => void;
};

// No link to a blob page, persisted code or cached permissions. Reopening an
// exercise always goes through the same authorized POST as a practice download.
export function PracticeLaunch(props:Props) {
  const [draft, setDraft] = useState(props.draft);
  const [saved,setSaved] = useState(props.remote?.head);
  const version = props.remote?.head?.version;
  useEffect(() => setSaved(props.remote?.head), [version]);
  const [lab, setLab] = useState<PracticePackage | null>(null);
  const [restoredSource, setRestoredSource] = useState<{version:number; code:string}>();
  const [loading, setLoading] = useState(false);
  const [issue, setIssue] = useState("");
  const [replacement, setReplacement] = useState<PythonSource | "earlier" | "submitted" | null>(null);
  const controller = useRef<AbortController | null>(null);
  const button = useRef<HTMLButtonElement>(null);
  const resumed = useRef(false);
  const {selected, onPreparing, submitted} = props;
  const restoring = useRef<string | null>(null);
  const canRestore = submitted && !selected && !props.hasEarlierDraft &&
    (submitted.origin === "server" || draft !== submitted.code);
  // Another device can submit a newer version during the confirmation or
  // authorized ZIP fetch. A changed receipt invalidates the previous choice.
  useEffect(() => {
    if (restoring.current && restoring.current !== submitted?.id) {
      controller.current?.abort();
      restoring.current = null;
      setReplacement(null);
      onPreparing(false);
    }
  }, [submitted?.id, onPreparing]);
  useEffect(() => () => {
    controller.current?.abort();
    controller.current = null;
    onPreparing(false);
  }, [onPreparing]);
  useEffect(() => {
    if (props.disabled) {
      controller.current?.abort();
      if (replacement) onPreparing(false);
      setReplacement(null);
    }
  }, [props.disabled, replacement, onPreparing]);
  useEffect(() => {
    setIssue("");
    setReplacement(null);
    return () => controller.current?.abort();
  }, [selected]);
  useEffect(() => {
    if (selected || props.hasEarlierDraft || !props.resume || props.disabled || resumed.current || !document.hasFocus() ||
        document.visibilityState !== "visible") return;
    // A tab that merely returned from Google still has the authorized lab.
    // Reload the ZIP only after the login and CSRF have actually rotated.
    if (lab) {props.onResume(); return;}
    // Only the student's explicit reauthentication can request a fresh exercise.
    // Defer one tick so a discarded Strict Mode mount cannot start a second POST.
    const timer = setTimeout(() => {
      resumed.current = true;
      props.onResume();
      void prepare();
    }, 0);
    return () => clearTimeout(timer);
  }, [props.resume, props.disabled, props.hasEarlierDraft, selected, lab]);

  async function prepare(restore = false) {
    if (controller.current || props.disabled || !document.hasFocus() || document.visibilityState !== "visible") return;
    if (restore && (!canRestore || !submitted)) return;
    const copy = restore ? submitted : undefined;
    restoring.current = copy?.id ?? null;
    onPreparing(true);
    const replace = props.hasEarlierDraft ? "earlier" :
      copy && draft !== undefined ? "submitted" :
      selected && draft !== undefined && draft !== selected.preview ? selected : null;
    if (replace && replacement !== replace) {
      setIssue("");
      setReplacement(replace);
      return;
    }
    setReplacement(null);
    if (typeof window.HTMLDialogElement?.prototype?.showModal !== "function" || !window.crypto.subtle ||
        !window.Worker || !window.DecompressionStream || !window.MessageChannel || !window.WebAssembly) {
      setIssue("이 환경에서는 바로 실행할 수 없습니다. 최신 Chrome에서 수업 포털을 열거나 연습 ZIP을 받으세요.");
      onPreparing(false);
      return;
    }
    const job = new AbortController();
    controller.current = job;
    const stop = () => job.abort();
    const timer = window.setTimeout(stop, 120000);
    window.addEventListener("blur", stop);
    document.addEventListener("visibilitychange", stop);
    setLoading(true); setIssue("");
    try {
      const blob = await fetchPracticeZip(props.course, props.assignment, props.csrf, job.signal);
      const next = await decodePracticePackage(blob, job.signal);
      job.signal.throwIfAborted();
      // The lab download can take time. Ask for the student's exact receipt
      // last, after checking that this view still wants the same submission.
      let restored: string | undefined;
      if (copy?.origin === "server") {
        if (restoring.current !== copy.id || !document.hasFocus() || document.visibilityState !== "visible") return;
        const response = await studentRequest(coursePath(props.course) + "/assignments/" + props.assignment + "/submissions",
          {csrf:props.csrf, action:"restore", revision:copy.revision, submission_id:copy.id}, job.signal);
        job.signal.throwIfAborted();
        restored = parseRestoredSource(response, copy.student, props.course, props.assignment, copy.id, copy.revision);
      }
      if (!button.current?.isConnected || button.current.disabled || !document.hasFocus() || document.visibilityState !== "visible") return;
      // Do not replace either the preview or a previous draft until this
      // assignment's authorized practice package has loaded successfully.
      if (copy && restoring.current !== copy.id) return;
      if (copy || selected || props.hasEarlierDraft) {
        const code = copy?.origin === "tab" ? copy.code : restored ?? selected?.preview ?? next.lesson.starter;
        setRestoredSource(copy?.origin === "server" ? {version:copy.version, code} : undefined);
        setDraft(code);
        props.onDraft(code, next.lesson.starter, copy?.id);
      }
      props.onStart();
      setLab(next);
    } catch (error) {
      if (controller.current !== job) return;
      if (job.signal.aborted) {
        setIssue("연습 준비를 중단했습니다. 다시 열어 주세요.");
      } else if (error instanceof StudentApiError) {
        if (error.status === 401 || error.status === 403 && (copy?.origin !== "server" ||
            ["invalid_csrf", "course_access_denied"].includes(error.code))) props.onDenied();
        else if ([403,404,409].includes(error.status)) props.onStale(error.message);
        else setIssue(error.message);
      } else {
        setIssue(copy?.origin === "server" ? "제출본을 확인하지 못했습니다. 과제를 다시 열어 최신 제출을 확인하세요." :
          "실습 환경을 확인할 수 없습니다. 최신 Chrome에서 다시 시도하거나 연습 ZIP을 받아 사용하세요.");
      }
    } finally {
      clearTimeout(timer);
      window.removeEventListener("blur", stop);
      document.removeEventListener("visibilitychange", stop);
      if (controller.current === job) {
        controller.current = null;
        restoring.current = null;
        setLoading(false);
        onPreparing(false);
      }
    }
  }
  const label = selected ? "선택한 파일로 실습" : draft === undefined ? "브라우저에서 실습" : "작성한 코드 이어서 실습";
  const restoreLabel = submitted?.origin === "server" ? "서버 제출본으로 이어서 실습" : "제출한 파일로 수정";
  const replacing = replacement !== null;
  const launch = <div className={s.practiceLaunch}>
    {props.remote && saved && !props.disabled && <p className={s.muted} data-testid="practice-draft-available">
      <strong>서버 임시본 있음</strong> · {timeText(saved.saved_at)} KST<br/>실습 창에서 ‘서버 임시본 → 임시본 불러오기’를 선택하세요.</p>}
    {canRestore && !replacing && !loading && <button type="button"
      data-testid={submitted.origin === "server" ? "restore-server-submission" : "practice-submitted-open"}
      className={draft === undefined ? s.primary : s.secondary} disabled={props.disabled} aria-haspopup="dialog"
      aria-label={props.title + " · " + restoreLabel + " · 버전 " + submitted.version}
      onClick={() => void prepare(true)}>{restoreLabel} · 버전 {submitted.version}</button>}
    <button ref={button} type="button" data-testid={selected ? "practice-file-open" : "practice-open"}
      className={selected || canRestore && draft === undefined ? s.secondary : s.primary} hidden={!!replacing}
      disabled={props.disabled} aria-haspopup="dialog" aria-busy={loading}
      aria-label={props.title + " · " + (loading ? "연습 준비 중단" : label)}
      onClick={() => loading ? controller.current?.abort() : void prepare()}>
      {loading ? "연습 준비 중단" : label}
    </button>
    {replacing && <>
      {replacement === "earlier" ? <p role="alert">실습 설정이 바뀌었습니다. 위의 ‘실습 설정 변경 전 작성한 코드 확인’에서 먼저 저장하세요.
        {" "}{selected ? <><bdi>{selected.name}</bdi> 파일</> : "새 시작 코드"}로 실습을 열면 이전 코드가 사라집니다.</p> :
        replacement === "submitted" ? <p role="alert">이 탭에 작성 중인 코드가 있습니다. 제출한 버전 {submitted?.version}으로 바꾸면 작성 중인 코드가 사라집니다. 보관하려면 취소하고 실습에서 먼저 저장하세요.</p> :
        <p role="alert">이 탭에서 작성한 코드가 있습니다. <bdi>{replacement.name}</bdi> 파일을 열면 작성한 코드가 사라집니다.</p>}
      <div className={s.actions}>
        <button type="button" data-testid="practice-file-cancel" className={s.secondary} autoFocus
          onClick={() => {restoring.current = null; setReplacement(null); onPreparing(false); requestAnimationFrame(() => button.current?.focus());}}>취소</button>
        <button type="button" data-testid="practice-file-replace" className={s.primary} disabled={props.disabled}
          onClick={() => void prepare(replacement === "submitted")}>{replacement === "earlier" ? "이전 코드를 지우고 새 실습 열기" :
            replacement === "submitted" ? "제출한 파일로 바꾸기" : "작성한 코드를 파일 내용으로 바꾸기"}</button>
      </div>
    </>}
    {loading && <p role="status">Python과 공개 예제를 준비하고 있습니다…</p>}
    {issue && <p role="alert" className={s.error}>{issue}</p>}
  </div>;
  return <>
    {selected ? props.previewSlot && createPortal(launch, props.previewSlot) : launch}
    {lab && <PracticeEditor onReportRun={props.onReportRun} lab={lab} title={props.title} initialCode={draft ?? lab.lesson.starter}
      remote={props.remote && {...props.remote, onUpdate:setSaved, onDenied:props.onDenied}}
      guidance={props.disabled ? undefined : props.guidance}
      restoredSource={restoredSource}
      onRestoreDraft={() => setRestoredSource(undefined)}
      remainingSeconds={props.remainingSeconds} deadline={props.deadline} onRenew={props.onRenew} googleRenewal={props.googleRenewal}
      disabled={props.disabled} onDraft={code => {setDraft(code); props.onDraft(code, lab.lesson.starter);}} onClose={() => setLab(null)}
      onUse={(code) => {
        if (props.disabled || !document.hasFocus() || document.visibilityState !== "visible") return;
        setDraft(code);
        props.onDraft(code, lab.lesson.starter);
        setLab(null);
        props.onUse(code);
      }}/>}
  </>;
}
