"use client";

import {useId, useLayoutEffect, useRef, useState} from "react";
import {StudentApiError} from "./client.ts";
import {timeText, type PracticeDraftInfo} from "./model.ts";
import {requestDraft, type DraftAction, type DraftScope} from "./practiceDraft.ts";
import s from "./practiceEditor.module.css";

export type DraftControls = DraftScope & {
  head: PracticeDraftInfo | null;
  onUpdate: (head:PracticeDraftInfo|null) => void;
  onDenied: () => void;
};

type Props = {
  remote:DraftControls; code:string; invalid:string; locked:boolean;
  onRestore:(code:string) => void;
  auto:ReturnType<typeof usePracticeAutosave>;
};

type Copy = {head:PracticeDraftInfo; code:string};
const conflict = "다른 창에서 임시본을 변경하거나 삭제했습니다.";
const uncertain = "서버에 저장됐는지 확인할 수 없습니다.";
const unavailable = "서버 임시본의 상태를 확인할 수 없습니다.";
const limited = "요청이 많아 임시본 처리가 지연됐습니다. 편집 중인 코드는 그대로입니다.";
const checkAgain = limited + " 잠시 후 ‘임시본 상태 확인’을 누르세요.";
const autoRetryWindow = 15_500; // Retry-After up to 15s plus the client's per-seat jitter.

function denied(reason:unknown) {
  return reason instanceof StudentApiError &&
    (reason.status === 401 || ["invalid_csrf","course_access_denied"].includes(reason.code));
}

// Only the last acknowledged write in this editor authorizes a background
// replacement. A refreshed course overview is never such an acknowledgement.
export function usePracticeAutosave(remote:DraftControls|undefined, code:string, invalid:string,
                                    disabled:boolean, pause:boolean) {
  const [copy,setCopy] = useState<Copy|null>(null);
  const [issue,setIssue] = useState("");
  const [saving,setSaving] = useState(false);
  const [panelOpen,setPanelOpen] = useState(false);
  const [retryAt,setRetryAt] = useState(0);
  const [retry,setRetry] = useState<{observed?:string}|null>(null);
  const job = useRef<AbortController|null>(null);
  const changedAt = useRef<number|null>(null);
  const current = useRef(remote);
  useLayoutEffect(() => {current.current = remote;});
  function stop(message = "") {
    job.current?.abort(); job.current = null;
    changedAt.current = null;
    setSaving(false); setCopy(null); setRetry(null); setIssue(message);
  }
  useLayoutEffect(() => {
    stop(); setPanelOpen(false); setRetryAt(0);
    const suspend = () => {
      job.current?.abort(); job.current = null;
      changedAt.current = null;
      setCopy(null); setRetry(null); setSaving(false); setPanelOpen(false);
    };
    window.addEventListener("blur",suspend);
    window.addEventListener("pagehide",suspend);
    document.addEventListener("visibilitychange",suspend);
    return () => {
      window.removeEventListener("blur",suspend);
      window.removeEventListener("pagehide",suspend);
      document.removeEventListener("visibilitychange",suspend);
      job.current?.abort(); job.current = null;
    };
  }, [disabled,remote?.student,remote?.course,remote?.assignment,remote?.revision,remote?.csrf]);

  useLayoutEffect(() => {
    if (!copy || saving || job.current || disabled) return;
    if (invalid || code === copy.code) {
      changedAt.current = null;
      if (code === copy.code) setRetry(null);
      return;
    }
    if (panelOpen || pause) return;
    // Bound the wait for continuous typing while keeping just one write in
    // flight. An edit during a request will use its returned version next.
    changedAt.current ??= Date.now();
    const delay = Math.max(0,retryAt - Date.now(),Math.min(2000,changedAt.current + 12000 - Date.now()));
    const timer = setTimeout(async () => {
      const target = current.current;
      if (!target || job.current || !document.hasFocus() || document.visibilityState !== "visible") return;
      // A refreshed course view may reveal a different tab's copy while
      // waiting. Never adopt that version for an automatic replacement.
      if (retry && target.head?.version !== retry.observed && target.head?.version !== copy.head.version) {
        stop(conflict); return;
      }
      const active = new AbortController();
      job.current = active; changedAt.current = null; setSaving(true);
      try {
        const {head} = await requestDraft(target,"save",copy.head,active.signal,code);
        if (job.current !== active) return;
        if (!head) {stop(uncertain); return;}
        setRetry(null); setCopy({head,code});
        target.onUpdate(head);
      } catch (reason) {
        if (job.current !== active) return;
        if (denied(reason)) {stop(); target.onDenied(); return;}
        if (reason instanceof StudentApiError && reason.status === 429 && reason.retryAt) {
          setRetryAt(reason.retryAt);
          // Re-enter the existing debounce with the latest valid editor text
          // and the original acknowledged version. Never retry a lost response.
          if (!retry && reason.retryAt - Date.now() <= autoRetryWindow) {
            setRetry({observed:target.head?.version});
          } else stop(limited);
          return;
        }
        stop(reason instanceof StudentApiError && reason.code === "draft_changed" ? conflict : uncertain);
      } finally {
        if (job.current === active) {job.current = null; setSaving(false);}
      }
    },delay);
    return () => clearTimeout(timer);
  }, [code,invalid,copy,disabled,panelOpen,pause,saving,retry,retryAt]);

  const status = issue ? "자동 저장 중지 · " + issue + " ‘서버 임시본’에서 확인하세요."
    : !copy ? "자동 저장 꺼짐 · ‘서버 임시본’에서 이 실습의 자동 저장을 켤 수 있습니다."
    : saving ? "자동 저장 중…"
    : invalid ? "자동 저장 대기 · 마지막 저장본은 그대로입니다."
    : retry ? "자동 저장 대기 · 요청이 많아 잠시 후 최신 코드로 한 번만 다시 시도합니다."
    : code !== copy.code ? "자동 저장 대기 중 · 아직 반영되지 않은 변경이 있습니다."
    : "자동 저장 켜짐 · " + timeText(copy.head.saved_at,"second") + " KST 저장됨";
  return {copy, saving, status, issue, stop, setPanelOpen, retryAt, setRetryAt,
    dirty:!!copy && (saving || code !== copy.code),
    start:(value:Copy) => {setCopy(value); setIssue(""); changedAt.current = null;}};
}

