"use client";

import {assignmentLabel} from "../results/assignmentLabels.ts";
import {useEffect, useRef, useState} from "react";
import {StudentApiError} from "./client.ts";
import {StudentContractError, type Assignment} from "./model.ts";
import {fetchPracticeZip} from "./workbench.ts";
import s from "./student.module.css";

type Props = {
  course: string; assignment: Assignment; csrf: string; disabled: boolean; refresh: () => void;
};

// A download is independent from IDE acceptance, claim codes and submission
// status. The parent remounts this component whenever the course session changes.
export function PracticeDownload({course, assignment, csrf, disabled, refresh}: Props) {
  const [busy, setBusy] = useState(false), [error, setError] = useState(""), [message, setMessage] = useState("");
  const request = useRef<AbortController | null>(null);
  const urls = useRef(new Map<string, ReturnType<typeof setTimeout>>());
  const button = useRef<HTMLButtonElement>(null);
  useEffect(() => () => {
    request.current?.abort();
    request.current = null;
    for (const [url, timer] of urls.current) {clearTimeout(timer); URL.revokeObjectURL(url);}
    urls.current.clear();
  }, []);

  async function download() {
    if (disabled || request.current || !document.hasFocus() || document.visibilityState !== "visible") return;
    const controller = new AbortController();
    request.current = controller;
    setBusy(true); setError(""); setMessage("");
    const cancel = () => controller.abort();
    const timeout = setTimeout(cancel, 120000);
    window.addEventListener("blur", cancel);
    document.addEventListener("visibilitychange", cancel);
    try {
      const blob = await fetchPracticeZip(course, assignment.assignment_id, csrf, controller.signal);
      if (!button.current?.isConnected || !document.hasFocus() || document.visibilityState !== "visible") return;
      const title = assignmentLabel(assignment).heading.replace(/[^가-힣A-Za-z0-9 _-]/gu,"_").slice(0,64).trim() || "Python";
      const link = document.createElement("a");
      const url = URL.createObjectURL(blob);
      urls.current.set(url, setTimeout(() => {URL.revokeObjectURL(url); urls.current.delete(url);}, 60000));
      link.href = url; link.download = `Autograde-${title}-연습.zip`; link.hidden = true;
      document.body.append(link);
      try {link.click();} finally {link.remove();}
      setMessage("브라우저 다운로드 목록을 확인하세요. 연습 ZIP을 받아도 과제는 수락되거나 제출되지 않습니다.");
    } catch (failure) {
      if (request.current !== controller) return;
      if (controller.signal.aborted) setError("다운로드가 중단되었습니다. 연습 ZIP을 다시 받으세요.");
      else if (failure instanceof StudentApiError) {
        setError(failure.message);
        if ([401,403].includes(failure.status)) refresh();
      } else if (failure instanceof StudentContractError) {
        setError("연습 ZIP의 형식이나 크기를 확인할 수 없습니다. 다시 시도하고 반복되면 교수자에게 문의하세요.");
      } else setError("서버에 연결하지 못했습니다. 연결을 확인하고 다시 시도하세요.");
    } finally {
      clearTimeout(timeout);
      window.removeEventListener("blur", cancel);
      document.removeEventListener("visibilitychange", cancel);
      if (request.current === controller) {request.current = null; setBusy(false);}
    }
  }

  const label = busy ? "연습 ZIP 받는 중…" : "연습 ZIP 받기";
  const description = `practice-guide-${assignment.assignment_id}`;
  return <div className={s.practiceDownload}>
    <button type="button" data-testid="practice-download" className={s.secondary} ref={button}
      aria-label={assignmentLabel(assignment).label + " · " + label}
      aria-describedby={description} disabled={disabled || busy} aria-busy={busy || undefined}
      onClick={() => void download()}>{label}</button>
    <p id={description}>오프라인에서 설치 없이 연습하려면 압축을 풀고 Chrome에서 HTML 파일을 여세요.
      {" "}작성한 <code>main.py</code>를 {assignment.web_submission_revision ? "저장한 뒤 이 화면에서 공식 제출하세요." : "저장해 과제 폴더에 옮긴 뒤 IDE에서 공식 제출하세요."}</p>
    {error && <p role="alert" className={s.error}>{error}</p>}
    {message && <p role="status">{message}</p>}
  </div>;
}
