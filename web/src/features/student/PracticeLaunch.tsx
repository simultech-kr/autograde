"use client";

import type {BrowserRun} from "./report.ts";
import {useEffect, useRef, useState} from "react";
import {createPortal} from "react-dom";
import {StudentApiError} from "./client.ts";
import {PracticeEditor} from "./PracticeEditor.tsx";
import type {Deadline} from "./SubmissionDeadline.tsx";
import {decodePracticePackage, type PracticePackage} from "./practicePackage.ts";
import {fetchPracticeZip} from "./workbench.ts";
import type {PythonSource} from "./webSubmission.ts";
import s from "./student.module.css";

type Props = {
  course: string; assignment: string; csrf: string; title: string; disabled: boolean;
  draft: string | undefined;
  selected: PythonSource | null;
  previewSlot: HTMLElement | null;
  onPreparing: (active:boolean) => void;
  remainingSeconds: number;
  deadline: Deadline;
  onRenew?: (password: string, code: string) => Promise<string | null>;
  resume: boolean;
  onResume: () => void;
  onDraft: (code:string, starter:string) => void;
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
  const [lab, setLab] = useState<PracticePackage | null>(null);
  const [loading, setLoading] = useState(false);
  const [issue, setIssue] = useState("");
  const [replacement, setReplacement] = useState<PythonSource | null>(null);
  const controller = useRef<AbortController | null>(null);
  const button = useRef<HTMLButtonElement>(null);
  const resumed = useRef(false);
  const {selected, onPreparing} = props;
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
    if (selected || !props.resume || props.disabled || resumed.current || !document.hasFocus() ||
        document.visibilityState !== "visible") return;
    // Only the student's explicit reauthentication can request a fresh exercise.
    // Defer one tick so a discarded Strict Mode mount cannot start a second POST.
    const timer = setTimeout(() => {
      resumed.current = true;
      props.onResume();
      void prepare();
    }, 0);
    return () => clearTimeout(timer);
  }, [props.resume, props.disabled, selected]);

  async function prepare() {
    if (controller.current || props.disabled || !document.hasFocus() || document.visibilityState !== "visible") return;
    onPreparing(true);
    if (selected && draft !== undefined && draft !== selected.preview && replacement !== selected) {
      setIssue("");
      setReplacement(selected);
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
      if (!button.current?.isConnected || button.current.disabled || !document.hasFocus() || document.visibilityState !== "visible") return;
      // Do not replace either the preview or a previous draft until this
      // assignment's authorized practice package has loaded successfully.
      if (selected) {
        setDraft(selected.preview);
        props.onDraft(selected.preview, next.lesson.starter);
      }
      props.onStart();
      setLab(next);
    } catch (error) {
      if (controller.current !== job) return;
      if (job.signal.aborted) {
        setIssue("연습 준비를 중단했습니다. 다시 열어 주세요.");
      } else if (error instanceof StudentApiError) {
        if ([401,403].includes(error.status)) props.onDenied();
        else if ([404,409].includes(error.status)) props.onStale(error.message);
        else setIssue(error.message);
      } else {
        setIssue("실습 환경을 확인할 수 없습니다. 최신 Chrome에서 다시 시도하거나 연습 ZIP을 받아 사용하세요.");
      }
    } finally {
      clearTimeout(timer);
      window.removeEventListener("blur", stop);
      document.removeEventListener("visibilitychange", stop);
      if (controller.current === job) {
        controller.current = null;
        setLoading(false);
        onPreparing(false);
      }
    }
  }
  const label = selected ? "선택한 파일로 실습" : draft === undefined ? "브라우저에서 실습" : "작성한 코드 이어서 실습";
  const replacing = selected && replacement === selected;
  const launch = <div className={s.practiceLaunch}>
    <button ref={button} type="button" data-testid={selected ? "practice-file-open" : "practice-open"}
      className={selected ? s.secondary : s.primary} hidden={!!replacing}
      disabled={props.disabled} aria-haspopup="dialog" aria-busy={loading}
      aria-label={props.title + " · " + (loading ? "연습 준비 중단" : label)}
      onClick={() => loading ? controller.current?.abort() : void prepare()}>
      {loading ? "연습 준비 중단" : label}
    </button>
    {replacing && <>
      <p role="alert">이 탭에서 작성한 코드가 있습니다. <bdi>{selected.name}</bdi> 파일을 열면 작성한 코드가 사라집니다.</p>
      <div className={s.actions}>
        <button type="button" data-testid="practice-file-cancel" className={s.secondary} autoFocus
          onClick={() => {setReplacement(null); onPreparing(false); requestAnimationFrame(() => button.current?.focus());}}>취소</button>
        <button type="button" data-testid="practice-file-replace" className={s.primary} disabled={props.disabled}
          onClick={() => void prepare()}>작성한 코드를 파일 내용으로 바꾸기</button>
      </div>
    </>}
    {loading && <p role="status">Python과 공개 예제를 준비하고 있습니다…</p>}
    {issue && <p role="alert" className={s.error}>{issue}</p>}
  </div>;
  return <>
    {selected ? props.previewSlot && createPortal(launch, props.previewSlot) : launch}
    {lab && <PracticeEditor onReportRun={props.onReportRun} lab={lab} title={props.title} initialCode={draft ?? lab.lesson.starter}
      remainingSeconds={props.remainingSeconds} deadline={props.deadline} onRenew={props.onRenew}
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
