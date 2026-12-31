"use client";

import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { StudentApiError, studentRequest } from "./client";
import { parseIdeConnection, type IdeConnection } from "./ideConnection";
import { coursePath, timeText } from "./model";
import s from "./student.module.css";

type Props = {
  course: string;
  label: string;
  student: string;
  csrf: string;
  disabled: boolean;
  canAct: () => boolean;
  onDenied: () => void;
  onStart: () => void;
  onFinish: (confirmed: boolean) => void;
};

export function StudentIdeConnection({course, label, student, csrf, disabled, canAct, onDenied, onStart, onFinish}: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const request = useRef<AbortController | null>(null);
  const [status, setStatus] = useState<IdeConnection | null>(null);
  const [failure, setFailure] = useState("");
  const [pending, setPending] = useState<"review" | "disconnect" | null>(null);

  // A review belongs only to this visit. A confirmed POST may already have
  // reached the server, so let the parent finish its mutation across a blur.
  const writing = useRef(false);
  function forget() {
    if (!writing.current) request.current?.abort();
    request.current = null;
    setStatus(null); setPending(null); setFailure("");
  }
  useEffect(() => () => {
    if (!writing.current) request.current?.abort();
    request.current = null;
  }, []);

  const expanded = Boolean(pending || failure || status);
  useLayoutEffect(() => {
    if (expanded && dialog.current && !dialog.current.open) dialog.current.showModal();
  }, [expanded]);
  useLayoutEffect(() => { if (expanded) heading.current?.focus(); }, [expanded, pending]);

  async function check(review?: string) {
    if (disabled || request.current || !canAct() || !document.hasFocus() ||
        document.visibilityState !== "visible" || (review && !dialog.current?.open)) return;
    const controller = new AbortController();
    request.current = controller;
    const action = review ? "disconnect" : "review";
    setStatus(null); setFailure(""); setPending(action);
    if (review) { writing.current = true; onStart(); }
    let confirmed = false;
    try {
      const fields: Record<string, string> = review ? {csrf, action, review, confirm:"disconnect"} : {csrf, action};
      const result = parseIdeConnection(await studentRequest(coursePath(course) + "/ide-connection", fields, controller.signal),
        course, student, !!review);
      confirmed = result.disconnected;
      if (request.current === controller) setStatus(result);
    } catch (error) {
      if (request.current !== controller) return;
      if (error instanceof StudentApiError && [401, 403].includes(error.status)) {
        dialog.current?.close(); onDenied(); return;
      }
      if (error instanceof StudentApiError && error.code === "ide_connection_changed") {
        setFailure("연결 상태가 바뀌었거나 확인 시간이 지났습니다. 해제하지 않았습니다. 현재 상태를 다시 확인하세요.");
      } else {
        setFailure(review
          ? "해제 결과를 확인하지 못했습니다. 현재 연결 상태를 다시 확인하세요."
          : "연결 상태를 확인하지 못했습니다. 잠시 후 다시 확인하세요.");
      }
    } finally {
      if (request.current === controller) { request.current = null; setPending(null); }
      if (review) { writing.current = false; onFinish(confirmed); }
    }
  }

  return <>
    <button type="button" className={s.secondary} aria-haspopup="dialog" disabled={disabled}
      onClick={() => void check()}>IDE 연결 관리</button>
    {expanded && <dialog className={s.ideReview} ref={dialog} aria-labelledby="ide-review-title" aria-describedby="ide-review-course"
      onCancel={event => {if (writing.current) event.preventDefault(); else request.current?.abort();}}
      onClose={event => {if (!event.currentTarget.open) forget();}}>
      <h2 id="ide-review-title" tabIndex={-1} ref={heading}>IDE 연결 관리</h2>
      <p id="ide-review-course"><strong>{label}</strong></p>
      <div role="status">
        {pending && <p>{pending === "review" ? "연결 상태를 확인하고 있습니다…" : "이 수업의 IDE 연결을 해제하고 있습니다…"}</p>}
        {status && !status.review && <>
          <p><strong>{status.disconnected ? "이 수업의 IDE 연결을 해제했습니다." : "해제할 IDE 연결이나 수령 코드가 없습니다."}</strong></p>
          <p>IDE에서 실습을 이어가려면 과제에서 새 수령 코드를 발급하세요.</p>
        </>}
        {status?.review && <>
          <p>다른 자리에 로그인을 남겨 두었다면 이 수업의 IDE 접근 권한을 모두 해제하세요.</p>
          <dl>
            <div><dt>유효한 IDE 로그인</dt><dd>{status.session_count}개</dd></div>
            <div><dt>승인 후 연결 대기</dt><dd>{status.approval_count}개</dd></div>
            <div><dt>미사용 수령 코드</dt><dd>{status.claim_count}개</dd></div>
          </dl>
          {status.connected_at && <p>최근 로그인 {timeText(status.connected_at)} KST</p>}
          {status.last_seen_at && <p>마지막 활동 {timeText(status.last_seen_at)} KST</p>}
          <p>현재 작업 중인 IDE도 끊기며 대기 중인 승인과 수령 코드가 취소됩니다. 필요한 작업은 먼저 저장하세요.</p>
        </>}
      </div>
      {failure && <p role="alert">{failure}</p>}
      {status && <p className={s.muted}>웹 로그인과 서버에 저장한 답안·점수는 유지됩니다. 실습실 PC에 남은 파일은 원격으로 삭제되지 않습니다.</p>}
      <div className={s.actions}>
        <button type="button" className={s.secondary} disabled={pending === "disconnect"}
          onClick={() => dialog.current?.close()}>{status?.review ? "취소" : "닫기"}</button>
        {failure && <button type="button" className={s.primary} disabled={disabled} onClick={() => void check()}>상태 다시 확인</button>}
        {status?.review && <button type="button" className={s.primary} disabled={disabled}
          onClick={() => void check(status.review!)}>이 수업의 IDE 연결 해제</button>}
      </div>
    </dialog>}
  </>;
}
