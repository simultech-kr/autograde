"use client";

import type {BrowserRun} from "./report.ts";
import {type ReactNode, useCallback, useEffect, useRef, useState} from "react";
import {StudentApiError, studentRequest} from "./client.ts";
import {coursePath, type PracticeDraftInfo} from "./model.ts";
import {parseWebReceipt, readPythonFile, reviewPythonSource, type PythonSource, type WebReceipt} from "./webSubmission.ts";
import type {GoogleRenewal} from "./PracticeEditor.tsx";
import {PracticeLaunch, type SubmittedPracticeFile} from "./PracticeLaunch.tsx";
import {SubmissionDeadline, type Deadline} from "./SubmissionDeadline.tsx";
import s from "./student.module.css";

type Props = {
  student: string; course: string; assignment: string; title: string; revision: string; csrf: string;
  deadline: Deadline; grading: string;
  practice?: {onReportRun?: (run: BrowserRun) => void; draft: string | undefined; hasEarlierDraft: boolean;
    saved?: PracticeDraftInfo | null;
    guidance?: ReactNode;
    submitted?: SubmittedPracticeFile;
    onDraft: (code: string, starter: string, acceptedId?: string) => void;
    remainingSeconds: number; resume: boolean; onResume: () => void;
    googleRenewal?: GoogleRenewal;
    onRenew?: (password: string, code: string) => Promise<string | null>};
  disabled: boolean; resubmission: boolean; begin: (id: string, preview: string, uploaded: boolean) => boolean; finish: () => void;
  pendingId?: string; forget: (id: string) => void;
  review?: {requestId: string; code: string; fromEditor: boolean};
  onAccepted: (receipt: WebReceipt, requestId: string) => void; onDenied: () => void;
  onFailure: (message: string | null, refresh: boolean, hold?: {requestId:string; retryAt?:number}) => void;
};

