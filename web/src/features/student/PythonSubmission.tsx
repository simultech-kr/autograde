"use client";

import type {BrowserRun} from "./report.ts";
import {useCallback, useEffect, useRef, useState} from "react";
import {StudentApiError, studentRequest} from "./client.ts";
import {coursePath} from "./model.ts";
import {parseWebReceipt, readPythonFile, type PythonSource, type WebReceipt} from "./webSubmission.ts";
import {PracticeLaunch} from "./PracticeLaunch.tsx";
import {SubmissionDeadline, type Deadline} from "./SubmissionDeadline.tsx";
import s from "./student.module.css";

type Props = {
  student: string; course: string; assignment: string; title: string; revision: string; csrf: string;
  deadline: Deadline;
  practice?: {onReportRun?: (run: BrowserRun) => void; draft: string | undefined; onDraft: (code: string, starter: string) => void;
    remainingSeconds: number; resume: boolean; onResume: () => void;
    onRenew?: (password: string, code: string) => Promise<string | null>};
  disabled: boolean; resubmission: boolean; begin: (id: string, preview: string) => boolean; finish: () => void;
  pendingId?: string; forget: (id: string) => void;
  onAccepted: (receipt: WebReceipt, requestId: string) => void; onDenied: () => void;
  onFailure: (message: string | null, refresh: boolean) => void;
};

