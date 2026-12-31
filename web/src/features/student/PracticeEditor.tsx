"use client";

import type {BrowserRun} from "./report.ts";
import {memo, useId, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode} from "react";
import {comparePublicOutput, outputKind} from "./publicOutput.ts";
import type {PracticePackage} from "./practicePackage.ts";
import {runPublicExamples, type PythonRow} from "./pythonRunner.ts";
import {SubmissionDeadline, type Deadline} from "./SubmissionDeadline.tsx";
import {PracticeDraftPanel, usePracticeAutosave, type DraftControls} from "./PracticeDraftPanel.tsx";
import s from "./practiceEditor.module.css";
import { MaintenanceNotice } from "../../components/MaintenanceNotice.tsx";

export type GoogleRenewal = {
  id?: string; proof?: {request_id: string; expires_at: string}; now: number; begin: (id:string) => void;
};
type Props = {
  remote?:DraftControls;
  googleRenewal?: GoogleRenewal;
  guidance?: ReactNode;
  lab: PracticePackage; title: string; initialCode: string; disabled: boolean;
  restoredSource?: {version:number; code:string};
  onRestoreDraft?: () => void;
  remainingSeconds: number; deadline: Deadline; onRenew?: (password: string, code: string) => Promise<string | null>;
  onReportRun?: (run: BrowserRun) => void;
  onDraft: (code: string) => void; onUse: (code: string) => void; onClose: () => void;
};
type Example = PracticePackage["lesson"]["cases"][number];
type Mode = "examples" | "custom" | "compare";
type ComparisonInput = {text: string; preset: number | null};
const normalize = (value: string) => value.replace(/\r\n/g, "\n");
const passed = (example: Example, row: PythonRow) => !row.error && normalize(row.stdout) === normalize(example.output);

// Teacher text and student output must stay text. Support a small subset of
// the lesson notation without resolving links, images, HTML or remote assets.
function inline(line: string) {
  return line.split(/(\x60[^\x60]+\x60|\*\*[^*]+\*\*)/g).map((token, index) =>
    index % 2 === 0 ? token : token.startsWith("**") ? <strong key={index}>{token.slice(2,-2)}</strong>
      : <code key={index}>{token.slice(1,-1)}</code>);
}

