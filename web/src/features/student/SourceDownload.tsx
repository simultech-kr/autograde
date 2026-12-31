"use client";

import {assignmentLabel} from "../results/assignmentLabels.ts";
import {useId, useLayoutEffect, useRef, useState} from "react";
import {StudentApiError} from "./client.ts";
import {StudentContractError, type CourseData, type Receipt} from "./model.ts";
import {fetchSubmittedZip, hasSourceReceipt} from "./workbench.ts";
import s from "./student.module.css";
import w from "./workbench.module.css";

type Props = {data:CourseData; receipt:Receipt; canRead:()=>boolean; onDenied:()=>void};

export function SourceDownload(props:Props) {
  const {data, receipt} = props;
  if (!hasSourceReceipt(receipt) || (data.assignment_scope && data.assignment_scope !== receipt.assignment_id))
    return null;
  return <SourceControl {...props} key={JSON.stringify([data.student_key,data.csrf,data.course.course_key,
    receipt.assignment_id,receipt.submission_id,receipt.code_version,receipt.version])} />;
}

function SourceControl({data,receipt,canRead,onDenied}:Props) {
  const [open,setOpen] = useState(false), [busy,setBusy] = useState(false);
  const [notice,setNotice] = useState(""), [failure,setFailure] = useState("");
  const pending = useRef<AbortController|null>(null);
  const revoke = useRef<(()=>void)|null>(null);
  const trigger = useRef<HTMLButtonElement>(null), cancel = useRef<HTMLButtonElement>(null);
  const id = useId();
  const name = `${assignmentLabel(receipt).label} · 버전 ${receipt.version}`;

  function available() {
    const node = trigger.current;
    if (!node?.isConnected || !canRead() || !document.hasFocus() || document.visibilityState !== "visible" ||
      node.closest('details:not([open]),[hidden],[inert]')) return false;
    return !node.closest("[data-recent-records]") || !node.closest("main")?.querySelector('[data-records-open="true"]');
  }

  function close() {
    pending.current?.abort();
    pending.current = null;
    setOpen(false); setFailure(""); setBusy(false);
    trigger.current?.focus();
  }

  useLayoutEffect(() => () => {
    pending.current?.abort();
    pending.current = null;
    revoke.current?.();
  }, []);

  useLayoutEffect(() => {
    if (!open) return;
    cancel.current?.focus();
    const leave = () => {
      pending.current?.abort();
      pending.current = null;
      setBusy(false); setOpen(false); setFailure("");
    };
    const toggle = () => { if (trigger.current?.closest("details:not([open])")) leave(); };
    window.addEventListener("blur", leave);
    window.addEventListener("pagehide", leave);
    document.addEventListener("visibilitychange", leave);
    document.addEventListener("toggle", toggle, true);
    return () => {
      window.removeEventListener("blur", leave);
      window.removeEventListener("pagehide", leave);
      document.removeEventListener("visibilitychange", leave);
      document.removeEventListener("toggle", toggle, true);
    };
  }, [open]);

  async function download() {
    if (!open || pending.current || !available()) return;
    const request = new AbortController();
    pending.current = request;
    const timeout = setTimeout(() => request.abort(),120000);
    setBusy(true); setFailure("");
    try {
      const {blob,filename} = await fetchSubmittedZip(data.course.course_key, data.csrf, receipt, request.signal);
      if (pending.current !== request || request.signal.aborted || !available()) return;
      revoke.current?.();
      const url = URL.createObjectURL(blob);
      const release = () => {clearTimeout(timer); URL.revokeObjectURL(url); revoke.current = null;};
      const timer = setTimeout(release,60000);
      revoke.current = release;
      const link = document.createElement("a");
      link.href = url; link.download = filename; link.hidden = true;
      document.body.append(link);
      try {link.click();} finally {link.remove();}
      close();
      setNotice("브라우저의 다운로드 목록을 확인하세요. 자리를 떠나기 전에 ZIP과 압축을 푼 폴더를 지우세요.");
    } catch (error) {
      if (pending.current !== request) return;
      if (request.signal.aborted) setFailure("다운로드 시간이 초과되었습니다. 다시 시도하세요.");
      else if (error instanceof StudentApiError) {
        setFailure(error.message);
        if ([401,403].includes(error.status)) onDenied();
      } else if (error instanceof StudentContractError) {
        setFailure("제출본과 파일 정보가 일치하지 않아 저장하지 않았습니다. 새로고침 후 다시 시도하세요.");
      } else setFailure("다운로드를 완료하지 못했습니다. 연결 상태를 확인한 후 다시 시도하세요.");
    } finally {
      clearTimeout(timeout);
      if (pending.current === request) {pending.current = null; setBusy(false);}
    }
  }

  return <div className={w.source} onKeyDown={event=>{
    if (open && event.key==="Escape") {event.preventDefault();event.stopPropagation();close();}
  }}>
    <button type="button" ref={trigger} className={s.secondary} data-testid="student-source-toggle"
      aria-label={name+" · 제출 코드 ZIP"} aria-expanded={open} aria-controls={id}
      onClick={() => {if (open) close(); else if (available()) {setNotice(""); setOpen(true);}}}>제출 코드 ZIP</button>
    <div id={id} hidden={!open} className={w.sourceConfirm}>{open && <>
      <strong>{name}</strong>
      <p id={id+"-warning"}>공용 PC에 저장하면 다음 사용자가 코드와 개인정보를 볼 수 있습니다.
        사용 후 ZIP과 압축을 푼 폴더를 지우고 휴지통을 비우세요.</p>
      <div className={s.actions}>
        <button type="button" className={s.secondary} ref={cancel} data-testid="student-source-cancel"
          aria-describedby={id+"-warning"} onClick={close}>취소</button>
        <button type="button" className={s.primary} disabled={busy} data-testid="student-source-confirm"
          aria-describedby={id+"-warning"} onClick={()=>void download()}>{busy?"제출본 확인 중…":"ZIP 저장"}</button>
      </div>
      {failure && <p role="alert" className={s.error}>{failure}</p>}
    </>}</div>
    {notice && <p role="status">{notice}</p>}
  </div>;
}