const prompts = {
  save:"서버에 저장한 임시본을 지금 편집 중인 코드로 바꿀까요? 이전 임시본은 복구할 수 없습니다.",
  restore:"편집 중인 코드를 서버 임시본으로 바꿀까요? 지금까지 작성한 내용은 사라집니다.",
  delete:"서버 임시본을 삭제할까요? 편집 중인 코드와 공식 제출 기록은 그대로 남습니다.",
  enable:"기존 임시본을 지금 작성한 코드로 바꾸고 자동 저장을 켤까요? 이전 임시본은 복구할 수 없습니다.",
};
const confirmLabels = {save:"덮어쓰기",restore:"임시본으로 바꾸기",delete:"임시본 삭제",enable:"덮어쓰고 자동 저장 켜기"};

export function PracticeDraftPanel({remote, code, invalid, locked, onRestore, auto}:Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const job = useRef<AbortController|null>(null);
  const cancel = useRef<HTMLButtonElement>(null);
  const heading = useId();
  const [saved,setSaved] = useState<PracticeDraftInfo|null>(null);
  const [notice,setNotice] = useState("");
  const [error,setError] = useState("");
  const [pending,setPending] = useState(false);
  const [confirm,setConfirm] = useState<keyof typeof prompts|null>(null);
  const [wait,setWait] = useState(0);

  useLayoutEffect(() => {
    if (!auto.retryAt) {setWait(0); return;}
    let timer:ReturnType<typeof setTimeout>;
    function tick() {
      const ms = auto.retryAt - Date.now();
      setWait(Math.max(0,Math.ceil(ms/1000)));
      if (ms > 0) timer = setTimeout(tick,Math.min(ms,1000));
    }
    tick();
    return () => clearTimeout(timer);
  }, [auto.retryAt]);

  // This nested dialog must also leave the browser's top layer on a seat
  // change, even before React has hidden the surrounding editor.
  useLayoutEffect(() => {
    const panel = dialog.current!;
    const close = () => {
      job.current?.abort(); job.current = null;
      if (panel.open) panel.close();
      auto.setPanelOpen(false);
    };
    window.addEventListener("blur",close);
    document.addEventListener("visibilitychange",close);
    return () => {
      window.removeEventListener("blur",close);
      document.removeEventListener("visibilitychange",close);
      close();
    };
  }, [remote.student,remote.course,remote.assignment,remote.revision,remote.csrf,locked]);
  useLayoutEffect(() => {if (confirm) cancel.current?.focus();}, [confirm]);

  function close() {
    job.current?.abort(); job.current = null;
    dialog.current?.close();
    auto.setPanelOpen(false);
  }
  async function perform(intent:DraftAction|"enable") {
    if (locked || auto.saving || job.current || !dialog.current?.open || !document.hasFocus() || document.visibilityState !== "visible") return;
    if (auto.retryAt > Date.now()) {
      setPending(false); setConfirm(null); setNotice(""); setError(checkAgain); return;
    }
    const action = intent === "enable" ? "save" : intent;
    if (action === "save" && invalid) return;
    const keepSaving = action === "save" && !!auto.copy;
    // While the panel is open the debounce is suspended. Explicit writes
    // must also be acknowledged before rearming it, even after a timeout.
    if (action !== "status") auto.stop();
    const active = new AbortController();
    job.current = active;
    setConfirm(null); setError(""); setNotice(""); setPending(true);
    try {
      const result = await requestDraft(remote, action, saved, active.signal, action === "save" ? code : undefined);
      if (job.current !== active || !dialog.current?.open || !document.hasFocus() || document.visibilityState !== "visible") return;
      setSaved(result.head);
      remote.onUpdate(result.head);
      if ((intent === "enable" || keepSaving) && result.head) {
        auto.start({head:result.head,code});
        if (intent === "enable") {close(); return;}
      }
      if (action === "status" && auto.copy && result.head?.version !== auto.copy.head.version) {
        auto.stop(conflict); setNotice(conflict + " 자동 저장을 중지했습니다."); return;
      }
      if (result.code !== undefined) onRestore(result.code);
      setNotice(action === "restore" ? "임시본을 불러왔습니다. 예제를 다시 실행하세요." :
        action === "delete" ? "서버 임시본을 삭제했습니다." :
        action === "save" ? "서버에 임시 저장했습니다. 공식 제출은 별도입니다." : "");
    } catch (reason) {
      if (job.current !== active) return;
      if (reason instanceof StudentApiError && reason.status === 429 && reason.retryAt) {
        auto.setRetryAt(reason.retryAt);
        if (auto.copy || action === "save") auto.stop(limited);
        setError(checkAgain); return;
      }
      if (auto.copy || intent === "enable") auto.stop(action === "save" ? uncertain : unavailable);
      if (reason instanceof StudentApiError) {
        if (denied(reason)) {
          auto.stop(); close(); remote.onDenied(); return;
        }
        if (reason.code === "draft_changed") {
          if (auto.copy || intent === "enable") auto.stop(conflict);
          setError("다른 창에서 임시본이 바뀌었습니다. 편집 중인 코드는 그대로입니다. 최신 저장 시각을 확인한 후 다시 선택하세요.");
          return;
        }
        if (reason.status >= 400 && reason.status < 500 && ![408,429].includes(reason.status)) {
          setError(reason.message); return;
        }
      }
      setError("서버 응답을 확인하지 못했습니다. 편집 중인 코드는 그대로입니다. 다시 저장하기 전에 임시본 상태를 확인하세요.");
    } finally {
      if (job.current === active) {job.current = null; setPending(false);}
    }
  }
  return <>
    <button type="button" className={s.secondary} data-testid="practice-draft-open" disabled={locked || auto.saving}
      aria-haspopup="dialog" onClick={() => {
        if (locked || !document.hasFocus() || document.visibilityState !== "visible") return;
        setSaved(null); dialog.current?.showModal(); auto.setPanelOpen(true); void perform("status");
      }}>서버 임시본</button>
    <dialog ref={dialog} className={s.draftDialog} aria-labelledby={heading} data-testid="practice-draft-panel"
      onCancel={event => {
        event.preventDefault(); event.stopPropagation();
        if (confirm) setConfirm(null); else close();
      }}>
      <div className={s.heading}>
        <h2 id={heading}>서버 임시본</h2>
        <button type="button" className={s.secondary} onClick={close} data-testid="practice-draft-close">닫기</button>
      </div>
      <div className={s.draftBody}>
        <p>이 과제의 <b>main.py 한 개</b>만 내 계정에 저장합니다. 직접 입력한 값과 실행 결과는 제외합니다. 임시 저장은 공식 제출과 별도이며 점수에 반영되지 않습니다.</p>
        <p>삭제하거나 수업을 보관할 때까지 서버에 남습니다. 마감이나 권한 변경 후에는 열 수 없으니 필요하면 그 전에 main.py를 개인 저장소에 저장하세요.</p>
        <div role="status" data-testid="practice-draft-status">
          {pending ? "서버에서 확인 중…" : !error && <>
            <strong>{saved ? "저장 시각 · " + timeText(saved.saved_at, "second") + " KST" : "저장된 임시본이 없습니다."}</strong>
            {notice && <p>{notice}</p>}
          </>}
        </div>
        {error && <p role="alert" className={s.error} data-testid="practice-draft-error">{error}</p>}
        {!confirm && !pending && !error && <div className={s.autoChoice}>
          <p>{auto.copy
            ? "자동 저장이 켜져 있습니다. 이 창을 닫으면 이어서 저장합니다. 임시본을 불러오거나 삭제하면 자동 저장이 꺼집니다."
            : "지금 코드를 저장하고 이후에는 입력을 멈춘 뒤 약 2초 후에 저장합니다. 실습 창을 닫거나 다른 창으로 이동하면 꺼집니다."}</p>
          {auto.copy
            ? <button type="button" className={s.secondary} data-testid="practice-autosave-disable"
                onClick={() => {auto.stop(); setNotice("자동 저장을 껐습니다. 마지막 저장본은 유지됩니다.");}}>자동 저장 끄기</button>
            : <button type="button" className={s.secondary} data-testid="practice-autosave-enable" disabled={!!invalid}
                onClick={() => saved ? setConfirm("enable") : void perform("enable")}>자동 저장 켜기</button>}
        </div>}
        {confirm && <p role="alert">{prompts[confirm]}
          {auto.copy && (confirm === "restore" || confirm === "delete") && " 자동 저장도 꺼집니다."}</p>}
        {!pending && !error && !confirm && invalid && <p>{invalid}</p>}
        {!pending && <div className={s.draftActions}>
          {error ? <button type="button" data-testid="practice-draft-refresh" disabled={wait>0} onClick={() => void perform("status")}>
            임시본 상태 확인{wait>0 && <span role="timer"> · {wait}초 후</span>}
          </button>
          : confirm ? <>
            <button type="button" className={s.secondary} ref={cancel} data-testid="practice-draft-cancel" onClick={() => setConfirm(null)}>취소</button>
            <button type="button" data-testid="practice-draft-confirm" onClick={() => void perform(confirm)}>{confirmLabels[confirm]}</button>
          </> : <>
            {saved && <>
              <button type="button" className={s.link} data-testid="practice-draft-delete" onClick={() => setConfirm("delete")}>삭제</button>
              <button type="button" className={s.secondary} data-testid="practice-draft-restore" onClick={() => setConfirm("restore")}>임시본 불러오기</button>
            </>}
            <button type="button" data-testid="practice-draft-save" disabled={!!invalid}
              onClick={() => saved ? setConfirm("save") : void perform("save")}>서버에 임시 저장</button>
          </>}
        </div>}
      </div>
    </dialog>
  </>;
}