// The parent keys this panel by student, course session, assignment and revision.
// A native file picker can blur the page. Keep the preview in memory behind the
// privacy shield until the account is revalidated; never initiate a POST on focus.
export function PythonSubmission(props: Props) {
  const [open, setOpen] = useState(false), [reading, setReading] = useState(false), [sending, setSending] = useState(false);
  const [file, setFile] = useState<PythonSource | null>(null), [confirmed, setConfirmed] = useState(false);
  const [previewSlot, setPreviewSlot] = useState<HTMLDivElement | null>(null);
  const [preparing, setPreparing] = useState(false);
  const onPreparing = useCallback((active:boolean) => {
    setPreparing(active);
    if (active) setConfirmed(false);
  }, []);
  const [issue, setIssue] = useState(""), [retry, setRetry] = useState("");
  const generation = useRef(0), request = useRef<AbortController | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  const preview = useRef<HTMLPreElement>(null);
  const [fromEditor, setFromEditor] = useState(false);
  const panel = "web-submit-" + props.assignment;
  // After navigation we may have the lookup key but no longer have the exact
  // file. Never bind that key to a new preview or send a second request by mistake.
  const recoveryOnly = Boolean(props.pendingId && props.pendingId !== retry && !sending);
  useEffect(() => () => {generation.current++; request.current?.abort();}, []);
  useEffect(() => {
    if (retry && !props.pendingId) {
      if (picker.current) picker.current.value = "";
      setRetry(""); setConfirmed(false); setIssue(""); setFile(null); setFromEditor(false); setOpen(false);
    }
  }, [retry, props.pendingId]);

  useEffect(() => {
    if (fromEditor && file && open && !props.disabled) preview.current?.focus();
  }, [fromEditor, file, open]);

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
    if (props.disabled || preparing || !file || !confirmed || request.current || !document.hasFocus() || document.visibilityState !== "visible") return;
    const id = retry || Array.from(crypto.getRandomValues(new Uint8Array(16)), byte => byte.toString(16).padStart(2,"0")).join("");
    if (recoveryOnly || !props.begin(id, file.preview)) return;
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
        setRetry(id);
        setIssue("먼저 ‘접수번호만 조회’를 이용하세요. 접수 기록이 없고 마감 전이면 ‘같은 답안으로 접수 확인’으로 이 코드를 다시 보낼 수 있습니다.");
        props.onFailure(null, false);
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
    remainingSeconds={props.practice.remainingSeconds} deadline={props.deadline} onRenew={props.practice.onRenew}
    selected={fromEditor ? null : file} previewSlot={open ? previewSlot : null} onPreparing={onPreparing}
    resume={props.practice.resume} onResume={props.practice.onResume}
    draft={props.practice.draft} disabled={props.disabled || sending || reading || Boolean(retry) || recoveryOnly}
    onStart={() => {
      // The previous preview and confirmation cannot represent a new edit.
      if (picker.current) picker.current.value = "";
      setOpen(false); setFile(null); setIssue(""); setConfirmed(false); setFromEditor(false);
    }}
    onDraft={props.practice.onDraft}
    onUse={code => {
      setOpen(true);
      void select(new File([code], "main.py", {type:"text/x-python"}), true);
    }}
    onDenied={props.onDenied} onStale={message => props.onFailure(message, true)} />}
  <div className={s.webSubmission}>
    {props.practice && !open && <p className={s.muted}>{file && !fromEditor
      ? "제출 창을 열어 선택한 파일로 실습하거나 제출하세요."
      : "저장한 .py 파일로 실습하거나 제출하려면 아래에서 파일을 선택하세요."}</p>}
    <button type="button" className={open || props.practice ? s.secondary : s.primary} aria-expanded={open} aria-controls={panel}
      data-testid="web-submission-open" aria-label={props.title + " · " + toggle}
      disabled={preparing || sending || recoveryOnly || (!open && props.disabled)} onClick={() => setOpen(!open)}>{toggle}</button>
    <div id={panel} hidden={!open}>
      {open && !sending && !retry && !recoveryOnly && <SubmissionDeadline deadline={props.deadline} preview />}
      <p id={panel+"-help"}>{retry ? "접수번호를 확인하지 못했습니다. 같은 코드로 접수 여부를 먼저 확인하세요." :
        sending ? "공식 제출 요청을 보냈습니다." : fromEditor && file
        ? <>브라우저에서 작성한 <code>main.py</code>입니다. 과제와 코드를 확인하세요. 아직 서버에 제출하지 않았습니다.</>
        : <>수령 코드 없이 .py 파일 한 개를 <code>main.py</code>로 제출합니다. UTF-8(BOM 없음), 최대 32 KiB입니다.</>}</p>
      {(!fromEditor || !file) &&
      <label>Python 답안 파일
        <input ref={picker} type="file" accept=".py" autoComplete="off" aria-describedby={panel+"-help"} data-testid="web-submission-file"
          disabled={preparing || sending || Boolean(retry)} onChange={event => {
            void select(event.currentTarget.files?.[0]);
          }} />
      </label>}
      {reading && <p role="status">파일을 확인하고 있습니다.</p>}
      {file && <>
        <p role="status"><bdi>{file.name}</bdi> · {file.size.toLocaleString("ko-KR")} 바이트</p>
        <pre ref={preview} tabIndex={0} aria-label="제출할 코드 미리보기" data-testid="web-submission-preview"><code>{file.preview}</code></pre>
        {!fromEditor && <>
          {props.practice && !retry && !recoveryOnly && <div ref={setPreviewSlot} />}
          <p className={s.muted}>{props.practice && !retry && !recoveryOnly && "실습을 열어도 제출되지 않습니다. "}
            파일을 수정했다면 다시 선택하세요. 공식 제출 시 미리 본 코드가 채점 서버로 전송됩니다.</p>
        </>}
        <label className={s.authorConfirmation}>
          <input type="checkbox" checked={confirmed} data-testid="web-submission-confirm" disabled={preparing || sending}
            onChange={event => setConfirmed(event.currentTarget.checked)} />
          <span>제가 작성한 답안이며 ‘{props.title}’에 공식 제출할 코드를 확인했습니다.</span>
        </label>
      </>}
      {issue && <p role="alert" className={s.error}>{issue}</p>}
      {file && <div className={s.actions}>
        <button type="button" className={s.primary} data-testid="web-submission-send" disabled={props.disabled || preparing || !confirmed || sending}
          onClick={() => void submit()}>{sending ? "접수 확인 중…" : retry ? "같은 답안으로 접수 확인" : "이 코드로 공식 제출"}</button>
        <button type="button" className={s.secondary} disabled={preparing || sending || Boolean(retry && props.disabled)} onClick={() => {
          if (retry) props.forget(retry);
          if (picker.current) picker.current.value = "";
          setFile(null); setFromEditor(false); setConfirmed(false); setIssue(""); setRetry("");
        }}>{retry ? "접수 확인을 중단하고 파일 지우기" : "선택 취소"}</button>
      </div>}
      {sending && <p role="status">서버에서 접수번호를 받을 때까지 이 화면에 머물러 주세요.</p>}
    </div>
  </div></>;
}
