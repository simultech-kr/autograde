"use client";

import {useEffect, useEffectEvent, useId, useLayoutEffect, useRef, useState} from "react";
import {StudentApiError, studentRequest} from "./client.ts";
import {timeText} from "./model.ts";
import {instructions} from "./PracticeEditor.tsx";
import {
  encodedBlocks, extraBlock, newBlock, parseReport, parseSource, reportArchive, reportIssue, reportJSON, reportPath,
  type Block, type BrowserRun, type Evidence, type Report, type ReportScope, type Submission,
} from "./report.ts";
import ui from "./student.module.css";
import s from "./report.module.css";

type Props = ReportScope & {
  onWorkChange?:(pending:boolean) => void;
  onListReport?:(assignment:string | null) => void;
  from?:"course" | "scores"; courseLabel?:string; preferredSubmission?:string;
  back?:{current:(() => boolean) | null};
  title:string; csrf:string; disabled:boolean; closed:boolean; visible:boolean; remainingSeconds:number;
  run:BrowserRun | null; onDenied:() => void; onMutationStart:() => void; onMutationEnd:() => void;
};
type Action = "load" | "save" | "version" | "source" | "export";

function submissionLabel(submission:Submission) {
  const {version,received_at,score,max_score} = submission;
  return `제출 ${version} · ${timeText(received_at)} KST · ${score === null ? "공개 점수 없음" : score+(max_score === null ? "" : " / "+max_score)+"점"}`;
}

function RunDetails({run}:{run:Evidence}) {
  return <details className={s.run}>
    <summary>{run.kind === "submission" ? submissionLabel(run) : "브라우저 실행 · 서버 미검증"}</summary>
    <strong>main.py</strong><pre tabIndex={0}>{run.source}</pre>
    {run.kind === "browser" && <>
      <strong>표준 입력</strong><pre tabIndex={0}>{run.stdin || "입력 없음"}</pre>
      <strong>내 출력</strong><pre tabIndex={0}>{run.stdout || "출력 없음"}</pre>
    </>}
  </details>;
}

function Attach({run, submissions, preferredSubmission, full, busy, onLink, onAttach}:{
  preferredSubmission?:string;
  run:BrowserRun | null; submissions:Submission[]; full:boolean; busy:boolean;
  onLink:(id:string) => void; onAttach:() => void;
}) {
  const [chosen,setChosen] = useState("");
  const preferred = preferredSubmission ?? submissions[0]?.submission_id;
  // A score card may show an older web receipt while newer submissions exist.
  // Never silently switch that student to a different submission.
  const id = submissions.find(item => item.submission_id === (chosen || preferred))?.submission_id;
  return <details className={s.attach}>
    <summary data-testid="report-evidence">근거 연결</summary>
    {full ? <p>이미 4개를 연결했습니다. 다른 블록의 근거를 해제하고 시도하세요.</p> : <>
      <p>연결하면 다음 자동 저장부터 코드와 결과가 버전 기록에 남습니다. 한 블록에 한 개씩 연결하세요.</p>
      {submissions.length ? <div className={s.actions}>
        <label>공식 제출 코드와 공개 점수
          <select data-testid="report-submission" value={id || ""} onChange={event => setChosen(event.target.value)}>
            {!id && <option value="" disabled>이 제출본을 찾을 수 없습니다. 다른 버전을 선택하세요.</option>}
            {submissions.map(item => <option key={item.submission_id} value={item.submission_id}>{submissionLabel(item)}</option>)}
          </select>
        </label>
        <button type="button" className={ui.secondary} data-testid="report-link" disabled={busy || !id} onClick={() => id && onLink(id)}>제출본 연결</button>
      </div> : <p>공식 제출 후 여기에 내 제출본이 표시됩니다.</p>}
      {run ? <>
        <RunDetails run={run}/>
        <p>개인정보나 비밀번호가 코드와 입출력에 없는지 확인하세요.</p>
        <button type="button" className={ui.secondary} data-testid="report-browser" disabled={busy} onClick={onAttach}>실행 결과 연결</button>
      </> : <p>브라우저 실습에서 코드를 실행하고 ‘보고서용 결과 선택’을 누르면 해당 코드와 입출력을 연결할 수 있습니다.</p>}
    </>}
  </details>;
}

// The browser Back button belongs to the dialog while it is open. Only a
// neutral flag is stored in the history entry, never a draft or submission ID.
function pushReportEntry() {
  try {
    if (!window.history.state?.autogradeLabReport) {
      window.history.pushState({...window.history.state, autogradeLabReport:true}, "");
    }
    return window.location.href;
  } catch {return null;}
}

