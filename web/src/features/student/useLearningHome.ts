import {useEffect, useRef, useState} from "react";
import {studentRequest, StudentApiError} from "./client";
import {EnrollmentRecheck, parseBootstrap, parseLearningHome, StudentContractError,
  verifyEnrollmentRefresh, type Bootstrap, type LearningHome} from "./model";

/** Feed and pending enrollment share one visible-tab timer and one in-flight read. */
export function useLearningHome({boot, home, enabled, canRead, onEnrollment, onDenied}: {
  boot: Bootstrap | null; home: boolean; enabled: boolean; canRead: () => boolean;
  onEnrollment: (value: Bootstrap) => void; onDenied: () => void;
}) {
  const [snapshot, setSnapshot] = useState<{owner:Bootstrap; data:LearningHome} | null>(null);
  const [error, setError] = useState(""), [loading, setLoading] = useState(false), [generation, setGeneration] = useState(0);
  const callbacks = useRef({boot, enabled, home, canRead, onEnrollment, onDenied});
  callbacks.current = {boot, enabled, home, canRead, onEnrollment, onDenied};
  // A revalidated scope gets a single fresh read. Do not keep a reference to
  // its session credentials after the user logs out or changes accounts.
  const retry = useRef(new WeakSet<Bootstrap>());
  useEffect(() => {
    setSnapshot(null); setError(""); setLoading(false);
    if (!enabled || !boot?.student) return;
    const account = boot, student = boot.student;
    const keys = account.courses.filter(c => c.enrolled).map(c => c.course_key);
    const waiting = account.courses.some(c => c.status === "pending" || c.status === "suspended");
    const readFeed = home && student.verified && keys.length > 0;
    if (!readFeed && !waiting) return;
    const controller = new AbortController(), {signal} = controller;
    let pending = false;
    const current = () => !signal.aborted && document.visibilityState === "visible" && callbacks.current.enabled &&
      callbacks.current.boot === account && callbacks.current.home === home && callbacks.current.canRead();
    const editing = () => document.activeElement?.matches('input,textarea,select,[contenteditable="true"]') ||
      [...document.querySelectorAll<HTMLInputElement>('input[type="password"],input[name="token"]')].some(field => field.value);
    async function checkEnrollment(required: string[] = []) {
      const value = await studentRequest("/student/api/bootstrap", undefined, signal);
      if (!current()) return true;
      const next = parseBootstrap(value);
      verifyEnrollmentRefresh(account, next, required);
      if (editing()) return true;
      if (next.student?.verified === student.verified && JSON.stringify(next.courses) === JSON.stringify(account.courses)) return false;
      // Never promote the triggering response. Read /home from the new verified scope.
      if (required.length) retry.current.add(next);
      callbacks.current.onEnrollment(next);
      return true;
    }
    async function refresh(periodic: boolean) {
      if (pending || !current() || (periodic && editing())) return;
      pending = true;
      let checkingScope = retry.current.has(account);
      try {
        if (!readFeed) { await checkEnrollment(); return; }
        setLoading(true);
        const value = await studentRequest("/student/api/home", undefined, signal);
        if (!current()) return;
        let data: LearningHome;
        try {
          data = parseLearningHome(value, student.student_key, keys, account.courses.map(c => c.course_key));
        } catch (cause) {
          if (!(cause instanceof EnrollmentRecheck) || checkingScope) throw cause;
          checkingScope = true;
          setSnapshot(null);
          await checkEnrollment(cause.keys);
          return;
        }
        retry.current.delete(account);
        if (periodic && waiting && await checkEnrollment()) return;
        if (current()) { setSnapshot({owner:account, data}); setError(""); }
      } catch (cause) {
        if (current()) {
          setError(cause instanceof Error ? cause.message : "해야 할 실습을 불러오지 못했습니다. 다시 확인해 주세요.");
          if (checkingScope || cause instanceof StudentContractError || cause instanceof StudentApiError && [401,403].includes(cause.status)) {
            setSnapshot(null); callbacks.current.onDenied();
          }
        }
      } finally { pending = false; if (!signal.aborted) setLoading(false); }
    }
    if (readFeed) void refresh(false);
    const timer = setInterval(() => void refresh(true), 30000);
    return () => { controller.abort(); clearInterval(timer); };
  }, [boot, home, enabled, generation]);
  return {data: enabled && snapshot?.owner === boot ? snapshot.data : null, loading: enabled && loading, error: enabled ? error : "", refresh:() => setGeneration(value => value + 1)};
}