export function instructions(task: string, title?: string) {
  const lines = normalize(task).trim().split("\n");
  if (title && lines[0].replace(/^#\s+/, "").trim() === title.trim()) lines.shift();
  const nodes: ReactNode[] = [];
  const cells = (line: string) => line.trim().slice(1,-1).split("|").map(cell => cell.trim());
  for (let i = 0; i < lines.length;) {
    const key = i, line = lines[i++];
    if (!line.trim()) continue;
    if (/^\x60{3}/.test(line)) {
      const block = [];
      while (i < lines.length && !/^\x60{3}/.test(lines[i])) block.push(lines[i++]);
      i++;
      nodes.push(<pre key={key}>{block.join("\n")}</pre>);
    } else if (/^#{1,6} /.test(line)) {
      nodes.push(<h4 key={key}>{inline(line.replace(/^#{1,6} /, ""))}</h4>);
    } else if (line.startsWith("|") && line.endsWith("|") && /^\|(?: *:?-{3,}:? *\|)+$/.test(lines[i] ?? "")) {
      i++;
      const rows = [];
      while (i < lines.length && lines[i].startsWith("|") && lines[i].endsWith("|")) rows.push(cells(lines[i++]));
      nodes.push(<table key={key}><thead><tr>{cells(line).map((cell,j) =>
        <th scope="col" key={j}>{inline(cell)}</th>)}</tr></thead>
        <tbody>{rows.map((row,k) => <tr key={k}>{row.map((cell,j) => <td key={j}>{inline(cell)}</td>)}</tr>)}</tbody></table>);
    } else {
      nodes.push(<p key={key}>{inline(line)}</p>);
    }
  }
  return nodes.length ? nodes : title === undefined ? <p>아직 작성한 내용이 없습니다.</p> : <p>시작 코드와 공개 예제를 확인하고 문제를 풀어 보세요.</p>;
}

const Lesson = memo(function Lesson({lab}: {lab: PracticePackage}) {
  const {lesson, notices} = lab;
  return <>
    {instructions(lesson.task, lesson.title)}
    <details><summary>문제 원문 보기</summary><pre>{lesson.task}</pre></details>
    <details><summary>Python 실행 환경과 오픈소스 고지</summary>
      <p>Python {lab.runtime.version} · Pyodide {lab.runtime.pyodide}</p>
      {notices.map(({title,url,text},i) => <details key={i}><summary>{title}</summary><pre>{url}{"\n"}{text}</pre></details>)}
    </details>
  </>;
});

function errorHint(error: string) {
  if (/^(IndentationError|TabError):/.test(error)) return "들여쓰기에 탭과 공백을 섞었는지 확인하세요.";
  if (error.startsWith("SyntaxError:")) return "표시된 줄과 그 앞줄에서 괄호, 따옴표, 콜론을 확인하세요.";
  if (error.startsWith("NameError:")) return "변수나 함수의 철자와 처음 정의한 위치를 확인하세요.";
  if (error.startsWith("EOFError:")) return "입력보다 더 많은 줄을 읽고 있습니다. input() 호출을 확인하세요.";
  return "오류가 발생한 위치와 입력값을 확인하세요.";
}

type Difference = ReturnType<typeof comparePublicOutput>;

// Never inject markup or invisible-character labels into copied stdout. Use
// the normalized code point offset, not a UTF-16 index or a visual column.
const PublicValue = memo(function PublicValue({text, difference, label, testId}: {
  text:string; difference:Difference; label:string; testId?:string;
}) {
  const pane = useRef<HTMLPreElement>(null);
  const offset = difference?.offset;
  useLayoutEffect(() => {
    const box = pane.current;
    if (!box) return;
    const mark = box.querySelector("mark");
    if (!mark) {
      box.scrollTop = box.scrollLeft = 0;
      return;
    }
    // Move only this output. Keep the student's keyboard focus and page
    // position unchanged, including when the result wraps after a resize.
    function reveal() {
      if (!box || !mark) return;
      const bounds = box.getBoundingClientRect(), rect = mark.getClientRects()[0];
      if (!rect) return;
      box.scrollTop += rect.top - bounds.top - (box.clientHeight - rect.height) / 2;
      box.scrollLeft += rect.left - bounds.left - (box.clientWidth - rect.width) / 2;
    }
    reveal();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(reveal);
    observer.observe(box);
    return () => observer.disconnect();
  }, [offset, text]);

  let content:ReactNode = text || "출력 없음";
  if (difference) {
    const chars = Array.from(normalize(text));
    const ch = chars[difference.offset];
    const kind = outputKind(ch, difference.column);
    const hidden = !ch || /[\p{White_Space}\p{C}\p{Z}]/u.test(ch);
    content = <>{chars.slice(0,difference.offset).join("")}<mark
      title={"첫 차이 · " + kind} data-note={hidden ? ch === "\r" ? "CR" : kind : undefined}
    >{ch}</mark>{chars.slice(difference.offset + 1).join("")}</>;
  }
  return <pre ref={pane} data-testid={testId} aria-label={label} tabIndex={0}>{content}</pre>;
});

function OutputAdvice({difference}: {difference:NonNullable<Difference>}) {
  return <div className={s.advice} data-testid="practice-difference">
    <strong>{difference.label}</strong>{" "}{difference.advice}
  </div>;
}

function display(value: string, empty: string) {
  return value === "" ? empty : normalize(value).replace(/\n$/, "") || "빈 줄";
}

function ExampleResult({example, row, index, onLine, action}: {
  action?: ReactNode;
  example: Example; row?: PythonRow; index: number; onLine: (line: number) => void;
}) {
  const difference = useMemo(() => row && !row.error ? comparePublicOutput(example.output, row.stdout) : null, [example, row]);
  const ok = row && !row.error && !difference;
  return <li className={s.example} data-testid="practice-editor-case" tabIndex={-1} data-state={!row ? "ready" : ok ? "pass" : "fail"}>
    <div className={s.exampleTitle}>
      <strong>{index + 1}. {example.name || "공개 예제"}</strong>
      {row && <span>{ok ? "통과" : row.error ? "실행 오류" : "출력 다름"}</span>}
    </div>
    {difference && <OutputAdvice difference={difference}/>}
    <div className={s.values}>
      <div>입력<pre tabIndex={0} aria-label="입력">{display(example.input, "입력 없음")}</pre></div>
      <div>예상 출력<PublicValue text={example.output} difference={difference} label="예상 출력"/></div>
      {row && <div>내 출력<PublicValue text={row.stdout} difference={difference} label="내 출력"/></div>}
    </div>
    {row?.error && <div className={s.explanation}>
      <pre>{row.error}</pre>
      {errorHint(row.error)}
      {row.line && <button type="button" className={s.link} onClick={() => onLine(row.line!)}>main.py {row.line}행 보기</button>}
    </div>}
    {action}
  </li>;
}

// An arbitrary input has no known answer. A public answer is applicable only
// to that exact stdin, including its final newline, or to its selected preset.
function publicReference(examples: Example[], field: ComparisonInput) {
  if (field.preset !== null) return examples[field.preset];
  const exact = examples.filter(item => item.input === field.text);
  if (exact.length && exact.every(item => normalize(item.output) === normalize(exact[0].output))) return exact[0];
}

function comparisonStatus(rows: PythonRow[] | null) {
  if (!rows) return "두 입력을 한 번에 실행하세요. 채점하지 않습니다.";
  if (rows.some(row => row.error)) return "실행 오류 · 채점 안 함";
  return normalize(rows[0].stdout) === normalize(rows[1].stdout)
    ? "출력 같음 · 채점 안 함" : "출력 다름 · 채점 안 함";
}

function ComparisonField({side, examples, field, bytes, row, disabled, locked, onChange, shortcut, showLine, action}: {
  side:"a" | "b"; examples:Example[]; field:ComparisonInput; bytes:number; row?:PythonRow;
  disabled:boolean; locked:boolean; onChange:(field:ComparisonInput) => void;
  shortcut:(event:KeyboardEvent<HTMLTextAreaElement>) => void; showLine:(line:number) => void; action?:ReactNode;
}) {
  const textId = useId(), limitId = useId();
  const title = "입력 " + side.toUpperCase();
  const reference = publicReference(examples,field);
  const difference = useMemo(() => reference && row && !row.error ? comparePublicOutput(reference.output, row.stdout) : null, [reference, row]);
  const tooLarge = bytes > 4096;
  return <div role="group" aria-label={title}>
    <div className={s.pairHeading}>
      <label htmlFor={textId}>{title}</label>
      <select value={field.preset ?? ""} aria-label={title + " 예제 선택"} disabled={locked}
        data-testid={"practice-compare-preset-" + side} onChange={event => {
          const value = event.target.value;
          onChange({...field, preset:value === "" ? null : Number(value)});
        }}>
        <option value="">직접 입력</option>
        {examples.map((example,i) => <option key={i} value={i}>{i + 1}. {example.name || "공개 예제"}</option>)}
      </select>
    </div>
    <textarea id={textId} data-testid={"practice-compare-input-" + side} rows={2}
      value={field.preset === null ? field.text : examples[field.preset].input}
      aria-invalid={tooLarge} aria-describedby={tooLarge ? limitId : undefined} aria-keyshortcuts="Control+Enter Meta+Enter"
      disabled={disabled} readOnly={locked} spellCheck={false} autoComplete="off" autoCorrect="off" autoCapitalize="off"
      onKeyDown={shortcut} onChange={event => onChange({text:event.target.value,preset:null})}/>
    {tooLarge && <p id={limitId} role="alert">{title}을 UTF-8 기준 4 KiB 이하로 줄이세요.</p>}
    {row && <>
      <div className={s.pairHeading}>
        <strong>내 출력</strong>
        {row.error ? <span data-tone="fail">실행 오류</span> : reference &&
          <span data-tone={difference ? "fail" : "pass"}>{difference ? "예제와 다름" : "예제와 일치"}</span>}
      </div>
      <PublicValue text={row.stdout} difference={difference} label={title + " 내 출력"} testId={"practice-compare-output-" + side}/>
      {row.error && <div className={s.explanation} role="alert">
        <pre data-testid={"practice-compare-error-" + side}>{row.error}</pre>{errorHint(row.error)}
        {row.line && <button type="button" className={s.link} onClick={() => showLine(row.line!)}>main.py {row.line}행 보기</button>}
      </div>}
    </>}
    {reference && <><strong>예상 출력 · 공개 예제</strong>
      <PublicValue text={reference.output} difference={difference} label={title + " 예상 출력"} testId={"practice-compare-expected-" + side}/></>}
    {difference && <OutputAdvice difference={difference}/>}
    {action}
  </div>;
}

export function PracticeEditor({lab, title, initialCode, restoredSource, remote, onRestoreDraft, disabled: blocked, remainingSeconds, deadline, onRenew, googleRenewal, guidance,
  onDraft, onUse, onClose, onReportRun}: Props) {
  const [code, setCode] = useState(initialCode);
  // Only an explicitly selected report run may outlive this dialog. Never
  // include stdin in a code draft, renewal or official submission.
  const [mode, setMode] = useState<Mode>("examples");
  const custom = mode === "custom", comparing = mode === "compare";
  const [pair, setPair] = useState<ComparisonInput[]>(() =>
    [0,1].map(i => ({text:"", preset:lab.lesson.cases[i] ? i : null})));
  const [stdin, setStdin] = useState("");
  const input = useRef<HTMLTextAreaElement>(null);
  const inputId = useId(), inputHelp = useId();
  const [rows, setRows] = useState<PythonRow[] | null>(null);
  const [running, setRunning] = useState(false);
  const [message, setMessage] = useState("");
  const [downloadRequested, setDownloadRequested] = useState(false);
  const [issue, setIssue] = useState("");
  const [confirm, setConfirm] = useState<"save" | "reset" | "close" | "preview" | null>(null);
  const [renewOpen, setRenewOpen] = useState(false), [renewBusy, setRenewBusy] = useState(false);
  const [renewError, setRenewError] = useState("");
  // A second tab can open in the background without blur/focus. In that
  // case let the student check explicitly, without polling or auto-login.
  const [googleStarted, setGoogleStarted] = useState(false);
  // This public correlation ID never authenticates a user. The server binds
  // the proof to the existing session, verified subject, CSRF and plugin.
  const newId = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), byte => byte.toString(16).padStart(2,"0")).join("");
  const [renewId, setRenewId] = useState(() => googleRenewal?.id ?? (googleRenewal ? newId() : ""));
  const approvedFor = googleRenewal?.proof?.request_id === renewId
    ? Math.max(0, Math.ceil((Date.parse(googleRenewal.proof.expires_at) - googleRenewal.now) / 1000)) : null;
  const canCheckGoogle = googleRenewal && (googleRenewal.id === renewId || googleStarted) && approvedFor !== 0;
  const password = useRef<HTMLInputElement>(null), renewButton = useRef<HTMLButtonElement>(null);
  const renewal = useRef<symbol | null>(null);
  const modal = useRef<HTMLDialogElement>(null), source = useRef<HTMLTextAreaElement>(null);
  const gutter = useRef<HTMLPreElement>(null), results = useRef<HTMLOListElement>(null);
  const problem = useRef<HTMLDetailsElement>(null), request = useRef<AbortController | null>(null);
  const cancel = useRef<HTMLButtonElement>(null);
  const downloads = useRef(new Map<string, ReturnType<typeof setTimeout>>());
  const heading = useId(), field = useId(), help = useId(), renewPanel = useId(), renewHint = useId();
  const count = code.split("\n").length, examples = lab.lesson.cases;
  const total = mode === "examples" ? rows?.filter((row,i) => passed(examples[i],row)).length : undefined;
  const output = custom ? rows?.[0] : undefined;
  const inputBytes = new TextEncoder().encode(stdin).length;
  const pairInputs = pair.map(field => field.preset === null ? field.text : examples[field.preset].input);
  const pairBytes = comparing ? pairInputs.map(value => new TextEncoder().encode(value).length) : [];
  const tooLarge = custom && inputBytes > 4096 || pairBytes.some(n => n > 4096);
  const bytes = new TextEncoder().encode(code).length;
  const invalid = !code.trim() ? "코드를 입력하세요." : bytes > 32768 ? "코드를 UTF-8 기준 32 KiB 이하로 줄이세요." : "";
  const seconds = Number.isFinite(remainingSeconds) ? Math.max(0, Math.ceil(remainingSeconds)) : 0;
  const disabled = blocked || seconds === 0;
  // Allow time for a full grading wave and the receipt check. Google proof
  // still has its own three-minute window enforced on the server.
  const canRenew = !disabled && seconds <= (googleRenewal ? 180 : 390) && Boolean(onRenew);
  const warning = !disabled && seconds <= 120;
  const locked = disabled || running || renewBusy;
  const auto = usePracticeAutosave(remote, code, invalid, disabled, !!confirm || renewOpen || renewBusy);
  function reportButton(input: string, row?: PythonRow) {
    const select = onReportRun;
    if (!select || !row || row.error) return null;
    const exceeds = [input,row.stdout].some(text => new TextEncoder().encode(text).length > 4096);
    return exceeds ? <p>보고서에 연결하려면 입력과 출력을 각각 4 KiB 이하로 줄여 실행하세요.</p>
      : <button type="button" className={s.link} data-testid="practice-editor-report" disabled={locked}
          onClick={() => {
            select({kind:"browser",source:code,stdin:input,stdout:row.stdout});
            setDownloadRequested(false);
            setMessage("이 탭에 코드와 입출력을 임시 보관했습니다. 실습을 닫고 ‘실습 보고서’에서 근거로 연결하세요.");
          }}>보고서용 결과 선택</button>;
  }

  // The portal revalidates identity on focus. A native modal lives in the
  // top layer, so close it synchronously on blur as well as on prop changes.
  useLayoutEffect(() => {
    const dialog = modal.current!;
    const hide = () => {
      if (password.current) password.current.value = "";
      request.current?.abort();
      request.current = null;
      if (dialog.open) dialog.close();
    };
    const suspend = () => {
      if (request.current) setMessage("화면을 벗어나 실행을 중지했습니다. 다시 실행하세요.");
      hide(); setRunning(false); setRows(null); setIssue(""); setConfirm(null); setRenewOpen(false); setRenewError("");
    };
    if (disabled) {setRunning(false); setRows(null); setIssue(""); setConfirm(null);}
    else {
      dialog.showModal();
      window.addEventListener("blur", suspend);
      document.addEventListener("visibilitychange", suspend);
    }
    return () => {
      window.removeEventListener("blur", suspend);
      document.removeEventListener("visibilitychange", suspend);
      hide();
    };
  }, [disabled]);

  useLayoutEffect(() => {
    const input = password.current;
    if (!canRenew) {setRenewOpen(false); setRenewError("");}
    else if (renewOpen && !renewBusy) input?.focus();
    return () => {if (input) input.value = "";};
  }, [canRenew, renewOpen, renewBusy]);
  useLayoutEffect(() => () => {renewal.current = null;}, []);
  useLayoutEffect(() => {if (confirm) cancel.current?.focus();}, [confirm]);
  useLayoutEffect(() => {if (custom) input.current?.focus();}, [custom]);
  useLayoutEffect(() => {
    // Keep the reader's choice within a layout. When the two-column layout
    // returns, show the problem alongside the code instead of an empty column.
    const compact = window.matchMedia?.("(max-width: 800px), (max-height: 600px)");
    const syncLayout = () => {if (problem.current) problem.current.open = !compact?.matches;};
    syncLayout();
    compact?.addEventListener?.("change", syncLayout);
    const urls = downloads.current;
    return () => {
      compact?.removeEventListener?.("change", syncLayout);
      for (const [url,timer] of urls) {clearTimeout(timer); URL.revokeObjectURL(url);}
      urls.clear();
    };
  }, []);
  useLayoutEffect(() => {
    if (!rows || !results.current) return;
    const first = results.current.querySelector<HTMLElement>('[data-state="fail"]');
    results.current.scrollTop = first?.offsetTop || 0;
  }, [rows]);

  function showFailure() {
    const first = results.current?.querySelector<HTMLElement>('[data-state="fail"]');
    first?.focus({preventScroll:true});
    first?.scrollIntoView?.({block:"center"});
  }

  function invalidate(message: string) {
    request.current?.abort();
    request.current = null;
    setRunning(false); setRows(null); setMessage(message); setIssue(""); setConfirm(null);
  }
  function edit(next: string) {
    invalidate(mode === "examples" ? "코드를 수정했습니다. 예제를 다시 실행하세요." : "코드를 수정했습니다. 다시 실행하세요.");
    setDownloadRequested(false);
    setCode(next); onDraft(next);
  }
  function chooseMode(next: Mode) {
    if (disabled || renewal.current || mode === next) return;
    cancelRenew();
    invalidate("");
    setMode(next);
  }
  function shortcut(event: KeyboardEvent<HTMLTextAreaElement>) {
    if ((event.ctrlKey || event.metaKey) && event.key === "Enter" && !event.nativeEvent.isComposing) {
      event.preventDefault(); void run();
    }
  }
  function cancelRenew() {
    if (!renewOpen || renewal.current) return;
    if (password.current) password.current.value = "";
    setRenewError(""); setRenewOpen(false); renewButton.current?.focus();
  }
  async function renew() {
    const input = password.current;
    if (!canRenew || !onRenew || (!input && !canCheckGoogle) || !modal.current?.open || renewal.current || request.current) return;
    if (input && !input.value) {setRenewError("현재 비밀번호를 입력하세요."); input.focus(); return;}
    const attempt = Symbol();
    renewal.current = attempt;
    setRenewBusy(true); setRenewError("");
    // The parent retains the draft in this tab only. No password in React
    // state, form serialization, worker messages or persistent storage.
    const secret = input?.value ?? "";
    if (input) input.value = "";
    let result: string | null;
    try { result = await onRenew(secret, code); }
    catch { result = "로그인 연장을 확인하지 못했습니다. 연결을 확인해 다시 시도하세요."; }
    if (renewal.current !== attempt) return;
    renewal.current = null;
    setRenewBusy(false);
    if (result) setRenewError(result);
    else {setRenewOpen(false); source.current?.focus();}
  }
  function stop() {
    request.current?.abort(); request.current = null;
    setRunning(false); setMessage("실행을 중지했습니다.");
  }
  async function run() {
    if (disabled || invalid || tooLarge || renewal.current || request.current || !modal.current?.open) return;
    cancelRenew();
    const job = new AbortController();
    request.current = job;
    setRows(null); setIssue(""); setConfirm(null); setMessage(""); setRunning(true);
    try {
      const inputs = comparing ? pairInputs : custom ? [stdin] : examples.map(item => item.input);
      const response = await runPublicExamples(lab.runtime, code, inputs, job.signal);
      if (request.current === job) setRows(response);
    } catch (error) {
      if (request.current === job) setIssue(error instanceof Error ? error.message : "예제를 실행하지 못했습니다. 다시 시도하세요.");
    } finally {
      if (request.current === job) {request.current = null; setRunning(false);}
    }
  }
  function showLine(line: number) {
    const editor = source.current;
    if (!editor || line > count) return;
    const lines = code.split("\n"), offset = lines.slice(0, line - 1).join("\n").length + (line > 1 ? 1 : 0);
    editor.focus();
    editor.setSelectionRange(offset,offset + lines[line-1].length);
    editor.scrollTop = Math.max(0,line - 3) * parseFloat(getComputedStyle(editor).lineHeight);
  }
  function requestSave() {
    if (locked || !code || confirm || !modal.current?.open) return;
    cancelRenew();
    setDownloadRequested(false);
    setConfirm("save");
  }
  function dismissConfirmation() {
    setConfirm(null);
    source.current?.focus();
  }
  function save() {
    if (locked || !modal.current?.open || confirm !== "save") return;
    dismissConfirmation();
    try {
      const url = URL.createObjectURL(new Blob([code],{type:"text/x-python;charset=utf-8"}));
      const urls = downloads.current;
      urls.set(url, setTimeout(() => {URL.revokeObjectURL(url); urls.delete(url);}, 60000));
      const link = document.createElement("a");
      link.download = "main.py"; link.href = url; link.hidden = true;
      modal.current.append(link);
      try {link.click();} finally {link.remove();}
      setDownloadRequested(true);
    } catch {setIssue("파일을 저장하지 못했습니다. 브라우저의 다운로드 설정을 확인하세요.");}
  }
  function close(discard = false) {
    if (renewal.current) return;
    if (!discard && (auto.dirty || auto.issue)) {setConfirm("close"); return;}
    if (password.current) password.current.value = "";
    request.current?.abort(); request.current = null;
    onClose();
  }

  return <dialog ref={modal} className={s.dialog} aria-labelledby={heading} data-testid="practice-editor"
    onKeyDown={event => {
      // A browser page archive is not a Python answer. Keep the shortcut
      // scoped to this dialog and require exactly the same export consent.
      if ((event.ctrlKey || event.metaKey) && !event.altKey && !event.shiftKey &&
          (event.key.toLowerCase() === "s" || event.code === "KeyS")) {
        event.preventDefault();
        if (event.target === source.current && !event.repeat && !event.nativeEvent.isComposing) requestSave();
        return;
      }
      // A repeated native cancel may be noncancelable. Keep Escape inside
      // the inline password prompt without closing the practice dialog.
      if (renewOpen && event.key === "Escape" && !event.nativeEvent.isComposing) {
        event.preventDefault(); cancelRenew();
      }
    }}
    onCancel={event => {
      event.preventDefault();
      if (renewOpen) cancelRenew();
      else if (confirm) dismissConfirmation();
      else close();
    }}>
    <div className={s.heading}>
      <div><span>Python {lab.runtime.version} · 브라우저 연습</span><h2 id={heading}>{title}</h2></div>
      <button type="button" className={s.secondary} data-testid="practice-editor-close" disabled={renewBusy} onClick={() => close()}>닫기</button>
    </div>
    <MaintenanceNotice audience="student" />
    <div className={s.session} data-urgent={warning || undefined}>
      {restoredSource && <strong data-testid="practice-source-version">{code === restoredSource.code ?
        `서버 제출본 · 버전 ${restoredSource.version}` : `버전 ${restoredSource.version}에서 수정 중 · 미제출`}</strong>}
      <SubmissionDeadline deadline={deadline} />
      <span role="timer" aria-live="off" data-testid="practice-editor-time">
        로그인 <strong>{Math.floor(seconds/60)}분 {String(seconds%60).padStart(2,"0")}초</strong> 남음
      </span>
      {canRenew && !googleRenewal && !warning && !renewOpen && <span className={s.sessionAdvice}>
        채점에 시간이 걸리면 제출 전에 로그인을 연장하세요.
      </span>}
      {warning && <span role="alert" className={s.sessionWarning}>
        {remote ? "로그인 종료 전 서버에 임시 저장하거나 main.py를 저장하세요." :
          onRenew ? "로그인 종료 시 미제출 코드는 사라집니다. main.py를 저장하거나 로그인을 연장하세요." :
          "로그인 연장을 사용할 수 없습니다. 종료 전에 main.py를 본인 저장소에 저장하세요."}
      </span>}
      {canRenew && googleRenewal && !running && !renewBusy && <div className={s.googleRenew}>
        <span>{approvedFor === 0 ? "확인 시간이 지났습니다. 다시 확인하세요." :
          approvedFor ? "같은 계정을 확인했습니다. " : "새 탭에서 같은 계정을 선택한 뒤 돌아오세요. "}
          {approvedFor ? <span role="timer" aria-live="off">{approvedFor}초 남음</span> : null}</span>
        {canCheckGoogle && <button type="button" data-testid="practice-google-finish"
          onClick={() => void renew()}>{approvedFor ? "로그인 연장 완료" : "확인 후 연장"}</button>}
        <a href={"/student/google/login?renew=" + renewId} target="_blank" rel="noopener noreferrer"
          data-testid="practice-google-start" onClick={event => {
            const id = googleStarted || googleRenewal.id ? newId() : renewId;
            event.currentTarget.href = "/student/google/login?renew=" + id;
            setRenewId(id); setConfirm(null); setRenewError(""); setGoogleStarted(true); onDraft(code); googleRenewal.begin(id);
          }}>{canCheckGoogle || approvedFor === 0 ? "Google 계정 다시 확인" : "Google로 로그인 연장"} ↗</a>
        <span>다른 탭의 코드는 연장 전에 따로 저장하세요.</span>
        {renewError && <span role="alert">{renewError}</span>}
      </div>}
      {canRenew && googleRenewal && renewBusy && <span role="status">로그인을 연장하고 있습니다…</span>}
      {canRenew && !googleRenewal && <button type="button" ref={renewButton} className={s.secondary}
        aria-expanded={renewOpen} aria-controls={renewOpen ? renewPanel : undefined} data-testid="practice-editor-renew"
        disabled={renewBusy || running} onClick={() => {
          if (renewOpen) cancelRenew();
          else {setRenewError(""); setConfirm(null); setRenewOpen(true);}
        }}>로그인 연장</button>}
    </div>
    {canRenew && !googleRenewal && renewOpen && <form className={s.renew} id={renewPanel} autoComplete="off"
      aria-label="로그인 연장" aria-busy={renewBusy} onSubmit={event => {event.preventDefault(); void renew();}}
      onBlur={event => {
        if (password.current && (!(event.relatedTarget instanceof HTMLElement)
          || !event.currentTarget.contains(event.relatedTarget))) password.current.value = "";
      }}>
      <label>현재 비밀번호
        <input ref={password} type="password" autoComplete="off" minLength={8} maxLength={128} required disabled={renewBusy}
          aria-describedby={renewHint} data-testid="practice-editor-password" />
      </label>
      <div className={s.actions}>
        <button type="button" className={s.secondary} onClick={cancelRenew} disabled={renewBusy}
          data-testid="practice-editor-renew-cancel">취소</button>
        <button type="submit" disabled={renewBusy} data-testid="practice-editor-renew-submit"
          onMouseDown={event => {
            // Keep focus until submit on browsers that blur the field but
            // do not transfer focus to a clicked button.
            if (event.button === 0 && document.activeElement === password.current) event.preventDefault();
          }}>
          {renewBusy ? "확인 중…" : "연장하기"}
        </button>
      </div>
      <p id={renewHint} role={renewError ? "alert" : "status"} className={renewError ? s.error : undefined}>
        {renewError || (renewBusy ? "비밀번호를 확인하고 있습니다." : "작성한 코드는 이 탭에 남습니다. 과제 마감 시간은 바뀌지 않습니다.")}
      </p>
    </form>}
    <div className={s.workspace}>
      <div className={s.reading}>
        {!disabled && !renewBusy && guidance && <div className={s.guidance} data-testid="practice-editor-guidance">{guidance}</div>}
        <details ref={problem} className={s.problem}>
          <summary>문제 설명</summary>
          <Lesson lab={lab}/>
        </details>
      </div>
      <div className={s.work} data-comparing={comparing || undefined}
        data-review={total !== undefined && total < examples.length || undefined}>
        <div className={s.toolbar}>
          <label htmlFor={field}>main.py</label>
          <button type="button" className={s.link} disabled={locked || code === lab.lesson.starter}
            onClick={() => {cancelRenew(); setConfirm("reset");}}>시작 코드로</button>
          <span className={s.shortcut}>Ctrl / ⌘ + Enter</span>
          {running ? <button type="button" className={s.secondary} data-testid="practice-editor-stop" onClick={stop}>실행 중지</button>
            : <button type="button" data-testid="practice-editor-run" disabled={locked || !!invalid || tooLarge}
              aria-keyshortcuts="Control+Enter Meta+Enter" onClick={run}>{comparing ? "비교 실행" : custom ? "입력 실행" : "예제 실행"}</button>}
        </div>
        <div className={s.editor}>
          <pre aria-hidden="true" ref={gutter}>{Array.from({length:count},(_,i) => i+1).join("\n")}</pre>
          <textarea id={field} aria-describedby={help} data-testid="practice-editor-code" ref={source}
            disabled={disabled} readOnly={running || renewBusy} spellCheck={false} autoComplete="off" autoCapitalize="off"
            autoCorrect="off" wrap="off" value={code}
            onChange={event => edit(event.target.value)}
            onScroll={event => {if (gutter.current) gutter.current.scrollTop = event.currentTarget.scrollTop;}}
            onKeyDown={shortcut}/>
        </div>
        <div className={s.resultsHeading}>
          <div className={s.modes} role="group" aria-label="연습 방식">
            <button type="button" data-testid="practice-editor-examples" aria-pressed={mode === "examples"} disabled={disabled || renewBusy}
              onClick={() => chooseMode("examples")}>공개 예제 {examples.length}개</button>
            <button type="button" data-testid="practice-editor-custom" aria-pressed={custom} disabled={disabled || renewBusy}
              onClick={() => chooseMode("custom")}>직접 입력</button>
            <button type="button" data-testid="practice-editor-compare" aria-pressed={comparing} disabled={disabled || renewBusy}
              onClick={() => chooseMode("compare")}>입력 비교</button>
          </div>
          {total !== undefined && total < examples.length && <button type="button" className={s.jump}
            onClick={showFailure} data-testid="practice-editor-first-failure">첫 오류 보기</button>}
          <span role="status" data-testid="practice-editor-results" data-tone={total === undefined ? undefined : total === examples.length ? "pass" : "fail"}>
            {running ? "이 브라우저에서 실행 중…" : comparing ? (!rows && message || comparisonStatus(rows))
              : output ? output.error ? "실행 오류" : "실행 완료 · 채점 안 함"
              : total !== undefined ? total + " / " + examples.length + " 통과"
              : message || (custom ? "입력값을 바꿔 보세요. 채점하지 않습니다." : "예제를 실행해 내 출력을 비교하세요.")}
          </span>
        </div>
        {comparing ? <div className={s.custom} data-testid="practice-compare">
          {(["a","b"] as const).map((side,i) => <ComparisonField key={side} side={side} examples={examples}
            field={pair[i]} bytes={pairBytes[i]} row={rows?.[i]} locked={locked} disabled={disabled}
            action={reportButton(pairInputs[i],rows?.[i])} shortcut={shortcut} showLine={showLine} onChange={value => {
              invalidate("입력을 바꿨습니다. 다시 실행하세요.");
              setPair(previous => previous.map((field, index) => i === index ? value : field));
            }}/>)}
        </div> : custom ? <div className={s.custom}>
          <div>
            <label htmlFor={inputId}>표준 입력</label>
            <textarea ref={input} id={inputId} data-testid="practice-editor-input" value={stdin} rows={3}
              aria-describedby={inputHelp} aria-invalid={tooLarge} aria-keyshortcuts="Control+Enter Meta+Enter"
              readOnly={running || renewBusy} disabled={disabled} autoComplete="off" spellCheck={false}
              autoCorrect="off" autoCapitalize="off" onKeyDown={shortcut}
              onChange={event => {setStdin(event.target.value); invalidate("입력을 바꿨습니다. 다시 실행하세요.");}}/>
            <p id={inputHelp} role={tooLarge ? "alert" : undefined}>
              {tooLarge ? "입력을 UTF-8 기준 4 KiB 이하로 줄이세요." : "줄바꿈까지 그대로 실행합니다."}
              {" "}{inputBytes.toLocaleString("ko-KR")} / 4,096 바이트
            </p>
          </div>
          <div role="region" aria-label="직접 실행 결과">
            <strong>내 출력</strong>
            {output ? <>
              <pre tabIndex={0} data-testid="practice-editor-output">{output.stdout || "출력 없음"}</pre>
              {reportButton(stdin, output)}
              {output.error && <div className={s.explanation} role="alert">
                <pre>{output.error}</pre>{errorHint(output.error)}
                {output.line && <button type="button" className={s.link} onClick={() => showLine(output.line!)}>main.py {output.line}행 보기</button>}
              </div>}
            </> : <p>‘입력 실행’ 또는 Ctrl / ⌘ + Enter로 확인하세요. {onReportRun ? "보고서에 직접 연결할 때만 코드와 입출력이 함께 저장됩니다." : "입력과 출력은 제출되지 않습니다."}</p>}
          </div>
        </div> : <ol className={s.examples} ref={results} tabIndex={0} aria-label="공개 예제 입출력">
          {examples.map((item,i) => <ExampleResult key={i} example={item} row={rows?.[i]} index={i} onLine={showLine} action={reportButton(item.input, rows?.[i])}/>)}
        </ol>}
      </div>
    </div>
    {issue && <div role="alert" className={s.error}>{issue}</div>}
    <div className={s.footer}>
      {confirm ? <>
        <p role="alert">{confirm === "save" ? "main.py만 다운로드합니다. 공식 제출은 별도로 진행하세요. 공용 PC에서는 다른 사람이 코드를 볼 수 있으니 실습 후 다운로드한 파일과 휴지통을 비우세요."
          : confirm === "reset" ? "지금 작성한 코드를 지우고 과제의 시작 코드로 바꿀까요? " +
            (auto.copy ? "자동 저장도 꺼집니다. " : "") + "이 작업은 되돌릴 수 없습니다."
          : "마지막 변경이 서버에 저장됐는지 확인되지 않았습니다. 지금 이동하면 코드는 이 탭에만 남을 수 있습니다. 저장하려면 취소하고 서버 임시본을 확인하세요."}</p>
        <div className={s.actions}>
          <button ref={cancel} type="button" className={s.secondary} onClick={dismissConfirmation}>취소</button>
          <button type="button" disabled={locked} onClick={() => {
            if (confirm === "save") save();
            else if (confirm === "close") close(true);
            else if (confirm === "preview") onUse(code);
            else {auto.stop(); edit(lab.lesson.starter); source.current?.focus();}
          }}>{confirm === "save" ? "파일 저장" : confirm === "close" ? "그대로 닫기" :
             confirm === "preview" ? "제출 전 확인으로 이동" : "시작 코드로 바꾸기"}</button>
        </div>
      </> : <>
        <div id={help}>{invalid && <strong className={s.error}>{invalid}</strong>}
          {downloadRequested ? <p role="status" data-testid="practice-save-status">다운로드 목록에서 main.py를 확인하세요. 공식 제출은 별도입니다.
            {" "}이어서 하려면 과제에서 파일을 선택하고 ‘선택한 파일로 실습’을 누르세요.</p>
            : rows && message ? <p role="status">{message}</p> : <p>연습은 성적에 반영되지 않습니다. 다음 화면에서 확인 후 제출하세요.</p>}
          {remote ? <span data-testid="practice-autosave-status" role="status" className={s.autoStatus}
            data-failed={!!auto.issue || undefined}>{auto.status}</span> :
            <span>새로고침하거나 로그아웃하면 작성한 코드가 사라집니다. 공용 PC에서는 실습을 닫은 뒤 포털에서 로그아웃하세요.</span>}
        </div>
        <div className={s.actions} data-drafts={!!remote || undefined}>
          {remote && !disabled && <PracticeDraftPanel remote={remote} code={code} invalid={invalid} auto={auto}
            locked={locked || renewOpen} onRestore={next => {onRestoreDraft?.(); edit(next);}}/>}
          <button type="button" className={s.secondary} onClick={requestSave} disabled={locked || !code}
            aria-keyshortcuts="Control+S Meta+S" title="코드 편집 중 Ctrl 또는 ⌘ + S"
            data-testid="practice-editor-save">main.py 저장</button>
          <button type="button" data-testid="practice-editor-use"
            onClick={() => auto.dirty || auto.issue ? setConfirm("preview") : onUse(code)}
            disabled={locked || !!invalid}>제출 전 확인하기</button>
        </div>
      </>}
    </div>
  </dialog>;
}