export function LabReport(props:Props) {
  const [origin,setOrigin] = useState<{address:string | null; submission?:string} | null>(null);
  const opener = useRef<HTMLButtonElement>(null);
  const restoreFocus = useRef(false);
  useLayoutEffect(() => {
    if (!origin && restoreFocus.current) {
      restoreFocus.current = false;
      opener.current?.focus({preventScroll:true});
    }
  },[origin]);
  return <>
    <button ref={opener} type="button" className={ui.secondary} aria-haspopup="dialog"
      data-testid={props.from === "scores" ? "score-report-open" : "report-open"}
      disabled={props.disabled || !props.visible} aria-label={props.title+" · 실습 보고서"}
      onClick={() => setOrigin({address:props.back ? pushReportEntry() : null,submission:props.preferredSubmission})}>
      실습 보고서{props.closed && " 보기"}</button>
    {origin && <ReportEditor {...props} address={origin.address} preferredSubmission={origin.submission}
      onClose={() => {restoreFocus.current = true; setOrigin(null);}}/>}
  </>;
}

function ReportEditor(props:Props & {address:string | null; onClose:() => void}) {
  const dialog = useRef<HTMLDialogElement>(null), heading = useId();
  const request = useRef<AbortController | null>(null);
  const downloads = useRef(new Map<string, ReturnType<typeof setTimeout>>());
  const focusIndex = useRef<number | null>(null);
  const [doc,setDoc] = useState<Report | null>(null);
  const [blocks,setBlocks] = useState<Block[]>([]);
  const [pending,setPending] = useState<Action | null>(null);
  const [error,setError] = useState("");
  const [conflict,setConflict] = useState(false);
  const [confirm,setConfirm] = useState<"close" | "reload" | "export" | null>(null);
  const [history,setHistory] = useState(false);
  const [prior,setPrior] = useState<Report | null>(null);
  const [preview,setPreview] = useState(false);
  // Pin the row for the whole dialog lifetime, including loading, saving,
  // visibility checks and the discard prompt. Keep the draft local.
  const {assignment,onListReport} = props;
  useLayoutEffect(() => {
    if (!onListReport) return;
    onListReport(assignment);
    return () => onListReport(null);
  }, [assignment,onListReport]);
  const dirty = Boolean(doc && reportJSON(blocks) !== reportJSON(doc.blocks));
  // A hidden editor pauses autosave but still owns unsaved work. Also keep
  // the marker while saving if an edit reverts to the old base in flight.
  const atRisk = dirty || pending === "save";
  const onWorkChange = props.onWorkChange;
  useLayoutEffect(() => {
    if (!atRisk || !onWorkChange) return;
    onWorkChange(true);
    return () => onWorkChange(false);
  }, [atRisk, onWorkChange]);
  const issue = reportIssue(blocks);
  const editable = doc?.editable && !props.closed && !props.disabled && props.visible && props.remainingSeconds > 0;
  const canSave = editable && dirty && !pending && !issue && !conflict;
  const reading = prior ?? doc;
  const shown = prior?.blocks ?? blocks;
  const required = shown.filter(b => b.required);
  const attached = shown.filter(b => b.evidence).length;
  const writing = editable && !preview && !prior && !confirm && !conflict &&
    pending !== "version" && pending !== "load" && pending !== "export";
  const selected = doc?.history.find(h => h.commit === reading?.commit);

  const dismissing = useRef(false);
  const {address,back} = props;
  const onBack = useEffectEvent(() => {
    if (dismissing.current || !dirty && pending !== "save") props.onClose();
    else {
      pushReportEntry();
      if (pending !== "save") setConfirm("close");
    }
  });
  useLayoutEffect(() => {
    if (!back || !address) return;
    back.current = () => {
      if (window.location.href !== address || window.history.state?.autogradeLabReport) return false;
      onBack();
      return true;
    };
    return () => {back.current = null;};
  }, [address,back]);

  function dismiss() {
    if (address && window.location.href === address && window.history.state?.autogradeLabReport) {
      if (!dismissing.current) {
        dismissing.current = true;
        window.history.back();
      }
    } else props.onClose();
  }
  function close() {
    if (pending === "save") return;
    if (dirty) setConfirm("close");
    else dismiss();
  }

  // One request at a time. The snapshot in this closure stays fixed while the
  // student may keep typing. A response acknowledges only that exact snapshot.
  async function perform(action:Action, value = "", blockId = "") {
    if (request.current || !props.visible || !dialog.current?.open) return;
    const nextBlocks = prior?.blocks ?? blocks;
    const controller = new AbortController(), signal = controller.signal;
    request.current = controller;
    setPending(action); setError(""); setConfirm(null);
    if (action === "save") props.onMutationStart();
    try {
      if (action === "export") {
        const archive = await reportArchive(props,props.csrf,value,signal);
        if (signal.aborted || !dialog.current?.open) return;
        const link = document.createElement("a");
        link.href = URL.createObjectURL(archive);
        link.download = "report-"+value.slice(0,8)+".zip";
        const urls = downloads.current;
        urls.set(link.href, setTimeout(() => {URL.revokeObjectURL(link.href); urls.delete(link.href);},30000));
        link.hidden = true;
        dialog.current.append(link);
        try {link.click();} finally {link.remove();}
        return;
      }
      const fields:Record<string,string> = {csrf:props.csrf, action};
      if (action === "save" && doc) {
        fields.base = doc.head; fields.template_version = String(doc.template_version);
        fields.blocks = encodedBlocks(nextBlocks);
      }
      if (action === "version") fields.commit = value;
      if (action === "source") fields.submission_id = value;
      const result = await studentRequest(reportPath(props), fields, signal);
      if (signal.aborted) return;
      if (action === "source") {
        const evidence = parseSource(result,props,value);
        setBlocks(current => current.map(b => b.id === blockId ? {...b,evidence} : b));
      } else {
        const saved = parseReport(result,props,action === "version" ? value : undefined);
        if (action === "version") {
          if (saved.head === doc?.head) setPrior(saved);
          else setConflict(true);
        } else {
          setDoc(saved);
          setBlocks(current => action === "save" && current !== blocks ? current : saved.blocks);
          setPrior(null); setConflict(false);
        }
      }
    } catch (e) {
      if (signal.aborted) return;
      if (e instanceof StudentApiError && e.status === 403 && e.code === "report_closed" && doc) {
        setDoc({...doc,editable:false});
        setError("저장 전에 마감되었습니다. 저장하지 못한 내용은 닫기 전에 복사하세요.");
      } else if (e instanceof StudentApiError && (e.status === 401 || e.status === 403)) props.onDenied();
      else if (e instanceof StudentApiError && e.status === 409 && doc) setConflict(true);
      else setError(e instanceof StudentApiError ? e.message : "보고서 응답을 확인하지 못했습니다. 다시 시도하세요.");
    } finally {
      if (request.current === controller) {request.current = null; setPending(null);}
      if (action === "save") props.onMutationEnd();
    }
  }

  const load = useEffectEvent(() => { void perform("load"); });
  const autoSave = useEffectEvent(() => {
    if (canSave && !error && !confirm && dialog.current?.open) void perform("save");
  });
  useLayoutEffect(() => {
    const node = dialog.current!;
    if (props.visible && !node.open) node.showModal();
    return () => {if (node.open) node.close();};
  }, [props.visible]);
  useEffect(() => {
    load();
    const urls = downloads.current;
    return () => {
      request.current?.abort(); request.current = null;
      for (const [url,timer] of urls) {clearTimeout(timer); URL.revokeObjectURL(url);}
      urls.clear();
    };
  }, []);
  useEffect(() => {
    if (!dirty) return;
    function warn(event:BeforeUnloadEvent) {event.preventDefault(); event.returnValue = true;}
    window.addEventListener("beforeunload",warn);
    return () => window.removeEventListener("beforeunload",warn);
  }, [dirty]);
  useEffect(() => {
    if (!canSave || error || confirm) return;
    const timer = setTimeout(() => autoSave(),1400);
    return () => clearTimeout(timer);
  }, [canSave,blocks,error,confirm]);

  useLayoutEffect(() => {
    if (focusIndex.current === null) return;
    dialog.current?.querySelectorAll("section")[focusIndex.current]?.querySelector<HTMLInputElement | HTMLTextAreaElement>("input,textarea")?.focus();
    focusIndex.current = null;
  }, [blocks]);

  function update(block:Block, changes:Partial<Block>) {
    setBlocks(items => items.map(b => b.id === block.id ? {...b,...changes} : b));
  }
  function move(index:number, direction:number) {
    focusIndex.current = index+direction;
    const items = [...blocks];
    items.splice(index+direction,0,...items.splice(index,1));
    setBlocks(items);
  }

  return <dialog ref={dialog} className={s.dialog} aria-labelledby={heading} data-testid="report-editor"
      onKeyDown={event => {
        if (event.key.toLowerCase() === "s" && (event.metaKey || event.ctrlKey)) {
          event.preventDefault();
          if (canSave && !confirm) void perform("save");
        }
      }}
      onCancel={event => {event.preventDefault(); if (confirm) setConfirm(null); else close();}}>
    <div className={s.bar}>
      <div className={s.identity}>
        <nav aria-label="보고서 위치" className={s.location} data-testid="report-location">
          <span>내 수업</span>
          <span>{props.courseLabel && props.courseLabel+" · "}{props.from === "scores" ? "내 점수" : "실습 과제"}</span>
          <span aria-current="page">실습 보고서</span>
        </nav>
        <h2 id={heading}>{doc?.title || props.title}</h2>
      </div>
      <div className={s.actions}>
        {doc && <button type="button" className={ui.secondary} disabled={!!pending || dirty || !!confirm || conflict}
          aria-pressed={history} data-testid="report-versions" onClick={() => {setHistory(!history); setPrior(null); setError("");}}>
          {history ? "기록 닫기" : "버전 기록"}
        </button>}
        {doc && !prior && <button type="button" className={ui.primary} data-testid="report-save"
          aria-keyshortcuts="Control+s Meta+s" disabled={!canSave || !!confirm} onClick={() => void perform("save")}>지금 저장</button>}
        <button type="button" className={ui.secondary} data-testid="report-close"
          disabled={pending === "save"} onClick={close}>닫기</button>
      </div>
    </div>
    {doc && <div className={s.status}>
      <span role="status" data-testid="report-saved" data-commit={doc.head}>
        {pending === "save" ? "저장 중…" : dirty ? (issue || error || conflict || !editable ? "저장되지 않은 변경" : "자동 저장 대기 중")
          : doc.head ? "Git 저장 완료 · 버전 "+doc.history[0]?.version : "작성하면 Git에 자동 저장됩니다"}
      </span>
      <span>필수 작성 {required.filter(b => b.markdown.trim()).length}/{required.length} · 근거 {attached}/4</span>
    </div>}
    {confirm ? <div className={s.warning} role="alert">
      <p>{confirm === "export" ? "기록에는 이전 버전의 코드와 입출력도 포함됩니다. 공용 PC에 남은 ZIP은 다른 사람이 볼 수 있으니 사용 후 삭제하세요."
        : "저장하지 않은 변경 내용이 사라집니다. 계속할까요?"}</p>
      <div className={s.actions}>
        <button type="button" className={ui.secondary} onClick={() => setConfirm(null)}>취소</button>
        <button type="button" className={ui.primary} onClick={() => {
          if (confirm === "close") dismiss();
          else if (confirm === "reload") void perform("load");
          else void perform("export",doc!.head);
        }}>{confirm === "close" ? "저장하지 않고 닫기" : confirm === "reload" ? "변경 버리고 다시 열기" : "ZIP 다운로드"}</button>
      </div>
    </div> : conflict ? <div className={s.warning} role="alert">
      <p>다른 창에서 보고서를 저장했거나 템플릿이 바뀌었습니다. 덮어쓰지 않도록 저장을 멈췄습니다. 필요한 내용을 먼저 복사하세요.</p>
      <button type="button" className={ui.secondary} disabled={!!pending}
        onClick={() => dirty ? setConfirm("reload") : void perform("load")}>최신 버전 다시 열기</button>
    </div> : (error || issue) && <div role="alert" className={s.warning}>
      {issue || error} {!doc && <button type="button" className={ui.secondary} disabled={!!pending} onClick={() => void perform("load")}>다시 시도</button>}
    </div>}
    <div className={s.scroll}>
      {!doc && pending && <p role="status">보고서를 불러오고 있습니다.</p>}
      {doc && <>
        <p className={s.notice}>저장한 버전과 연결한 코드·실행 결과는 담당 교수자에게 보입니다. 공식 코드 제출과 별개입니다.</p>
        {!editable && <p role="status" className={s.warning}>{props.closed ? "마감된 과제입니다." : "현재 보고서를 저장할 수 없습니다."} 읽기 전용으로 표시합니다.
          {dirty && pending !== "save" && !error && " 저장하지 못한 내용은 닫기 전에 복사하세요."}</p>}
        {props.remainingSeconds <= 120 && <p className={s.warning}>로그인이 {props.remainingSeconds}초 후 만료됩니다. 지금 저장하고 다시 로그인하세요.</p>}
        {history && <div className={s.history}>
          <div className={s.actions}>
            {doc.history.length ? <>
              <label>저장된 버전 · 최근 100개
                <select data-testid="report-history" value={reading?.commit} disabled={!!pending || dirty || conflict || !!confirm}
                  onChange={event => event.target.value === doc.head ? setPrior(null) : void perform("version",event.target.value)}>
                  {doc.history.map(h => <option key={h.commit} value={h.commit}>버전 {h.version} · {timeText(h.saved_at)} KST · {h.commit.slice(0,8)}</option>)}
                </select>
              </label>
              {!prior && <button type="button" className={ui.secondary} disabled={!!pending || dirty || !!confirm || conflict}
                data-testid="report-export" onClick={() => setConfirm("export")}>Git 기록 ZIP</button>}
            </> : <p>첫 저장 후 버전을 선택할 수 있습니다.</p>}
            {prior && editable && <button type="button" className={ui.primary} data-testid="report-restore"
              disabled={!!pending || conflict || !!confirm || doc.template_version !== prior.template_version}
              onClick={() => void perform("save")}>새 버전으로 복원</button>}
          </div>
          {prior && <p>버전 {selected?.version}을 보고 있습니다. {doc.template_version !== prior.template_version ?
            "현재 템플릿과 다른 버전은 열람만 가능합니다." : "복원해도 기존 버전은 유지됩니다."}</p>}
        </div>}
        <div className={s.heading}>
          <strong>보고서 항목 · 템플릿 {doc.template_version}</strong>
          {editable && !prior && <button type="button" className={ui.quiet} aria-pressed={preview}
            data-testid="report-preview" onClick={() => setPreview(!preview)}>{preview ? "편집으로 돌아가기" : "미리 보기"}</button>}
        </div>
        {writing && <p className={s.hint}>Markdown으로 작성하세요. # 제목 · **강조** · `코드` · 표 · 코드 블록</p>}
        {shown.map((b,i) => <section className={s.block} key={b.id} data-testid="report-block">
          <div className={s.heading}>
            <span className={s.number}>{String(i+1).padStart(2,"0")}</span>
            {extraBlock(b.id) && writing ? <input aria-label={(i+1)+"번 블록 제목"} maxLength={80}
              value={b.title} autoComplete="off" onChange={event => update(b,{title:event.target.value})}/>
              : <h3>{b.title}</h3>}
            {b.required && <span className={s.required}>{b.markdown.trim() ? "작성됨" : "필수"}</span>}
            {writing && <div className={s.controls}>
              <button type="button" data-testid="report-up" aria-label={b.title+" 위로 이동"} disabled={!i} onClick={() => move(i,-1)}>↑</button>
              <button type="button" data-testid="report-down" aria-label={b.title+" 아래로 이동"} disabled={i === blocks.length-1} onClick={() => move(i,1)}>↓</button>
              {extraBlock(b.id) && <button type="button" aria-label={b.title+" 삭제"} disabled={pending === "source"}
                onClick={() => setBlocks(items => items.filter(item => item.id !== b.id))}>삭제</button>}
            </div>}
          </div>
          {b.prompt && <p className={s.prompt}>{b.prompt}</p>}
          {writing || (conflict || dirty && !editable) && !prior ? <textarea data-testid="report-markdown" aria-label={b.title+" 본문"} value={b.markdown}
            rows={5} maxLength={8192} readOnly={!writing} placeholder="실습 과정과 관찰한 내용을 작성하세요." autoComplete="off" spellCheck={false}
            onChange={event => update(b,{markdown:event.target.value})}/>
            : <div className={s.preview}>{instructions(b.markdown)}</div>}
          {b.evidence ? <>
            <RunDetails run={b.evidence}/>
            {writing && <button type="button" className={ui.quiet} onClick={() => update(b,{evidence:null})}>연결 해제</button>}
          </> : writing && <Attach submissions={doc.submissions} preferredSubmission={props.preferredSubmission} run={props.run} full={attached >= 4} busy={!!pending}
            onLink={id => void perform("source",id,b.id)} onAttach={() => update(b,{evidence:props.run})}/>}
        </section>)}
        {writing && <button type="button" data-testid="report-add" className={ui.secondary} disabled={blocks.length >= 20}
          onClick={() => {focusIndex.current = blocks.length; setBlocks([...blocks,newBlock()]);}}>블록 추가</button>}
      </>}
    </div>
  </dialog>;
}