// The parent keys this panel by student, course session, assignment and revision.
// A native file picker can blur the page. Keep the preview in memory behind the
// privacy shield until the account is revalidated; never initiate a POST on focus.
export function PythonSubmission(props: Props) {
  // Entering or leaving review remounts this panel. Never restore the student's
  // confirmation, original local file name, picker or an editable replacement.
  const retry = props.review?.requestId;
  const [open, setOpen] = useState(Boolean(retry)), [reading, setReading] = useState(false), [sending, setSending] = useState(false);
  const [file, setFile] = useState<PythonSource | null>(() => props.review ? reviewPythonSource(props.review.code) : null);
  const [confirmed, setConfirmed] = useState(false);
  const [previewSlot, setPreviewSlot] = useState<HTMLDivElement | null>(null);
  const [preparing, setPreparing] = useState(false);
  const onPreparing = useCallback((active:boolean) => {
    setPreparing(active);
    if (active) setConfirmed(false);
  }, []);
  const [issue, setIssue] = useState("");
  const generation = useRef(0), request = useRef<AbortController | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  const preview = useRef<HTMLPreElement>(null);
  const [fromEditor, setFromEditor] = useState(props.review?.fromEditor ?? false);
  const panel = "web-submit-" + props.assignment;
  // After navigation we may have the lookup key but no longer have the exact
  // file. Never bind that key to a new preview or send a second request by mistake.
  const recoveryOnly = Boolean(props.pendingId && props.pendingId !== retry && !sending);
  const differentDraft = !fromEditor && !retry && file && props.practice?.draft !== undefined &&
    props.practice.draft !== file.preview;
  useEffect(() => () => {generation.current++; request.current?.abort();}, []);
  // Approval belongs to this visible review. Reopening a panel or returning
  // from account revalidation must not leave a previous answer ready to send.
  useEffect(() => {if (props.disabled) setConfirmed(false);}, [props.disabled]);
  useEffect(() => {
    if ((retry || fromEditor) && file && open && !props.disabled) preview.current?.focus();
  }, [retry, fromEditor, file, open, props.disabled]);

  async function select(next?: File, editor = false) {
    if (request.current || retry || preparing || !next) return;
    const version = ++generation.current;
    setFromEditor(editor); setConfirmed(false); setFile(null); setIssue(""); setReading(true);
    try {
      const parsed = await readPythonFile(next);
      if (generation.current === version) setFile(parsed);
    } catch (error) {
      if (generation.current === version) setIssue(error instanceof Error && error.name === "Error" ? error.message :
        "파일을 읽지 못했습니다. 저장 위치와 읽기 권한을 확인하세요.");
    } finally { if (generation.current === version) setReading(false); }
  }

  async function submit() {
    if (!open || props.disabled || preparing || !file || !confirmed || request.current || !document.hasFocus() || document.visibilityState !== "visible") return;
    const id = retry || Array.from(crypto.getRandomValues(new Uint8Array(16)), byte => byte.toString(16).padStart(2,"0")).join("");
    if (recoveryOnly || !props.begin(id, file.preview, !fromEditor)) return;
    const controller = new AbortController();
    request.current = controller;
    setSending(true); setIssue("");
    try {
      const path = coursePath(props.course) + "/assignments/" + props.assignment + "/submissions";
      const payload = await studentRequest(path, {csrf:props.csrf, request_id:id, revision:props.revision, source:file.source}, controller.signal);
      const receipt = parseWebReceipt(payload, props.student, props.course, props.assignment);
      if (!controller.signal.aborted) props.onAccepted(receipt, id);
    } catch (error) {
      if (controller.signal.aborted) return;
      if (error instanceof StudentApiError && (error.status === 401 || ["invalid_csrf","course_access_denied"].includes(error.code))) {props.onDenied(); return;}
      if (!(error instanceof StudentApiError) || error.status === 0 || error.status >= 500 || (error.status === 429 && error.code !== "submission_limit_exceeded") || error.status === 408) {
        // The portal keeps only this attempt's exact preview until a receipt
        // arrives. A second send requires a lookup and a fresh confirmation.
        setConfirmed(false); setIssue(""); setFile(null); setFromEditor(false); setOpen(false);
        props.onFailure(null, false, error instanceof StudentApiError
          ? {requestId:id, retryAt:error.retryAt} : undefined);
      } else {
        if (!retry) props.forget(id);
        setConfirmed(false); setIssue(error.message);
        props.onFailure(error.message, [403,404,409].includes(error.status));
      }
    } finally {
      request.current = null;
      if (!controller.signal.aborted) setSending(false);
      props.finish();
    }
  }

  const toggle = open ? "제출 창 닫기" : props.resubmission ? "웹에서 다시 제출" : "웹에서 공식 제출";
  return <>
  {props.practice && <PracticeLaunch onReportRun={props.practice.onReportRun} course={props.course} assignment={props.assignment} csrf={props.csrf} title={props.title}
    remote={props.practice.saved === undefined ? undefined : {student:props.student, course:props.course,
      assignment:props.assignment, csrf:props.csrf, revision:props.revision, head:props.practice.saved}}
    guidance={props.practice.guidance}
    remainingSeconds={props.practice.remainingSeconds} deadline={props.deadline} onRenew={props.practice.onRenew} googleRenewal={props.practice.googleRenewal}
    selected={fromEditor ? null : file} previewSlot={open ? previewSlot : null} onPreparing={onPreparing}
    submitted={file || open || reading ? undefined : props.practice.submitted}
    resume={props.practice.resume} onResume={props.practice.onResume}
    draft={props.practice.draft} hasEarlierDraft={props.practice.hasEarlierDraft}
    disabled={props.disabled || sending || reading || Boolean(retry) || recoveryOnly}
    onStart={() => {
      // The previous preview and confirmation cannot represent a new edit.
      setOpen(false); setFile(null); setIssue(""); setConfirmed(false); setFromEditor(false);
    }}
    onDraft={props.practice.onDraft}
    onUse={code => {
      setOpen(true);
      void select(new File([code], "main.py", {type:"text/x-python"}), true);
    }}
    onDenied={props.onDenied} onStale={message => props.onFailure(message, true)} />}
  <div className={s.webSubmission}>
    {!open && (file || props.practice) && !recoveryOnly && <p className={s.muted} data-testid="web-submission-resume">
      {retry ? "처음 보낸 답안을 다시 확인한 뒤 같은 요청 번호로 제출하세요."
        : file ? (fromEditor ? "브라우저 작성본을 다시 확인하거나 다른 .py 파일을 선택하세요."
          : "선택한 파일을 다시 확인하거나 다른 .py 파일을 선택하세요.")
        : "저장한 .py 파일로 실습하거나 제출하려면 아래에서 파일을 선택하세요."}
    </p>}
    <button type="button" className={open || props.practice ? s.secondary : s.primary} aria-expanded={open} aria-controls={panel}
      data-testid="web-submission-open" aria-label={props.title + " · " + toggle}
      disabled={preparing || sending || recoveryOnly || (!open && props.disabled)}
      onClick={() => {setConfirmed(false); setOpen(!open);}}>{toggle}</button>
    <div id={panel} hidden={!open}>
      {open && !sending && !recoveryOnly && <SubmissionDeadline deadline={props.deadline} preview />}
      <p id={panel+"-help"}>{retry ? "접수 기록이 없어 처음 보낸 답안을 불러왔습니다. 코드를 다시 확인하고 같은 요청 번호로 제출하세요. 이미 접수됐다면 기존 접수번호가 표시됩니다." :
        sending ? "공식 제출 요청을 보냈습니다." : fromEditor && file
        ? <>브라우저에서 작성한 <code>main.py</code>입니다. 과제와 코드를 확인하세요. 아직 서버에 제출하지 않았습니다.</>
        : <>수령 코드 없이 .py 파일 한 개를 <code>main.py</code>로 제출합니다. UTF-8(BOM 없음), 최대 32 KiB입니다.</>}</p>
      {!retry && <>
        <button type="button" className={s.secondary} data-testid="web-submission-pick"
          disabled={preparing || sending} aria-describedby={panel+"-help"}
          onClick={() => {setConfirmed(false); picker.current?.click();}}>
          {file ? fromEditor ? "다른 .py 파일 선택" : "Python 답안 파일 다시 선택" : "Python 답안 파일 선택"}
        </button>
        <input ref={picker} hidden type="file" accept=".py" autoComplete="off" aria-label="Python 답안 파일"
          data-testid="web-submission-file" disabled={preparing || sending} onChange={event => {
            const next = event.currentTarget.files?.[0];
            // A revised main.py at the same path can otherwise fire cancel
            // instead of change. Only the verified preview owns the filename.
            event.currentTarget.value = "";
            void select(next);
          }} />
      </>}
      {reading && <p role="status">파일을 확인하고 있습니다.</p>}
      {file && <>
        <p role="status"><bdi>{file.name}</bdi> · {file.size.toLocaleString("ko-KR")} 바이트</p>
        {differentDraft && <p id={panel+"-different"} role="status">
          선택한 파일이 브라우저 작성본과 다릅니다. 지금 제출하면 아래 파일이 채점됩니다. 작성본은 이 탭에 남습니다.
        </p>}
        <pre ref={preview} tabIndex={0} aria-label="제출할 코드 미리보기" data-testid="web-submission-preview"><code>{file.preview}</code></pre>
        {!fromEditor && !retry && <>
          {props.practice && !retry && !recoveryOnly && <div ref={setPreviewSlot} />}
          <p className={s.muted}>{props.practice && !retry && !recoveryOnly && "실습을 열어도 제출되지 않습니다. "}
            파일을 수정했다면 다시 선택하세요. 공식 제출 시 미리 본 코드가 채점 서버로 전송됩니다.</p>
          {props.practice && <p className={s.muted}>접수한 파일의 코드는 이 탭에서 다시 열 수 있습니다. 새로고침하거나 로그아웃하면 탭의 사본이 지워집니다.</p>}
        </>}
        <p id={panel+"-grading"} data-testid="web-submission-grading">{props.grading}</p>
        <label className={s.authorConfirmation}>
          <input type="checkbox" checked={confirmed} data-testid="web-submission-confirm" disabled={!open || props.disabled || preparing || sending}
            aria-describedby={differentDraft ? panel+"-different "+panel+"-grading" : panel+"-grading"}
            onChange={event => setConfirmed(event.currentTarget.checked)} />
          <span>제가 작성한 답안이며 ‘{props.title}’에 공식 제출할 코드를 확인했습니다.</span>
        </label>
      </>}
      {issue && <p role="alert" className={s.error}>{issue}</p>}
      {file && <div className={s.actions}>
        <button type="button" className={s.primary} data-testid="web-submission-send" disabled={!open || props.disabled || preparing || !confirmed || sending}
          onClick={() => void submit()}>{sending ? "접수 확인 중…" : retry ? "같은 답안으로 다시 제출" : "이 코드로 공식 제출"}</button>
        <button type="button" className={s.secondary} disabled={preparing || sending || Boolean(retry && props.disabled)} onClick={() => {
          if (retry) props.forget(retry);
          setFile(null); setFromEditor(false); setConfirmed(false); setIssue("");
        }}>{retry ? "접수 확인을 중단하고 파일 지우기" : "선택 취소"}</button>
      </div>}
      {sending && <p role="status">서버에서 접수번호를 받을 때까지 이 화면에 머물러 주세요.</p>}
    </div>
  </div></>;
}
