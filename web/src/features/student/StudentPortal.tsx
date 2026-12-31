"use client";

import {assignmentLabel} from "../results/assignmentLabels.ts";
import { useCallback, useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { courseReadRetryAt, studentRequest, StudentApiError } from "./client";
import {canResumePrivate, usableClaim, ResumeBarrier, copyHandoffValue} from "./continuity";
import { parseBootstrap, parseCourse, parseClaim, coursePath, courseKey, courseMeta, timeText, scoreText, submissionState, pendingGuidance, stages, remainingSeconds, RequestVersion, StudentContractError,
  gradingNotice, enrollmentGuide,
  studentAddress, type StudentView as View, type Bootstrap, type Assignment, type CourseData, type Course, type Receipt, type Claim } from "./model";
import s from "./student.module.css";
import { courseLocationLabels } from "../../lib/courseLabel.ts";
import { PortalLink, PortalLocation } from "../../components/PortalLocation.tsx";
import { MaintenanceNotice } from "../../components/MaintenanceNotice.tsx";
import {PreviousBest, ReceiptFeedback, ScoreChange, StudentScores} from "./StudentScores.tsx";
import {SubmissionGuidance, type GuidanceActions} from "./SubmissionGuidance.tsx";
import {PendingReceipt, WebSubmissionProgress} from "./PendingReceipt.tsx";
import {StudentIdeConnection} from "./StudentIdeConnection.tsx";
import {PasswordChangeForm} from "./PasswordChangeForm.tsx";
import {assignmentOpen, remainingOpeningTime, reservationDelay, scoreRefreshSeconds, visibleCourseAssignments} from "./scoreboard.ts";
import {StudentPrivacy} from "./StudentPrivacy.tsx";
import {StudentCourseCatalog} from "./StudentCourseCatalog.tsx";
import {StudentHome} from "./StudentHome.tsx";
import {StudentMaterials} from "./StudentMaterials.tsx";
import {StudentRecords} from "./StudentRecords.tsx";
import {LabReport} from "./LabReport.tsx";
import type {BrowserRun} from "./report.ts";
import {PythonSubmission} from "./PythonSubmission.tsx";
import type {SubmittedPracticeFile} from "./PracticeLaunch.tsx";
import {parseWebReceipt, webAttempt, type WebReceipt} from "./webSubmission.ts";
import {PracticeDownload} from "./PracticeDownload.tsx";
import {SourceDownload} from "./SourceDownload.tsx";
import {clearStudentSearches, markStudentVisit, newVisitScope, rememberTask, returningTask, studentVisit, useCourseTaskFilter} from "./useStudentListHistory";
import {useLearningHome} from "./useLearningHome.ts";
import {checkStudentSeat, announceDisconnect, onDisconnect, announceSignOut, markWork, onSignOut, otherWork} from "./seat.ts";

const studentMenu = [["home", "내 수업"], ["catalog", "수강 선택"], ["account", "내 계정"], ["privacy", "정보 활용 설정"]] as const;
const courseMenu = [["course", "실습 과제"], ["materials", "학습 자료"], ["scores", "내 점수"]] as const;


const authScreens = {
  login: {title: "학생 로그인", guide: "학번과 개인 비밀번호로 로그인하세요. 처음 이용한다면 회원가입을 선택하세요."},
  register: {title: "학생 회원가입", guide: "학번과 개인 비밀번호로 가입한 뒤 수강할 수업을 선택하세요."},
  reset: {title: "회원 비밀번호 재설정", guide: "관리자에게 받은 재설정 코드로 새 비밀번호를 설정하세요."},
};
type Auth = keyof typeof authScreens;
type LoginPause = {until: number; limited: boolean; checkSession: boolean};
type LogoutTarget = {studentKey: string; csrf: string; scope?: string};
function matchesLogout(target: LogoutTarget, session: Bootstrap) {
  return session.student?.student_key === target.studentKey && session.csrf === target.csrf;
}
const errorText = (error: unknown) => error instanceof Error ? error.message : "요청을 처리하지 못했습니다. 다시 시도하세요.";

// Keep the live region outside the busy form so assistive technology hears
// both updates. Only the message changes, never the login request itself.
function LoginProgress({sending, checking}: {sending: boolean; checking: boolean}) {
  const [delayed, setDelayed] = useState(false);
  useEffect(() => {
    if (!sending) { setDelayed(false); return; }
    const timer = setTimeout(() => setDelayed(true), 3000);
    return () => clearTimeout(timer);
  }, [sending]);
  return <div role="status" aria-live="polite" aria-atomic="true">
    {sending ? delayed ? "로그인 응답을 기다리고 있습니다. 새로고침하거나 다시 입력할 필요가 없습니다." : "학번과 비밀번호를 확인하고 있습니다."
      : checking ? "비밀번호를 다시 보내지 않고 로그인 상태를 확인하고 있습니다." : null}
  </div>;
}

function ActivationForm({busy, activate}: {busy: boolean; activate: (token: string) => Promise<string | undefined>}) {
  const field = useRef<HTMLInputElement>(null);
  const [error, setError] = useState("");
  useEffect(() => { if (error) field.current?.focus(); }, [error]);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const input = field.current;
    if (busy || !input) return;
    const token = input.value;
    input.value = "";
    setError("");
    const message = await activate(token);
    if (message && field.current === input) setError(message);
  }
  return <form onSubmit={submit}>
    <label>교수자가 제공한 활성화 코드<input ref={field} name="token" autoComplete="off" maxLength={256} required
      aria-invalid={error ? true : undefined} aria-describedby={error ? "activation-code-error" : undefined}
      onChange={() => setError("")} /></label>
    {error && <p className={s.error} id="activation-code-error" role="alert">{error}</p>}
    <button disabled={busy} className={s.primary}>계정 활성화</button>
  </form>;
}

function LinkedEnrollment({course, verified, busy, hasAssignment, enroll, activate, catalog, refresh, refreshDisabled}: {
  course: Course; verified: boolean; busy: boolean; hasAssignment: boolean;
  enroll: () => void; activate: (token: string) => Promise<string | undefined>; catalog: () => void;
  refresh: () => void; refreshDisabled: boolean;
}) {
  // Only use fields from the authenticated catalog. The incoming URL is a
  // lookup key, not evidence of membership, a class name or a student ID.
  const code = course.code !== course.course_key ? course.code : "";
  const title = course.name && course.name !== course.course_key ? course.name : code || "수업명 미등록";
  const {step, label, hint} = enrollmentGuide(course, verified);
  const available = step === "apply";
  return <section className={s.panel} data-testid="linked-enrollment" aria-labelledby="linked-course-title">
    <span className={s.badge} data-tone={available ? "info" : "warning"} role="status">{label}</span>
    <h2 id="linked-course-title">{title}</h2>
    <p>{[code !== title && code, courseMeta(course)].filter(Boolean).join(" · ")}</p>
    {available ? <>
      <p>수업명과 분반이 맞는지 확인한 뒤 신청하세요. {verified ? "교수자 명단에 학번이 있으면" : "계정을 활성화하고 교수자 명단과 학번이 일치하면"} {hasAssignment ? "링크의 과제가" : "이 수업의 실습 과제가"} 열립니다.</p>
      <div className={s.actions}>
        <button className={s.primary} disabled={busy} onClick={enroll}>이 수업 수강 신청</button>
        <button className={s.quiet} disabled={busy} onClick={catalog}>다른 수업 선택</button>
      </div>
    </> : step === "activate" ? <>
      <p>{hint} IDE의 과제 수령 코드와 다릅니다.</p>
      <ActivationForm busy={busy} activate={activate} />
    </> : <>
      <p>{hint}</p>
      <button className={s.secondary} disabled={refreshDisabled} onClick={refresh}>수강 상태 다시 확인</button>
    </>}
  </section>;
}

type PendingReceiptCheck = {
  student: string; course: string; assignment: string; title: string; dueAt?: string | null;
  requestId: string; issue?: string; missing?: boolean; retryAt?: number;
};

type PracticeDraft = {
  course: string; assignment: string; revision: string; code: string; resume?: boolean;
  title: string; baseline: string; pendingRequest?: string; acceptedId?: string;
};
// One accepted copy and at most one unconfirmed replacement per exercise.
// Keep them under the same session, revision and enrollment cleanup rules.
// No file handle, name, encoded payload or confirmation survives navigation.
type FileRevision = {
  course: string; assignment: string; revision: string;
  accepted?: {code: string; submissionId: string};
  pending?: {code: string; requestId: string; fromEditor: boolean; practice: boolean};
};
const draftKeyFor = (student: string, csrf: string, course: string, assignment: string) =>
  JSON.stringify([student, csrf, course, assignment]);

function PracticeRecovery({name, code, closed, interrupted = false}: {
  name: string; code: string; closed: boolean; interrupted?: boolean;
}) {
  const [notice, setNotice] = useState("");
  const download = useRef<{url: string; timer: number} | null>(null);
  function release() {
    if (download.current) {
      window.clearTimeout(download.current.timer);
      URL.revokeObjectURL(download.current.url);
      download.current = null;
    }
  }
  useEffect(() => release, [code]);
  function save() {
    if (!document.hasFocus() || document.visibilityState !== "visible") return;
    release();
    try {
      const url = URL.createObjectURL(new Blob([code], {type:"text/x-python;charset=utf-8"}));
      download.current = {url, timer:window.setTimeout(release, 60000)};
      const link = document.createElement("a");
      link.download = "main.py";
      link.href = url;
      link.click();
      setNotice("브라우저 다운로드 목록에서 main.py를 확인하세요. 이 탭의 코드는 그대로 있습니다.");
    } catch {
      release();
      setNotice("저장하지 못했습니다. 아래 코드를 복사하거나 다운로드 설정을 확인하세요.");
    }
  }
  return <details className={s.practiceRecovery} data-testid="practice-recovery">
    <summary>{interrupted ? "연결 지연 중 작성한 코드 확인" : closed ? "마감 전 작성한 코드 확인" : "실습 설정 변경 전 작성한 코드 확인"}</summary>
    <p>{interrupted ? "이 탭에 남아 있는 코드를 복사하거나 저장하세요. 파일로 저장해도 공식 제출되지 않습니다."
      : "이전 코드가 이 탭에 남아 있습니다. 자동으로 실행하거나 제출하지 않습니다. 새로고침하거나 로그아웃하기 전에 따로 저장하세요."}</p>
    <textarea readOnly aria-label={name + (interrupted ? " · 작성한 코드" : " · 이전 코드")} value={code} rows={7} spellCheck={false}
      onFocus={event => event.currentTarget.select()} />
    <p>공용 PC에 저장한 파일은 다른 사람이 볼 수 있습니다. 실습 후 다운로드한 파일을 지우고 휴지통을 비우세요.</p>
    <button type="button" className={s.secondary} onClick={save} data-testid="practice-recovery-save">{interrupted ? "작성한 코드 main.py로 저장" : "이전 코드 main.py로 저장"}</button>
    {notice && <p role="status">{notice}</p>}
  </details>;
}

// Keep this public guidance identical for every seat. No receipt, account,
// file or pending-submission flag survives the end of a browser session.
function SubmissionHistoryHelp() {
  return <p>
    다시 제출하기 전에 본인 계정으로 로그인하고 <strong>내 수업 → 수업 열기 → 실습 과제 → 공식 제출 이력</strong>을 펼치세요.
    같은 과제의 접수 시각과 버전을 확인하세요. 방금 보낸 답안이 접수됐다면 다시 제출할 필요가 없습니다.
    서버가 재시작되면 로그인이 풀릴 수 있습니다. 수업의 <strong>내 점수</strong>에서 채점 상태를 확인하고,
    ‘채점 중단’이 보이면 교수자에게 접수번호를 알려 주세요.
  </p>;
}

export function StudentPortal() {
  const [boot, setBoot] = useState<Bootstrap | null>(null), [loading, setLoading] = useState(true), [busy, setBusy] = useState(false);
  const [loginPause, setLoginPause] = useState<LoginPause | null>(null);
  const [view, setView] = useState<View>("home"), [auth, setAuth] = useState<Auth>("login"), [selectedCourse, setSelectedCourse] = useState("");
  const [data, setData] = useState<(CourseData & {materialsVisit?: number; background?: boolean}) | null>(null), [courseLoading, setCourseLoading] = useState(false), [courseError, setCourseError] = useState<string | {missingAssignment: string; course: string}>("");
  const [issuingAssignment, setIssuingAssignment] = useState<string | null>(null);
  const [claimFailure, setClaimFailure] = useState<{assignmentId: string; requestId?: string; message: string} | null>(null);
  const [webReceipt, setWebReceipt] = useState<WebReceipt | null>(null);
  const [courseRetryAt, setCourseRetryAt] = useState<number | null>(null);
  // A visibility change revalidates the account. It must not bypass the
  // server's cooldown on the same student's result snapshot.
  const coursePause = useRef<{session:string; path:string; until:number; message:string} | null>(null);
  const [deadlineIssue, setDeadlineIssue] = useState<{assignmentId: string; title: string} | null>(null);
  // Only the lookup key can authorize a receipt check, never a repeat upload.
  const [pendingChecks, setPendingChecks] = useState<PendingReceiptCheck[]>([]);
  const [reviewRequest, setReviewRequest] = useState("");
  const lookupController = useRef<AbortController | null>(null);
  // A single receipt-only check belongs to the visible tab that sent this
  // answer. Its lifetime is shorter than the manual recovery card's.
  const automaticCheck = useRef<{requestId:string; at?:number; controller?:AbortController} | null>(null);
  const cancelAutomaticCheck = useCallback(() => {
    automaticCheck.current?.controller?.abort();
    automaticCheck.current = null;
  }, []);
  const focusCheck = useRef("");
  const [checkingId, setCheckingId] = useState("");
  const [submittingId, setSubmittingId] = useState<string | null>(null);
  const submitting = submittingId !== null;
  const claimBusy = issuingAssignment !== null || submitting || Boolean(checkingId);
  const [clockOffset, setClockOffset] = useState(0);
  const [error, setError] = useState(""), [search, setSearch] = useState(""), [selected, setSelected] = useState<Course[]>([]);
  // A membership message belongs to its bootstrap snapshot. Refreshing the
  // roster or switching users must not leave an obsolete next step visible.
  const [localNotice, setNotice] = useState<string | null>("");
  const notice = localNotice ?? boot?.message;
  const [claim, setClaim] = useState<Claim | null>(null), [now, setNow] = useState(Date.now());
  const [theme, setTheme] = useState<"light" | "dark">("light");
  const [privacy, setPrivacy] = useState<"visible" | "hidden" | "checking" | "blocked">("checking");
  const [copyStatus, setCopyStatus] = useState("");
  // null is the whole course; an empty string is an invalid explicit target.
  const [assignmentTarget, setAssignmentTarget] = useState<string | null>(null);
  const [historyEntry, setHistoryEntry] = useState(0);
  // Keep edits across the receipt → assignment round trip, never in browser
  // storage, the URL or an account-independent module variable.
  const [reportRun, setReportRun] = useState<{key: string; course: string; revision: string; run: BrowserRun} | null>(null);
  const [practiceDrafts] = useState(() => new Map<string, PracticeDraft>());
  const [fileRevisions] = useState(() => new Map<string, FileRevision>());
  // Keep the editor fast. Only the transition into/out of unsent work needs
  // to re-render the portal. Acknowledged drafts remain available for revision.
  const [, refreshDraftStatus] = useState(0);
  const unfinished = [...practiceDrafts.values()].filter(draft => draft.code !== draft.baseline);
  const [reportAtRisk, setReportAtRisk] = useState(false);
  const [listReport, setListReport] = useState<string | null>(null);
  const protectWork = unfinished.length > 0 || pendingChecks.length > 0 || reportAtRisk;
  const [reviewLogout, setReviewLogout] = useState(false);
  const [peerWork, setPeerWork] = useState<boolean | "unknown">(false);
  const hasWork = protectWork || submitting;
  useEffect(() => {
    if (hasWork) return markWork(boot?.navigation_scope);
  }, [hasWork, boot?.navigation_scope]);
  const logoutDialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (reviewLogout && logoutDialog.current && !logoutDialog.current.open) logoutDialog.current.showModal();
  }, [reviewLogout]);
  useEffect(() => {
    if (!protectWork) return;
    const warnBeforeLeaving = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = true;
    };
    window.addEventListener("beforeunload", warnBeforeLeaving);
    return () => window.removeEventListener("beforeunload", warnBeforeLeaving);
  }, [protectWork]);
  const googlePractice = useRef<{key: string; id: string; pending: boolean} | null>(null);
  const renewedPractice = useRef<{student: string; csrf: string; course: string; assignment: string} | null>(null);
  const lostRenewal = useRef<{expiresAt: number; clockOffset: number} | null>(null);
  const renewedSession = useRef<string | null>(null);
  const lastAddress = useRef("");
  const visitScope = useRef<string | undefined>(undefined);
  const reportBack = useRef<(() => boolean) | null>(null);
  const [navigationFocus, setNavigationFocus] = useState<"heading" | "return" | {assignmentId: string} | null>(null);
  const privacyRef = useRef(privacy), selectedCourseRef = useRef(selectedCourse), claimRef = useRef(claim);
  privacyRef.current = privacy; selectedCourseRef.current = selectedCourse; claimRef.current = claim;
  const resumeBarrier = useRef(new ResumeBarrier()), resumeAccount = useRef<() => void>(() => {}), claimHeading = useRef<HTMLHeadingElement>(null), privateSurface = useRef<HTMLDivElement>(null);
  const identityVersion = useRef(new RequestVersion()), courseVersion = useRef(new RequestVersion());
  const accountController = useRef<AbortController | null>(null), courseController = useRef<AbortController | null>(null);
  const claimVersion = useRef(new RequestVersion()), claimController = useRef<AbortController | null>(null), currentIdentity = useRef<string | null>(null);
  const currentSession = useRef("");
  // Never use this comparison for authorization. It survives a transient
  // denial that cleared the active editor identity, until sign-out or login.
  // undefined is a fresh document (including an intentional deep link).
  // null is a tab that has already shown a guest form.
  const tabStudent = useRef<string | null | undefined>(undefined);
  // A timed-out password login might have set the session cookie. Only use
  // this comparison for recovery, never to authenticate or resend a login.
  const unconfirmedLogin = useRef<string | null>(null);
  // Retain the original logout target only in this tab's memory. After logout
  // a queued focus check must not import a different tab's new login.
  const logout = useRef<LogoutTarget | "changed" | "signed-out" | "peer" | "ended" | null>(null);
  const actionController = useRef<AbortController | null>(null), disposed = useRef(false), heading = useRef<HTMLHeadingElement>(null);
  const loginPassword = useRef<HTMLInputElement>(null);
  const student = boot?.student, linkedCourse = boot?.courses.find(item => item.course_key === selectedCourse);
  const googleStudent = student?.login_provider === "google";
  const guestLogin = Boolean(boot && !student && auth === "login");
  const loginWait = guestLogin && loginPause ? Math.max(0, Math.ceil((loginPause.until - now) / 1000)) : 0;
  const currentCourse = student?.verified && linkedCourse?.enrolled ? linkedCourse : undefined;
  const courseInvitation = view === "course" && Boolean(selectedCourse) && assignmentTarget === null;
  const linkedEnrollment = student && !googleStudent && !currentCourse && (courseInvitation || assignmentTarget)
    ? linkedCourse : undefined;
  const enrolled = (boot?.courses || []).filter(item => item.status !== "available" || item.enrolled);
  const awaitingActivation = enrolled.some(course => enrollmentGuide(course, !!student?.verified, googleStudent).step === "activate");
  const serverNow = now + clockOffset;
  const remaining = remainingSeconds(boot?.expires_at || null, serverNow);
  // A restored material search must wait for this visit's catalog. Otherwise
  // Back launches the query once with the previous tab's data and again on refresh.
  const materialsVisit = view === "materials" ? historyEntry : undefined;
  const activeData = data?.course.course_key === selectedCourse && data.student_key === student?.student_key && currentCourse &&
    (data.assignment_scope ?? null) === assignmentTarget && (materialsVisit === undefined || data.materialsVisit === materialsVisit) ? data : null;
  const currentReceipt = view === "scores" && currentCourse && webReceipt && student?.student_key === webReceipt.student_key &&
    selectedCourse === webReceipt.course_key && assignmentTarget === webReceipt.assignment_id ? webReceipt : null;
  const isCourseView = view === "course" || view === "scores" || view === "materials";
  const targetNotFound = typeof courseError !== "string" && courseError.course === selectedCourse && courseError.missingAssignment === assignmentTarget;
  const unavailableTarget = targetNotFound || assignmentTarget === "" || Boolean(assignmentTarget && activeData && !activeData.overview.assignments.length);
  const opening = view === "course" && !courseError && assignmentTarget && activeData?.csrf === boot?.csrf
    ? activeData?.reservedOpensAt : undefined;
  const openingSnapshot = opening ? activeData?.server_time : undefined;
  // A result link (including IDE work) has no in-memory web receipt. Follow
  // its scoped latest row only then, never as a fallback for a missing ID.
  const submittedRow = view === "scores" && assignmentTarget && activeData
    ? currentReceipt ? webAttempt(activeData, currentReceipt) : activeData.overview.latest.find(row => row.assignment_id === assignmentTarget)
    : undefined;
  const courseRefreshSeconds = unavailableTarget ? 15 : scoreRefreshSeconds(
    activeData ? Math.max(serverNow, Date.parse(activeData.server_time)) : serverNow, submittedRow, currentReceipt?.received_at);
  // The receipt can arrive before the first assignment-scoped snapshot exists.
  // On a transient GET failure follow that receipt, never replay the POST.
  const recoveringReceipt = Boolean(currentReceipt && !unavailableTarget && courseError && courseRetryAt !== null);
  const retryDelayed = courseRetryAt !== null && courseRetryAt > now;
  const refreshDisabled = busy || submitting || loading || courseLoading || retryDelayed;
  const claimedAssignment = activeData?.overview.assignments.find(item => item.assignment_id === claim?.assignment_id);
  const claimedLabel = claimedAssignment && assignmentLabel(claimedAssignment);
  const claimClosed = Boolean(claim && activeData && (!claimedAssignment ||
    claimedAssignment.due_at && Date.parse(claimedAssignment.due_at) <= serverNow));
  const [taskFilter, setTaskFilter] = useCourseTaskFilter(boot?.navigation_scope,
    currentCourse && view === "course" && assignmentTarget === null ? selectedCourse : "", historyEntry);
  const assignmentFilterField = useRef<HTMLSelectElement>(null);
  const currentChecks = pendingChecks.filter(item => item.course === selectedCourse && item.student === student?.student_key);
  // Filter changes may hide the trigger on close. Return focus to the same
  // course's filter only if the report could not restore focus to its button.
  useEffect(() => {
    const filter = assignmentFilterField.current;
    if (!listReport || !filter) return;
    return () => {
      if (filter === assignmentFilterField.current && privacyRef.current === "visible" &&
          document.activeElement === document.body) filter.focus();
    };
  }, [listReport]);
  const pinnedRows = currentChecks.map(item => item.assignment);
  if (listReport) pinnedRows.push(listReport);
  const assignmentRows = activeData && view === "course" ? visibleCourseAssignments(activeData.overview, taskFilter, serverNow, submittingId, Boolean(courseError), pinnedRows) : [];
  // A transient course poll closes the editor. Offer only this session's own
  // edited text from the last matching snapshot, never a file or server fetch.
  // Keep it outside the filter so the deadline tick cannot remove the fallback.
  const interruptedDrafts = activeData && view === "course" && privacy === "visible" && remaining > 0 &&
      activeData.csrf === boot?.csrf && typeof courseError === "string" && courseError && courseRetryAt !== null
    ? activeData.overview.assignments.flatMap(task => {
      if (task.environment_package !== "python-3.12" || !task.practice_zip || !task.web_submission_revision ||
          task.opens_at && Date.parse(task.opens_at) > serverNow) return [];
      const draft = practiceDrafts.get(draftKeyFor(activeData.student_key, activeData.csrf, selectedCourse, task.assignment_id));
      return draft?.code && draft.code !== draft.baseline && draft.revision === task.web_submission_revision ? [draft] : [];
    }) : [];
  // A closing task drops out of the open filter. Keep a recovery shortcut
  // outside the count, scoped to this live course response and identity.
  const hiddenDrafts = activeData && view === "course" && taskFilter !== "all" && privacy === "visible" && !courseError
    ? activeData.overview.assignments.flatMap(task => {
      if (!task.due_at || Date.parse(task.due_at) > serverNow) return [];
      if (task.environment_package !== "python-3.12" || task.opens_at && Date.parse(task.opens_at) > serverNow) return [];
      const draft = practiceDrafts.get(draftKeyFor(activeData.student_key, activeData.csrf, selectedCourse, task.assignment_id));
      if (!draft?.code || assignmentRows.some(row => row.assignment.assignment_id === task.assignment_id)) return [];
      return [{task, code: draft.code}];
    }) : [];

  const setPrivacyMode = useCallback((next: typeof privacy) => {
    if (next !== "visible") cancelAutomaticCheck();
    privacyRef.current = next;
    // Hide before a browser snapshot. Reveal only after the checked identity's
    // render commits, so an account change cannot briefly expose the old DOM.
    if (privateSurface.current && next !== "visible") {
      setReviewLogout(false);
      // A modal can be in the browser's top layer above its hidden ancestor.
      for (const dialog of privateSurface.current.querySelectorAll<HTMLDialogElement>("dialog[open]")) dialog.close();
      privateSurface.current.hidden = true;
      privateSurface.current.inert = true;
    }
    setPrivacy(next);
  }, [cancelAutomaticCheck]);
  useEffect(() => {
    if (privateSurface.current) { privateSurface.current.hidden = privacy !== "visible"; privateSurface.current.inert = privacy !== "visible"; }
  }, [privacy, boot]);
  const discardPrivate = useCallback(() => {
    cancelAutomaticCheck();
    setReviewLogout(false);
    clearStudentSearches();
    practiceDrafts.clear();
    fileRevisions.clear();
    googlePractice.current = null;
    setReportRun(null);
    setListReport(null);
    renewedPractice.current = null;
    lostRenewal.current = null;
    renewedSession.current = null;
    lookupController.current?.abort(); focusCheck.current = ""; setCheckingId(""); setPendingChecks([]); setReviewRequest("");
    coursePause.current = null;
    setWebReceipt(null); setDeadlineIssue(null);
    courseController.current?.abort(); claimController.current?.abort(); claimVersion.current.next(); courseVersion.current.next(); setIssuingAssignment(null);
    setData(null); setClaim(null); setClaimFailure(null); setCopyStatus(""); setSelected([]); setSearch(""); setCourseError("");
  }, [cancelAutomaticCheck, practiceDrafts, fileRevisions]);
  const resetRoute = useCallback((scope?: string) => {
    visitScope.current = scope;
    setSelectedCourse(""); setAssignmentTarget(null); setNavigationFocus(null); setView("home");
    window.history.replaceState(studentVisit(scope), "", "/app/student");
    lastAddress.current = window.location.href;
  }, []);
  const endSeat = useCallback((session: string, reason: "peer" | "ended") => {
    if (disposed.current || logout.current || currentSession.current !== session) return;
    // Never bootstrap in a signed-out background tab. It would replace the
    // entry cookie under the active login form, or open the next account.
    logout.current = reason;
    tabStudent.current = null;
    setPrivacyMode("blocked");
    identityVersion.current.next(); accountController.current?.abort(); actionController.current?.abort();
    discardPrivate(); setBoot(null); currentIdentity.current = null; currentSession.current = "";
    setNotice(""); setError(""); setLoading(false); setBusy(false);
    resetRoute();
  }, [discardPrivate, resetRoute, setPrivacyMode]);
  useEffect(() => {
    if (!boot?.navigation_scope) return;
    return onSignOut(boot.navigation_scope, () => endSeat(boot.csrf, "peer"));
  }, [boot?.csrf, boot?.navigation_scope, endSeat]);
  useEffect(() => {
    if (!boot?.authenticated || !boot.navigation_scope || privacy !== "visible") return;
    const session = boot.csrf, scope = boot.navigation_scope;
    let stopped = false, request: AbortController | undefined;
    let timer: ReturnType<typeof setTimeout>;
    const current = () => !stopped && !disposed.current && !logout.current && currentSession.current === session &&
      privacyRef.current === "visible" && document.visibilityState === "visible" && document.hasFocus();
    function schedule(deferred = false) {
      if (!stopped) timer = setTimeout(check, deferred ? 1500 : 15000 + Math.floor(Math.random() * 5000));
    }
    async function check() {
      // A password change, renewal or submission owns its response. Never
      // discard a draft on a stale response or poll over a pending write.
      if (!current() || resumeBarrier.current.waiting) return schedule(true);
      const controller = new AbortController();
      request = controller;
      const deadline = setTimeout(() => controller.abort(), 10000);
      const result = await checkStudentSeat(scope, controller.signal);
      clearTimeout(deadline);
      request = undefined;
      if (stopped) return;
      if (!current() || resumeBarrier.current.waiting) return schedule(true);
      if (result === "ended") return endSeat(session, "ended");
      if (result === "unavailable") {
        setPrivacyMode("blocked");
        privateSurface.current?.querySelectorAll<HTMLInputElement>('input[type="password"],input[name="token"]')
          .forEach(input => {input.value = "";});
        return;
      }
      schedule();
    }
    schedule();
    return () => {stopped = true; clearTimeout(timer); request?.abort();};
  }, [boot?.authenticated, boot?.csrf, boot?.navigation_scope, privacy, endSeat, setPrivacyMode]);
  const forgetClaim = useCallback(() => {
    claimVersion.current.next(); claimController.current?.abort();
    setIssuingAssignment(null); setClaim(null); setClaimFailure(null); setCopyStatus("");
  }, []);
  useEffect(() => {
    if (!boot?.navigation_scope || !selectedCourse) return;
    const session = boot.csrf;
    return onDisconnect(boot.navigation_scope, selectedCourse, () => {
      if (currentSession.current === session && selectedCourseRef.current === selectedCourse) forgetClaim();
    });
  }, [boot?.navigation_scope, boot?.csrf, selectedCourse, forgetClaim]);
  function clearPrivate(keepLocation = false) {
    actionController.current?.abort(); setBusy(false); discardPrivate();
    if (!keepLocation) { setAssignmentTarget(null); setSelectedCourse(""); setNavigationFocus(null); setView("home"); }
  }
  function feedbackDenied() {
    discardPrivate();
    setBoot(null);
    currentIdentity.current = null;
    setNotice("");
    setError("로그인 또는 수강 권한 확인이 필요합니다. 다시 로그인하세요.");
    setPrivacyMode("blocked");
  }
  function route(next: View, key = "", assignment: string | null = null) {
    cancelAutomaticCheck();
    setClaimFailure(null); setWebReceipt(null); setDeadlineIssue(null);
    setReviewRequest("");
    setHistoryEntry(entry => entry + 1);
    claimVersion.current.next(); claimController.current?.abort(); setIssuingAssignment(null); setView(next); setClaim(null); setCopyStatus(""); setNotice(""); setError("");
    const target = next === "course" || next === "scores" ? assignment : null;
    setAssignmentTarget(target);
    setNavigationFocus(target !== null ? {assignmentId: target} : "heading");
    if (next === "course" || next === "scores" || next === "materials") setSelectedCourse(key);
    else { courseController.current?.abort(); courseVersion.current.next(); setData(null); setSelectedCourse(""); }
    const address = studentAddress(next, key, target);
    if (address !== window.location.pathname + window.location.search + window.location.hash) {
      if (target && (view === "home" || (view === "course" && assignmentTarget === null && key === selectedCourse))) {
        rememberTask(boot?.navigation_scope, view === "home" ? "home" : "course/" + key, key, target);
      }
      window.history.pushState(studentVisit(visitScope.current), "", address);
    }
    lastAddress.current = window.location.href;
  }
  function forgetCheck(requestId: string) {
    if (automaticCheck.current?.requestId === requestId) cancelAutomaticCheck();
    if (focusCheck.current === requestId) focusCheck.current = "";
    setReviewRequest(current => current === requestId ? "" : current);
    for (const [key, copy] of fileRevisions) {
      if (copy.pending?.requestId !== requestId) continue;
      if (copy.accepted) delete copy.pending;
      else fileRevisions.delete(key);
    }
    for (const draft of practiceDrafts.values()) {
      if (draft.pendingRequest === requestId) delete draft.pendingRequest;
    }
    setPendingChecks(items => items.filter(item => item.requestId !== requestId));
  }
  function beginSubmission(assignmentId: string, title: string, dueAt: string | null | undefined,
                           requestId: string, revision: string, preview: string, uploaded: boolean, practice: boolean) {
    if (busy || claimBusy || courseLoading || courseError || !activeData || privacyRef.current !== "visible" || resumeBarrier.current.waiting ||
        !boot?.authenticated || activeData.csrf !== boot.csrf || currentSession.current !== boot.csrf ||
        !remainingSeconds(boot.expires_at, Date.now() + clockOffset)) return false;
    // A click can land between the deadline and the next one-second tick.
    if (dueAt && Date.parse(dueAt) <= Date.now() + clockOffset) {
      setNow(Date.now());
      setDeadlineIssue({assignmentId, title});
      return false;
    }
    const existing = currentChecks.find(item => item.assignment === assignmentId);
    const key = draftKeyFor(activeData.student_key, activeData.csrf, selectedCourse, assignmentId);
    const previous = fileRevisions.get(key);
    if (existing) {
      const snapshot = previous?.pending;
      if (!existing.missing || existing.requestId !== requestId || reviewRequest !== requestId ||
          previous?.revision !== revision || snapshot?.requestId !== requestId || snapshot.code !== preview ||
          snapshot.fromEditor !== !uploaded || snapshot.practice !== practice) return false;
      // Consume the lookup even if the panel is subsequently unmounted and
      // the browser never receives a response to this retry.
      setPendingChecks(items => items.map(check => check.requestId === requestId
        ? {...check, missing:false, issue:undefined, retryAt:undefined} : check));
    } else {
      fileRevisions.set(key, {course:selectedCourse, assignment:assignmentId, revision,
        accepted:practice && previous?.revision === revision ? previous.accepted : undefined,
        pending:{code:preview, requestId, fromEditor:!uploaded, practice}});
    }
    // A student may submit a different .py while the editor contains edits.
    // Only a receipt for this exact draft can remove its navigation warning.
    const draft = practiceDrafts.get(key);
    if (draft?.revision === revision && draft.code === preview) draft.pendingRequest = requestId;
    cancelAutomaticCheck();
    if (!existing) automaticCheck.current = {requestId};
    focusCheck.current = requestId;
    if (!existing) setPendingChecks(items => [...items, {student: activeData.student_key, course: selectedCourse,
      assignment: assignmentId, title, dueAt, requestId}]);
    // Do not let an in-flight background poll remove this assignment from
    // the filtered list before the POST has delivered its receipt.
    courseController.current?.abort(); courseVersion.current.next();
    resumeBarrier.current.begin(); setSubmittingId(assignmentId); setDeadlineIssue(null);
    return true;
  }
  function submitted(receipt: WebReceipt, requestId: string) {
    const key = boot && draftKeyFor(receipt.student_key, boot.csrf, receipt.course_key, receipt.assignment_id);
    const draft = key ? practiceDrafts.get(key) : undefined;
    const copy = key ? fileRevisions.get(key) : undefined;
    if (copy?.pending?.requestId === requestId && copy.pending.practice && !copy.pending.fromEditor) {
      copy.accepted = {code:copy.pending.code, submissionId:receipt.submission_id};
    }
    if (draft?.pendingRequest === requestId) {
      draft.baseline = draft.code;
      draft.acceptedId = receipt.submission_id;
      if (key && copy?.revision === draft.revision) fileRevisions.delete(key);
    }
    forgetCheck(requestId);
    route("scores", receipt.course_key, receipt.assignment_id);
    setWebReceipt(receipt);
  }
  async function lookupReceipt(item: PendingReceiptCheck, automatic = false) {
    if (item.retryAt && Date.now() < item.retryAt) return;
    if (!boot?.authenticated || !student?.verified || student.student_key !== item.student ||
        !boot.courses.some(c => c.course_key === item.course && c.enrolled) || busy || claimBusy ||
        lookupController.current || privacyRef.current !== "visible" || resumeBarrier.current.waiting) return;
    const controller = new AbortController();
    if (automatic) {
      const check = automaticCheck.current;
      if (!check || check.requestId !== item.requestId || check.controller) return;
      check.controller = controller;
    } else cancelAutomaticCheck();
    lookupController.current = controller;
    setReviewRequest("");
    resumeBarrier.current.begin(); setCheckingId(item.requestId);
    try {
      const path = coursePath(item.course) + "/assignments/" + item.assignment + "/submissions";
      const payload = await studentRequest(path, {csrf: boot.csrf, request_id: item.requestId, action: "lookup"}, controller.signal);
      const receipt = parseWebReceipt(payload, item.student, item.course, item.assignment);
      if (!receipt.replayed) throw new StudentContractError();
      if (!controller.signal.aborted && !disposed.current) submitted(receipt, item.requestId);
    } catch (error) {
      if (controller.signal.aborted || disposed.current) return;
      if (error instanceof StudentApiError && (error.status === 401 || error.status === 403)) {
        feedbackDenied(); return;
      }
      const missing = error instanceof StudentApiError && error.status === 404 && error.code === "receipt_not_found";
      const retryAt = error instanceof StudentApiError ? error.retryAt : undefined;
      const issue = retryAt ? undefined : missing
        ? "아직 이 요청의 접수 기록을 찾지 못했습니다. 처리 중일 수 있으니 잠시 후 다시 조회하세요."
        : "접수번호를 조회하지 못했습니다. 연결을 확인한 뒤 다시 조회하세요. 계속되면 교수자에게 문의하세요.";
      setPendingChecks(items => items.map(check => check.requestId === item.requestId ? {...check, issue, missing, retryAt} : check));
    } finally {
      if (automaticCheck.current?.controller === controller) automaticCheck.current = null;
      if (lookupController.current === controller) { lookupController.current = null; setCheckingId(""); }
      finishMutation();
    }
  }
  useEffect(() => () => lookupController.current?.abort(), []);
  // Use the existing clock and the latest enrollment/visibility, never a
  // timeout closure holding an old session or the submitted source.
  useEffect(() => {
    const check = automaticCheck.current;
    if (!check?.at) return;
    const item = currentChecks.find(row => row.requestId === check.requestId);
    if (!item || view !== "course" || !activeData || (assignmentTarget !== null && assignmentTarget !== item.assignment) ||
        !boot?.authenticated || activeData.csrf !== boot.csrf || currentSession.current !== boot.csrf ||
        !remainingSeconds(boot.expires_at, Date.now() + clockOffset) || reviewLogout || logout.current ||
        privacyRef.current !== "visible" || document.visibilityState !== "visible" || !document.hasFocus()) {
      cancelAutomaticCheck();
      return;
    }
    if (check.controller || now < check.at) return;
    // Don't jump to scores after a suspended computer wakes up or while
    // the student has moved on to another task. Manual lookup stays available.
    if (now - check.at > 5000 || busy || claimBusy || loading || listReport || courseError ||
        lookupController.current || resumeBarrier.current.waiting) {
      cancelAutomaticCheck();
      return;
    }
    void lookupReceipt(item, true);
  });
  const applyBootstrap = useCallback((next: Bootstrap) => {
    const at = next.server_time ? Date.parse(next.server_time) : Date.now();
    // A suspended tab may not receive the normal one-second expiry tick.
    // A lost renewal response never authorizes a session or extends its clock.
    const lost = lostRenewal.current;
    lostRenewal.current = null;
    const expired = lost && Math.max(Date.now() + lost.clockOffset, next.server_time ? at : 0) >= lost.expiresAt;
    const sessionContext = next.authenticated ? next.csrf : "";
    const previous = visitScope.current;
    const scope = next.authenticated
      ? next.navigation_scope ?? (sessionContext === currentSession.current && previous || newVisitScope())
      : undefined;
    const stored = window.history.state?.autogradeStudentScope;
    // A fresh link has no marker. A restored tab does. A live same-student
    // renewal may keep its current page, but not prior history entries.
    const continuing = next.student && currentIdentity.current === next.student.student_key && stored === previous;
    if (stored !== undefined && stored !== scope && !continuing) {
      resetRoute(scope);
    } else if (scope) markStudentVisit(scope);
    visitScope.current = scope;
    unconfirmedLogin.current = null;
    if (expired || !canResumePrivate(currentIdentity.current, next, selectedCourseRef.current, at)
        || currentSession.current && currentSession.current !== sessionContext) {
      discardPrivate();
    } else {
      // Reopen only the originating editor, never a different student's work.
      // The student still has to confirm the renewal. No code or session secret
      // is exchanged with the Google tab.
      if (googlePractice.current?.pending) {
        const draft = practiceDrafts.get(googlePractice.current.key);
        if (draft && draft.course === selectedCourseRef.current) draft.resume = true;
        googlePractice.current.pending = false;
      }
      // A different course may have been withdrawn while this one was open.
      setReportRun(old => old && next.courses.some(row => row.enrolled && row.course_key === old.course) ? old : null);
      for (const [key, draft] of practiceDrafts) {
        if (!next.courses.some(row => row.enrolled && row.course_key === draft.course)) practiceDrafts.delete(key);
      }
      for (const [key, copy] of fileRevisions) {
        if (!next.courses.some(row => row.enrolled && row.course_key === copy.course)) fileRevisions.delete(key);
      }
    }
    currentSession.current = sessionContext;
    if (next.authenticated) setLoginPause(null);
    setPendingChecks(items => items.filter(item => next.student?.verified && item.student === next.student.student_key &&
      next.courses.some(course => course.course_key === item.course && course.enrolled)));
    currentIdentity.current = next.student?.student_key || null;
    tabStudent.current = currentIdentity.current;
    setClockOffset(next.server_time ? Date.parse(next.server_time) - Date.now() : 0);
    setNow(Date.now()); setBoot(next);
  }, [discardPrivate, practiceDrafts, fileRevisions, resetRoute]);
  const refreshAccount = useCallback(async (checkLogin = false) => {
    // Every caller, including navigation buttons, must wait for a submitted POST.
    if (resumeBarrier.current.waiting) { resumeBarrier.current.request(); return; }
    const version = identityVersion.current.next(); accountController.current?.abort(); const controller = new AbortController(); accountController.current = controller;
    if (checkLogin) {
      if (loginPassword.current) loginPassword.current.value = "";
      setLoginPause(null);
      setNotice("");
    }
    setLoading(true); setError("");
    try {
      const next = parseBootstrap(await studentRequest("/student/api/bootstrap", undefined, controller.signal));
      if (!disposed.current && identityVersion.current.current(version)) {
        // BroadcastChannel can be disabled or a suspended tab can miss it.
        // A passive refresh must never open another student's course here.
        const expected = tabStudent.current ?? unconfirmedLogin.current;
        // A login from another tab can carry the same student number. Only
        // explicit in-app renewal may switch this document to its new scope.
        if (!logout.current && tabStudent.current && next.student?.student_key === expected &&
            currentSession.current && next.navigation_scope && visitScope.current !== next.navigation_scope) {
          endSeat(currentSession.current, "ended");
          return;
        }
        if (!logout.current && tabStudent.current !== undefined && next.student && next.student.student_key !== expected) {
          logout.current = "changed";
          tabStudent.current = null; unconfirmedLogin.current = null;
          discardPrivate(); setBoot(null); currentIdentity.current = null; currentSession.current = "";
          setNotice(""); setBusy(false); setPrivacyMode("blocked");
          resetRoute();
          return;
        }
        if (!logout.current && tabStudent.current && !next.authenticated) logout.current = "signed-out";
        if (logout.current && next.authenticated) {
          if (typeof logout.current === "string" || !matchesLogout(logout.current, next)) {
            logout.current = "changed";
            setBoot(null); setNotice("");
            resetRoute();
          }
          setPrivacyMode("blocked"); return;
        }
        if (logout.current) {
          if (typeof logout.current === "object") announceSignOut(logout.current.scope);
          logout.current = "signed-out";
        }
        applyBootstrap(next);
        if (checkLogin && !next.authenticated) setNotice("로그인이 확인되지 않았습니다. 학번을 확인하고 비밀번호를 다시 입력하세요.");
        setPrivacyMode(document.visibilityState === "visible" && document.hasFocus() ? "visible" : "hidden");
      }
    } catch (error) { if (!controller.signal.aborted && !disposed.current && identityVersion.current.current(version)) { setError(errorText(error)); setPrivacyMode("blocked"); if (error instanceof StudentApiError && [401, 403].includes(error.status)) { discardPrivate(); setBoot(null); currentIdentity.current = null; } } }
    finally { if (!disposed.current && identityVersion.current.current(version)) setLoading(false); }
  }, [applyBootstrap, discardPrivate, endSeat, resetRoute, setPrivacyMode]);
  resumeAccount.current = () => {
    if (logout.current === "peer" || logout.current === "ended") { setPrivacyMode("blocked"); return; }
    if (document.visibilityState !== "visible") return;
    setPrivacyMode("checking");
    if (resumeBarrier.current.request()) void refreshAccount();
  };
  const home = useLearningHome({boot, home:view === "home",
    enabled:(view === "home" || view === "catalog" || Boolean(linkedEnrollment)) &&
      privacy === "visible" && !busy && !loading && !claimBusy && !reviewLogout,
    canRead:() => !disposed.current && !logout.current && !actionController.current && !resumeBarrier.current.waiting &&
      privacyRef.current === "visible" && currentSession.current === boot?.csrf,
    onEnrollment:next => {
      const known = new Set(enrolled.filter(c => c.enrolled).map(c => c.course_key));
      const opened = next.courses.filter(c => c.enrolled && !known.has(c.course_key));
      applyBootstrap(next);
      if (opened.length) {
        const labels = courseLocationLabels(next.courses);
        const first = labels.get(opened[0].course_key) || opened[0].name || opened[0].code;
        setNotice(`${first}${opened.length > 1 ? " 외 " + (opened.length - 1) + "개 수업" : ""} 수강이 확인되었습니다. 이제 수업을 열 수 있습니다.`);
      }
    },
    onDenied:() => { discardPrivate(); setError("실습 정보를 확인할 수 없습니다. 로그인 상태를 다시 확인해 주세요."); setPrivacyMode("blocked"); }});
  function finishMutation() {
    if (resumeBarrier.current.finish() && !disposed.current && document.visibilityState === "visible") void refreshAccount();
  }
  useEffect(() => {
    disposed.current = false;
    setTheme(matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
    function readRoute(event?: PopStateEvent) {
      // Check ownership before restoring a report, fragment or deep link.
      // Do not push a new entry, which would trap Back or erase Forward.
      if (event) {
        const stored = event.state?.autogradeStudentScope ?? window.history.state?.autogradeStudentScope;
        if (stored !== undefined && stored !== visitScope.current) {
          resetRoute(visitScope.current);
          setNotice("이전 로그인에서 열었던 화면입니다. 내 수업에서 다시 선택하세요.");
          event = undefined;
        } else if (visitScope.current) {
          // Browser-created in-page anchors may not copy history.state.
          markStudentVisit(visitScope.current);
        }
      }
      // Dismiss the in-page editor without resetting the selected score,
      // expanded feedback, course filters or the submission being polled.
      if (event && reportBack.current?.()) return;
      const oldAddress = lastAddress.current;
      if (event?.state?.autogradeLabReport && oldAddress === window.location.href) return;
      lastAddress.current = window.location.href;
      if (oldAddress && oldAddress !== lastAddress.current && oldAddress.split("#")[0] === lastAddress.current.split("#")[0]) return;
      cancelAutomaticCheck();
      setClaimFailure(null); setWebReceipt(null); setDeadlineIssue(null);
      setHistoryEntry(entry => entry + 1);
      setReviewRequest("");
      const params = new URLSearchParams(window.location.search), key = params.get("course_key");
      const assignment = params.get("assignment") || "";
      const requestedView = params.get("view");
      // An incomplete or conflicting link must not load the dashboard, materials
      // or the whole course. A student can explicitly choose a missing section.
      const hasTarget = params.has("assignment");
      const validTarget = params.getAll("assignment").length === 1 && /^[A-Za-z0-9_-]{1,256}$/.test(assignment)
        && params.getAll("view").length <= 1 && (requestedView === null || requestedView === "course" || requestedView === "scores");
      setAssignmentTarget(hasTarget ? validTarget ? assignment : "" : null);
      setNavigationFocus(hasTarget ? {assignmentId: validTarget ? assignment : ""} : event?.state?.autogradeStudentReturn ? "return" : null);
      claimController.current?.abort(); claimVersion.current.next(); setIssuingAssignment(null); setClaim(null);
      if (params.has("course_key") || hasTarget) {
        try { setSelectedCourse(key && params.getAll("course_key").length === 1 ? courseKey(key) : ""); }
        catch { setSelectedCourse(""); }
        setView(requestedView === "scores" ? "scores" : !hasTarget && requestedView === "materials" ? "materials" : "course");
      } else {
        setSelectedCourse("");
        const requested = params.get("view") || "";
        setView(["catalog", "account", "course", "scores", "materials", "privacy"].includes(requested) ? requested as View : "home");
      }
    }
    function shield() {
      setPrivacyMode("hidden");
      document.querySelectorAll<HTMLInputElement>('input[type="password"],input[name="token"]').forEach(input => { input.value = ""; });
    }
    function revalidate() { if (document.visibilityState === "hidden") shield(); else resumeAccount.current(); }
    function restored(event: PageTransitionEvent) { if (event.persisted) revalidate(); }
    readRoute(); window.addEventListener("popstate", readRoute); window.addEventListener("blur", shield); window.addEventListener("pagehide", shield); window.addEventListener("focus", revalidate); window.addEventListener("pageshow", restored); document.addEventListener("visibilitychange", revalidate); void refreshAccount();
    return () => { disposed.current = true; identityVersion.current.next(); courseVersion.current.next(); accountController.current?.abort(); courseController.current?.abort(); actionController.current?.abort(); claimController.current?.abort(); claimVersion.current.next(); window.removeEventListener("popstate", readRoute); window.removeEventListener("blur", shield); window.removeEventListener("pagehide", shield); window.removeEventListener("focus", revalidate); window.removeEventListener("pageshow", restored); document.removeEventListener("visibilitychange", revalidate); };
  }, [cancelAutomaticCheck, refreshAccount, resetRoute, setPrivacyMode]);
  useEffect(() => { const timer = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(timer); }, []);
  useEffect(() => {
    if (boot?.authenticated && remaining === 0) {
      clearPrivate(true); setBoot(null); setNotice("로그인 시간이 끝났습니다. 비밀번호와 수령 코드는 지웠습니다. 이미 접수된 답안은 서버에 남습니다. 다시 로그인한 뒤 수업의 ‘내 점수’에서 확인하세요."); void refreshAccount();
    }
  }, [boot?.authenticated, remaining, refreshAccount]); // Expiry never silently renews authentication.
  useEffect(() => {
    if (!claim || !claimClosed && remainingSeconds(claim.expires_at, serverNow) > 0) return;
    setClaim(null);
    setCopyStatus("");
    setNotice(claimClosed ? "현재 이 과제를 수령할 수 없어 이전 코드를 지웠습니다." : "수령 코드가 만료되었습니다. 과제에서 새 코드를 발급하세요.");
  }, [claim, claimClosed, serverNow]);
  useEffect(() => {
    // Keep the opaque lookup ID after the deadline, never the retry snapshot.
    // Do not tear down a POST while the server decides if it arrived in time.
    if (!boot || submitting) return;
    for (const check of pendingChecks) {
      if (!check.dueAt || Date.parse(check.dueAt) > serverNow) continue;
      const key = draftKeyFor(check.student, boot.csrf, check.course, check.assignment);
      if (fileRevisions.get(key)?.pending?.requestId === check.requestId) fileRevisions.delete(key);
    }
  }, [pendingChecks, boot, submitting, serverNow, fileRevisions]);
  const refreshCourse = useCallback(async (background = false) => {
    if (assignmentTarget === "" || !currentCourse || !boot?.authenticated) {
      setCourseLoading(false);
      return;
    }
    // An automatic tick must not cancel a slow read still within its 20s retry budget.
    if (background && (actionController.current || (courseController.current && !courseController.current.signal.aborted))) return;
    const path = coursePath(selectedCourse) + (assignmentTarget ? "/assignments/" + encodeURIComponent(assignmentTarget) : "");
    const pause = coursePause.current;
    if (pause && pause.session === boot.csrf && pause.path === path && Date.now() < pause.until) {
      setCourseRetryAt(pause.until); setCourseError(pause.message); setCourseLoading(false);
      return;
    }
    const version = courseVersion.current.next(); courseController.current?.abort(); const controller = new AbortController(); courseController.current = controller;
    if (!background) setCourseLoading(true);
    try {
      const next = parseCourse(await studentRequest(path, undefined, controller.signal), selectedCourse, boot.student!.student_key, assignmentTarget);
      if (!disposed.current && courseVersion.current.current(version)) {
        // A login in another tab may have replaced this tab's cookie even
        // when both logins have the same student number.
        if (!next.csrf || next.csrf !== boot.csrf) throw new StudentContractError();
        for (const [key, copy] of fileRevisions) {
          if (copy.course !== selectedCourse || assignmentTarget && assignmentTarget !== copy.assignment) continue;
          const task = next.overview.assignments.find(row => row.assignment_id === copy.assignment);
          if (!task && !assignmentTarget && next.overview.assignments_truncated) continue;
          if (!task || Boolean(task.practice_zip) !== (copy.pending?.practice ?? true) ||
              task.web_submission_revision !== copy.revision || !assignmentOpen(task, Date.parse(next.server_time))) {
            fileRevisions.delete(key);
          }
        }
        const pending = renewedPractice.current;
        if (pending) {
          renewedPractice.current = null;
          const task = next.overview.assignments.find(row => row.assignment_id === pending.assignment);
          const at = Date.parse(next.server_time);
          if (pending.csrf === boot.csrf && pending.csrf === next.csrf && pending.student === next.student_key &&
              pending.course === selectedCourse && task?.environment_package === "python-3.12" &&
              (!task.opens_at || at >= Date.parse(task.opens_at)) && remainingSeconds(boot.expires_at, at) > 0) {
            const draft = practiceDrafts.get(draftKeyFor(pending.student, next.csrf, selectedCourse, task.assignment_id));
            if (task.due_at && at >= Date.parse(task.due_at) && draft?.code) {
              setNotice("로그인 연장 중 제출이 마감되었습니다. ‘마감 전 작성한 코드 확인’에서 이 탭의 코드를 복사할 수 있습니다.");
            } else if (draft && task.practice_zip && task.web_submission_revision === draft.revision && assignmentOpen(task, at)) {
              draft.resume = true;
              setNotice("로그인을 연장했습니다. 이 탭에서 작성한 코드를 이어서 실습하세요.");
            } else if (draft?.code) {
              setNotice("실습 설정이 변경되었습니다. ‘실습 설정 변경 전 작성한 코드 확인’에서 코드를 복사한 뒤 새 설정을 확인하세요.");
            } else {
              setNotice("과제 설정이 달라져 이전 코드를 불러오지 않았습니다. 현재 과제를 확인하세요.");
            }
          } else {
            setNotice("과제 설정이나 수강 상태가 달라져 이전 코드를 불러오지 않았습니다. 현재 과제를 확인하세요.");
          }
        }
        setData({...next, materialsVisit, background}); setCourseError(""); setCourseRetryAt(null);
      }
    } catch (error) {
      if (!controller.signal.aborted && !disposed.current && courseVersion.current.current(version)) {
        const retryAt = courseReadRetryAt(error);
        setCourseRetryAt(retryAt);
        if (assignmentTarget && error instanceof StudentApiError && error.status === 404) {
          fileRevisions.delete(draftKeyFor(boot.student!.student_key, boot.csrf, selectedCourse, assignmentTarget));
          setData(null); setClaim(null); setClaimFailure(null); setCopyStatus("");
          setCourseError({course: selectedCourse, missingAssignment: assignmentTarget});
          return;
        }
        const message = error instanceof StudentApiError && error.code === "temporarily_unavailable"
          ? "서버 응답이 지연되어 최신 상태를 확인하지 못했습니다." : errorText(error);
        if (retryAt && retryAt > Date.now())
          coursePause.current = {session:boot.csrf, path, until:retryAt, message};
        setCourseError(message);
        if (error instanceof StudentContractError || error instanceof StudentApiError && [401, 403, 404].includes(error.status)) { discardPrivate(); setBoot(null); currentIdentity.current = null; setError(errorText(error)); setPrivacyMode("blocked"); }
      }
    } finally {
      if (courseController.current === controller) courseController.current = null;
      if (!disposed.current && courseVersion.current.current(version)) setCourseLoading(false);
    }
  }, [boot, currentCourse, selectedCourse, assignmentTarget, materialsVisit, discardPrivate, setPrivacyMode, practiceDrafts, fileRevisions]);
  function refreshStatus() {
    // A slow score read can still be observing Retry-After. A manual check
    // joins that read instead of cancelling it and starting a new retry budget.
    // Mutations and navigation still get their own fresh snapshot.
    const active = courseController.current;
    if (active && !active.signal.aborted) setCourseLoading(true);
    else void refreshCourse();
  }
  const guidanceActions: GuidanceActions = {
    onDenied:feedbackDenied,
    onMutationStart: () => {
      if (busy || submitting || courseError || privacyRef.current !== "visible" || resumeBarrier.current.waiting) return false;
      resumeBarrier.current.begin();
      return true;
    },
    onMutationEnd:finishMutation,
    onGuidanceChange: message => {
      if (privacyRef.current !== "visible") return;
      setNotice(message);
      void refreshCourse();
    },
  };
  useEffect(() => {
    setCourseError(""); setCourseRetryAt(null);
    if (isCourseView) void refreshCourse();
    return () => { courseVersion.current.next(); courseController.current?.abort(); };
  }, [view, selectedCourse, refreshCourse]);
  useEffect(() => {
    if (!isCourseView || (!activeData && !recoveringReceipt) || submitting || (courseError && courseRetryAt === null)) return;
    // Shorten the existing poll for the last interval. A hidden tab, an
    // in-flight request or a Retry-After must never trigger a second read.
    const delay = opening && openingSnapshot ? reservationDelay(opening, openingSnapshot) : courseRefreshSeconds * 1000;
    const timer = setInterval(() => {
      if (document.visibilityState === "visible" && privacyRef.current === "visible" && !busy &&
          (!courseRetryAt || Date.now() >= courseRetryAt)) void refreshCourse(true);
    }, delay);
    return () => clearInterval(timer);
  }, [view, Boolean(activeData), busy, submitting, refreshCourse, courseRefreshSeconds, recoveringReceipt, courseError, courseRetryAt, opening, openingSnapshot]);
  useEffect(() => {
    if (!navigationFocus || privacy !== "visible") return;
    if (navigationFocus === "heading") {
      heading.current?.focus();
    } else if (navigationFocus === "return") {
      const task = returningTask(boot?.navigation_scope, view === "home" ? "home" : "course/" + selectedCourse);
      if (task && (view === "home" || view === "course")) {
        if (view === "home" ? !home.data && !home.error : !activeData && !courseError) return;
        const cards = privateSurface.current?.querySelectorAll<HTMLElement>(view === "home" ? "[data-task-assignment]" : "[data-assignment]");
        const item = Array.from(cards ?? []).find(node => view === "home"
          ? node.dataset.taskCourse === task.course && node.dataset.taskAssignment === task.assignment
          : node.dataset.assignment === task.assignment);
        if (item) {
          let current = true;
          requestAnimationFrame(() => {
            if (!current || privacyRef.current !== "visible" || !item.isConnected) return;
            if (view === "course") item.tabIndex = -1;
            item.focus({preventScroll: true});
            const target = view === "home" ? item.closest("li") ?? item : item;
            target.scrollIntoView?.({block: "nearest"});
            setNavigationFocus(null);
          });
          return () => { current = false; };
        }
        heading.current?.focus();
      }
    } else {
      if (unavailableTarget) {
        const message = privateSurface.current?.querySelector<HTMLElement>("[data-unavailable-assignment]");
        if (!message) return;
        message.focus();
        setNavigationFocus(null);
        return;
      }
      const received = privateSurface.current?.querySelector<HTMLElement>("[data-web-receipt]");
      if (received) { received.focus(); setNavigationFocus(null); return; }
      if (!activeData) return;
      const attribute = view === "scores" ? "data-score-assignment" : "data-assignment";
      const cards = privateSurface.current?.querySelectorAll<HTMLElement>(`[${attribute}]`);
      const card = Array.from(cards ?? []).find(node => node.getAttribute(attribute) === navigationFocus.assignmentId);
      if (card) {
        const entry = activeData.overview.history.find(item => item.assignment_id === navigationFocus.assignmentId &&
          window.location.hash === `#history-${item.submission_id}`);
        const history = entry ? document.getElementById(`history-${entry.submission_id}`) as HTMLDetailsElement | null : null;
        // History traversal can restore the browser's scroll position after
        // popstate. Place the requested card once the new DOM is painted.
        let current = true;
        requestAnimationFrame(() => {
          if (!current || privacyRef.current !== "visible" || !card.isConnected) return;
          const destination = history?.querySelector("summary") ?? card;
          if (history) {
            const group = history.parentElement?.closest("details");
            if (group) group.open = true;
            history.open = true;
          } else {
            card.tabIndex = -1;
          }
          destination.focus({preventScroll: true});
          destination.scrollIntoView?.({block: "start"});
          setNavigationFocus(null);
        });
        return () => { current = false; };
      } else {
        heading.current?.focus();
      }
    }
    setNavigationFocus(null);
  }, [navigationFocus, activeData, view, privacy, unavailableTarget, student?.student_key, boot?.navigation_scope, selectedCourse, home.data, home.error, courseError]);
  async function renewPractice(assignment: string, revision: string, password: string, code: string) {
    const studentKey = boot?.student?.student_key;
    const now = Date.now() + clockOffset;
    if (!boot?.authenticated || !studentKey || !activeData || (googleStudent ? !boot.google_login_enabled : !password) || !selectedCourse ||
        activeData.csrf !== boot.csrf || !canResumePrivate(studentKey, boot, selectedCourse, now) ||
        privacyRef.current !== "visible" || !document.hasFocus() || document.visibilityState !== "visible" ||
        busy || claimBusy || courseError || actionController.current || resumeBarrier.current.waiting) {
      return "로그인 상태를 확인하고 다시 시도하세요.";
    }
    const googleAttempt = googlePractice.current;
    if (googleStudent && googleAttempt?.key !== draftKeyFor(studentKey, boot.csrf, selectedCourse, assignment)) {
      return "이 실습 탭에서 Google 계정 확인을 시작하세요.";
    }
    const controller = new AbortController(), version = identityVersion.current.next();
    const current = () => !disposed.current && !controller.signal.aborted &&
      identityVersion.current.current(version) && currentIdentity.current === studentKey;
    accountController.current?.abort();
    courseController.current?.abort(); courseVersion.current.next();
    actionController.current = controller;
    resumeBarrier.current.begin();
    // Sent only in the POST, never in a URL. If the response body is
    // interrupted after Set-Cookie, a fresh bootstrap can identify precisely
    // this renewal, even if a different tab logged in as the same student.
    const receipt = googleStudent
      ? Array.from(crypto.getRandomValues(new Uint8Array(16)), byte => byte.toString(16).padStart(2,"0")).join("") : "";
    const resume = (next: Bootstrap) => {
      if (!current()) return null;
      const at = next.server_time ? Date.parse(next.server_time) : Date.now() + clockOffset;
      if (!next.csrf || next.csrf === boot.csrf || next.student?.login_provider !== boot.student?.login_provider ||
          (googleStudent && next.renewal_receipt !== receipt) ||
          selectedCourseRef.current !== selectedCourse || !canResumePrivate(studentKey, next, selectedCourse, at)) {
        feedbackDenied();
        return null;
      }
      // Only a successful, explicit renewal may carry work across
      // sessions. The new course projection must still authorize each editor.
      const retained = (course: string) => [boot, next].every(session =>
        session.courses.some(row => row.enrolled && row.course_key === course));
      const key = draftKeyFor(studentKey, boot.csrf, selectedCourse, assignment);
      // An untouched starter may be renewed before onDraft has fired.
      if (practiceDrafts.get(key)?.revision !== revision) {
        practiceDrafts.set(key, {course:selectedCourse, assignment, revision, code, baseline:code, title:""});
      }
      const drafts = [...practiceDrafts].filter(([key, draft]) => retained(draft.course) &&
        key === draftKeyFor(studentKey, boot.csrf, draft.course, draft.assignment));
      const checks = pendingChecks.filter(item => item.student === studentKey && retained(item.course));
      applyBootstrap(next);
      // No old grants, uploaded files, confirmations, claims or auto-resume
      // flags. A pending request ID supports an explicit lookup only.
      for (const [, draft] of drafts) {
        practiceDrafts.set(draftKeyFor(studentKey, next.csrf, draft.course, draft.assignment),
          {...draft, resume:false});
      }
      setPendingChecks(checks);
      renewedPractice.current = {student: studentKey, csrf: next.csrf, course: selectedCourse, assignment};
      renewedSession.current = next.csrf;
      return null;
    };
    try {
      // Do not replay credentials or send editor contents. A new login rotates
      // both the cookie and CSRF, so discard the entire old session as usual.
      const next = parseBootstrap(await (googleStudent
        ? studentRequest("/student/api/renew-google", {csrf: boot.csrf, request_id: googleAttempt!.id, receipt}, controller.signal)
        : studentRequest("/student/api/login", {student_key: studentKey, password, csrf: boot.csrf}, controller.signal)));
      return resume(next);
    } catch (error) {
      if (!current()) return null;
      // A bad password and a replaced session can both yield 403. Redisplay
      // the draft only if the original browser session is still valid.
      try {
        const next = parseBootstrap(await studentRequest("/student/api/bootstrap", undefined, controller.signal));
        if (!current()) return null;
        if (googleStudent && next.renewal_receipt === receipt && next.csrf !== boot.csrf &&
            boot.expires_at && remainingSeconds(boot.expires_at, Date.now() + clockOffset) > 0) {
          return resume(next);
        }
        if (next.csrf === boot.csrf &&
            canResumePrivate(studentKey, next, selectedCourse, next.server_time ? Date.parse(next.server_time) : Date.now() + clockOffset)) {
          if (error instanceof StudentApiError && error.status === 403) return googleStudent
            ? "같은 Google 계정으로 확인한 뒤 다시 시도하세요. 확인 후 90초가 지났다면 계정을 다시 확인하세요." : "비밀번호를 확인하고 다시 입력하세요.";
          if (error instanceof StudentApiError && error.status === 429) return "잠시 후 다시 시도하세요. 시간이 부족하면 main.py를 저장하세요.";
          return "연장에 실패했습니다. 시간이 부족하면 main.py를 먼저 저장하세요.";
        }
      } catch (checkError) {
        if (!current()) return null;
        if (courseReadRetryAt(error) !== null && courseReadRetryAt(checkError) !== null &&
            boot.expires_at && remainingSeconds(boot.expires_at, Date.now() + clockOffset) > 0) {
          // Both the login and its read-only check were interrupted. Drop the
          // live editor, uploaded preview, grants and course projection. Keep
          // in-memory drafts and lookup keys sealed until the same account,
          // session and enrollment return. Never replay a POST on reconnect.
          lostRenewal.current = {expiresAt: Date.parse(boot.expires_at), clockOffset};
          setPrivacyMode("blocked");
          setData(null); setClaim(null); setClaimFailure(null); setCopyStatus("");
          setWebReceipt(null); setDeadlineIssue(null); setNotice(""); setError("");
          return null;
        }
      }
      if (current()) feedbackDenied();
      return null;
    } finally {
      if (actionController.current === controller) actionController.current = null;
      finishMutation();
    }
  }
  // Only a deliberate sign-out can be cancelled. Expiry, identity changes
  // and a retry from the blocked screen must never wait for this prompt.
  async function requestLogout() {
    if (privacyRef.current !== "visible" || !document.hasFocus() || document.visibilityState !== "visible") return;
    const elsewhere = boot?.navigation_scope ? await otherWork(boot.navigation_scope, hasWork) : false;
    if (disposed.current || logout.current || boot?.csrf !== currentSession.current || privacyRef.current !== "visible" ||
        !document.hasFocus() || document.visibilityState !== "visible") return;
    setPeerWork(elsewhere);
    if (protectWork || elsewhere) setReviewLogout(true);
    else void endSession();
  }
  async function endSession() {
    const retry = logout.current;
    if (busy || actionController.current || typeof retry === "string") return;
    const target = retry ?? (boot?.student && {studentKey: boot.student.student_key, csrf: boot.csrf, scope: boot.navigation_scope});
    if (!target) return;
    const version = identityVersion.current.next(); accountController.current?.abort();
    const controller = new AbortController(); actionController.current = controller; resumeBarrier.current.begin();
    logout.current = target; tabStudent.current = null; setBusy(true); setError(""); setNotice(""); setPrivacyMode("checking");
    discardPrivate(); setBoot(null); currentIdentity.current = null; currentSession.current = ""; resetRoute();
    try {
      // The first POST may have succeeded despite a lost response. Never use
      // the bootstrap's token to sign out a new session, even for the same ID.
      let next = retry ? parseBootstrap(await studentRequest("/student/api/bootstrap", undefined, controller.signal)) : null;
      if (disposed.current || !identityVersion.current.current(version)) return;
      if (!next || (next.authenticated && matchesLogout(target, next))) {
        next = parseBootstrap(await studentRequest("/student/api/logout", {csrf: target.csrf}, controller.signal));
      }
      if (disposed.current || !identityVersion.current.current(version)) return;
      if (next.authenticated) {
        if (!matchesLogout(target, next)) logout.current = "changed";
        setPrivacyMode("blocked"); return;
      }
      logout.current = "signed-out"; applyBootstrap(next); setAuth("login");
      announceSignOut(target.scope);
      setNotice("학생 포털에서 로그아웃했습니다. 공용 PC에서 Google 계정을 사용했다면 Google에서도 로그아웃하세요.");
      setPrivacyMode(document.visibilityState === "visible" && document.hasFocus() ? "visible" : "hidden");
    } catch (error) {
      if (!controller.signal.aborted && !disposed.current && identityVersion.current.current(version)) { setError(errorText(error)); setPrivacyMode("blocked"); }
    } finally {
      if (!disposed.current && actionController.current === controller) { actionController.current = null; setBusy(false); setLoading(false); }
      finishMutation();
    }
  }
  async function action(name: string, fields: Record<string, string>, after?: () => void) {
    if (!boot || busy || actionController.current || privacyRef.current !== "visible") return;
    if (name === "login" || name === "register") { logout.current = null; unconfirmedLogin.current = null; }
    const version = identityVersion.current.next(); accountController.current?.abort();
    const controller = new AbortController(); actionController.current = controller; resumeBarrier.current.begin(); setBusy(true); setError(""); setNotice("");
    try {
      const next = parseBootstrap(await studentRequest(`/student/api/${name}`, { csrf: boot.csrf, ...fields }, controller.signal));
      if (disposed.current || !identityVersion.current.current(version)) return;
      applyBootstrap(next); setSelected([]); setClaim(null);
      if (!next.authenticated) { clearPrivate(courseInvitation || assignmentTarget !== null); setAuth("login"); }
      else if (name === "register" && assignmentTarget === null && !isCourseView) route("catalog");
      else if (name === "login") { if (!selectedCourse && !isCourseView) route("home"); }
      else after?.();
      setNotice(name === "login" ? "" : next.message ? null : ({ register: "가입했습니다. 수강할 수업을 선택하세요.", enroll: "수강 신청 상태를 확인했습니다.", withdraw: "수강 신청을 취소했습니다.", activate: "계정 활성화 상태를 확인했습니다.", logout: "학생 웹에서 로그아웃했습니다.", password: "비밀번호를 변경했습니다. 새 비밀번호로 로그인하세요.", reset: "비밀번호를 재설정했습니다. 새 비밀번호로 로그인하세요." }[name] || "처리했습니다."));
    } catch (error) {
      if (!controller.signal.aborted && !disposed.current && identityVersion.current.current(version)) {
        if (name === "activate" && error instanceof StudentApiError && error.status === 403 &&
            error.code === "activation_status_changed") {
          // Recheck the session and the invitation without replaying the code.
          // The mutation barrier permits a single fresh bootstrap on completion.
          setPrivacyMode("checking");
          resumeBarrier.current.request();
          return error.message;
        }
        if (error instanceof StudentApiError && error.status === 403 &&
            ((name === "activate" && error.code === "invalid_activation_code") ||
             (name === "password" && error.code === "invalid_current_password"))) {
          return error.message;
        }
        if ((name === "login" || name === "register") && error instanceof StudentApiError && ([0, 502, 504].includes(error.status) ||
            error.status === 503 && !["student_auth_busy", "invalid_request"].includes(error.code))) {
          unconfirmedLogin.current = fields.student_key;
        }
        if (name === "login" && error instanceof StudentApiError && error.retryAt && [429, 503].includes(error.status)) {
          setNow(Date.now());
          setLoginPause({until: error.retryAt, limited: error.status === 429,
            checkSession: error.status === 503 && !["student_auth_busy", "invalid_request"].includes(error.code)});
        } else if (name === "login" && error instanceof StudentApiError && [0, 502, 504].includes(error.status)) {
          const reason = error.code === "network_error" ? "서버와 연결이 끊겼습니다." : "로그인 응답을 제때 받지 못했습니다.";
          setError(reason + " 비밀번호는 지웠습니다. 다시 입력하기 전에 로그인 상태를 확인해 주세요.");
        } else setError(errorText(error));
        if (error instanceof StudentContractError || boot.authenticated && error instanceof StudentApiError && [0, 401, 403].includes(error.status)) {
          discardPrivate(); setBoot(null); currentIdentity.current = null; setPrivacyMode("blocked");
        }
      }
    } finally {
      if (!disposed.current && actionController.current === controller) { actionController.current = null; setBusy(false); setLoading(false); }
      finishMutation();
    }
  }
  function submitForm(event: FormEvent<HTMLFormElement>, name: string) {
    event.preventDefault();
    if (busy || loading || actionController.current || privacyRef.current !== "visible") return;
    if (name === "login" && loginPause) {
      if (loginWait || Date.now() < loginPause.until) return;
      setLoginPause(null);
    }
    const form = event.currentTarget, fields = Object.fromEntries(Array.from(new FormData(form).entries()).map(([key, value]) => [key, String(value)]));
    form.querySelectorAll<HTMLInputElement>('input[type="password"],input[name="token"]').forEach(input => { input.value = ""; }); void action(name, fields);
  }
  async function issueClaim(assignmentId: string, replace = false) {
    if (!activeData || busy || claimBusy || courseError || privacyRef.current !== "visible") return;
    const assignment = activeData.overview.assignments.find(item => item.assignment_id === assignmentId);
    if (!assignment || assignment.due_at && Date.parse(assignment.due_at) <= Date.now() + clockOffset) return;
    if (claimController.current && !claimController.current.signal.aborted) return;
    if (!replace && usableClaim(claim, assignmentId, serverNow)) { claimHeading.current?.focus(); setNotice("발급한 수령 코드를 확인하세요. IDE에서 이미 사용했다고 안내한 경우에만 새 코드를 발급하세요."); return; }
    const expectedCourse = selectedCourse, version = claimVersion.current.next(); const controller = new AbortController(); claimController.current = controller;
    const retryId = claimFailure?.assignmentId === assignmentId && !replace ? claimFailure.requestId : undefined;
    const requestId = retryId || Array.from(crypto.getRandomValues(new Uint8Array(16)), byte => byte.toString(16).padStart(2, "0")).join("");
    resumeBarrier.current.begin(); setIssuingAssignment(assignmentId); setError(""); setClaim(null); setClaimFailure(null); setCopyStatus("");
    try {
      const value = parseClaim(await studentRequest(`${coursePath(expectedCourse)}/claims`, { csrf: activeData.csrf, assignment_id: assignmentId, request_id: requestId }, controller.signal), assignmentId, boot!.student!.student_key);
      if (!disposed.current && claimVersion.current.current(version)) { setClaim(value); requestAnimationFrame(() => claimHeading.current?.focus()); }
    } catch (error) {
      if (controller.signal.aborted || disposed.current || !claimVersion.current.current(version)) return;
      if (error instanceof StudentContractError || error instanceof StudentApiError &&
          (error.status === 401 || error.status === 403 && error.code !== "assignment_claim_denied")) {
        discardPrivate(); setBoot(null); currentIdentity.current = null; setError(errorText(error)); setPrivacyMode("blocked");
      } else {
        const retry = error instanceof StudentApiError && (error.status === 0 || error.status >= 500 || error.status === 429);
        setClaimFailure({assignmentId, requestId: retry ? requestId : undefined, message: retry
          ? "수령 코드 발급 결과를 확인하지 못했습니다. 같은 요청으로 다시 확인할 수 있습니다." : errorText(error)});
      }
    } finally {
      if (claimController.current === controller) claimController.current = null;
      if (!disposed.current && claimVersion.current.current(version)) setIssuingAssignment(null);
      finishMutation();
    }
  }
  async function copyClaim(kind: "code" | "address") {
    if (!claim || privacyRef.current !== "visible" || remainingSeconds(claim.expires_at, serverNow) === 0) return;
    const expected = claim.code, label = kind === "code" ? "수령 코드" : "서버 주소";
    const outcome = await copyHandoffValue(kind === "code" ? claim.code : claim.api_url, navigator.clipboard);
    if (claimRef.current?.code === expected) setCopyStatus(outcome === "copied" ? `${label}를 복사했습니다. Autograde IDE에 붙여넣으세요.` : `자동 복사가 허용되지 않았습니다. 아래 ${label}를 선택해 직접 복사하세요.`);
  }
  const title = !student ? authScreens[auth].title : view === "catalog" ? (googleStudent ? "수업 연결 확인" : "수강할 수업 선택") : view === "account" ? "내 계정" : view === "privacy" ? "정보 활용 설정" : isCourseView ? currentCourse?.name || currentCourse?.code || "수업 확인" : "내 수업";
  const enrolledCourses = enrolled.filter(item => item.enrolled);
  const courseLabels = courseLocationLabels(enrolledCourses);
  const homeDrafts = view === "home" && student?.verified && privacy === "visible"
    ? unfinished.filter(draft => courseLabels.has(draft.course) &&
      !pendingChecks.some(item => item.assignment === draft.assignment && item.course === draft.course))
    : [];
  const currentLabel = courseLabels.get(selectedCourse);
  const tabTitle = courseMenu.find(([key]) => key === view)?.[1];
  const locationTitle = currentCourse && tabTitle ? tabTitle : title;
  function submittedFile(assignment: Assignment, receipt?: Receipt): SubmittedPracticeFile | undefined {
    if (!activeData || !receipt || courseError || !assignment.practice_zip || !assignment.web_submission_revision ||
        !assignmentOpen(assignment, serverNow) || currentChecks.some(item => item.assignment === assignment.assignment_id)) return;
    const key = draftKeyFor(activeData.student_key, activeData.csrf, selectedCourse, assignment.assignment_id);
    const copy = fileRevisions.get(key), draft = practiceDrafts.get(key);
    if (draft && (draft.revision !== assignment.web_submission_revision ||
        draft.acceptedId === receipt.submission_id && draft.code === draft.baseline)) return;
    if (copy?.accepted?.submissionId === receipt.submission_id && copy.revision === assignment.web_submission_revision) {
      if (draft?.code === copy.accepted.code) return;
      return {origin:"tab", version:receipt.version, id:receipt.submission_id, code:copy.accepted.code};
    }
    if (!assignment.web_restore_available || receipt.state !== "published" || receipt.feedback_policy === "score_only" ||
        !activeData.overview.latest.some(item => item.assignment_id === assignment.assignment_id &&
          item.submission_id === receipt.submission_id)) return;
    return {origin:"server", version:receipt.version, id:receipt.submission_id,
      student:activeData.student_key, revision:assignment.web_submission_revision};
  }
  function reportAction(assignment:Assignment, receipt?:Receipt) {
    if (!activeData || assignment.report_enabled !== true || (assignment.opens_at && Date.parse(assignment.opens_at) > serverNow)) return null;
    const key = draftKeyFor(activeData.student_key, activeData.csrf, selectedCourse, assignment.assignment_id);
    const name = assignmentLabel(assignment).label;
    const closed = Boolean(assignment.due_at && Date.parse(assignment.due_at) <= serverNow);
    return <LabReport key={key} student={activeData.student_key} course={selectedCourse} assignment={assignment.assignment_id}
      onWorkChange={setReportAtRisk}
      onListReport={view === "course" && assignmentTarget === null ? setListReport : undefined}
      title={name} courseLabel={currentLabel || title} from={view === "scores" ? "scores" : "course"} back={reportBack}
      preferredSubmission={receipt?.assignment_id === assignment.assignment_id ? receipt.submission_id : undefined}
      csrf={activeData.csrf} visible={privacy === "visible"} disabled={busy || claimBusy || Boolean(courseError)}
      closed={closed} remainingSeconds={remaining} onDenied={feedbackDenied}
      onMutationStart={() => resumeBarrier.current.begin()} onMutationEnd={finishMutation}
      run={reportRun?.key === key && reportRun.revision === assignment.web_submission_revision ? reportRun.run : null} />;
  }
  const courseParent = currentCourse && (view === "scores" || view === "materials");
  // An empty target marks a malformed link. Keep it distinct from null (the
  // whole course), even during loading, retry or an unavailable response.
  const scoped = assignmentTarget !== null;
  const scopedTask = scoped && !courseError && activeData?.csrf === boot?.csrf
    ? activeData?.overview.assignments.find(task => task.assignment_id === assignmentTarget) : undefined;
  const chooseCourse = !currentCourse && !linkedEnrollment && enrolledCourses.length > 0;
  function courseLink(key: typeof courseMenu[number][0]) {
    const target = key === "materials" ? null : assignmentTarget;
    return {
      href: studentAddress(key, selectedCourse, target),
      onFollow: () => {
        // Reselecting the open tab must not clear a receipt or claim code.
        if (view !== key) route(key, selectedCourse, target);
      },
    };
  }
  const logoutPending = logout.current !== null && typeof logout.current === "object";
  const logoutChanged = privacy === "blocked" && logout.current === "changed";
  const sourceAction = (row:Receipt) => activeData && privacy === "visible" && !courseError && !reviewLogout &&
    <SourceDownload data={activeData} receipt={row} onDenied={feedbackDenied}
      canRead={() => !disposed.current && !logout.current && !actionController.current && !resumeBarrier.current.waiting &&
        !logoutDialog.current?.open && privacyRef.current === "visible" && selectedCourseRef.current === activeData.course.course_key &&
        !!boot?.authenticated && boot.csrf===activeData.csrf && currentSession.current===activeData.csrf &&
        remainingSeconds(boot.expires_at,Date.now()+clockOffset)>0} />;
  const records = activeData && privacy === "visible" && !courseError &&
    <StudentRecords key={historyEntry} data={activeData} now={serverNow} background={activeData.background} sourceAction={sourceAction}
      onOpen={id => route("course",selectedCourse,id)} {...guidanceActions} />;
  const homeLink = {href: studentAddress("home"), label: "내 수업", onFollow: () => route("home")};
  const ancestors: {href: string; label: string; onFollow?: () => void}[] = student && view !== "home" ? [homeLink] : [{href: "/", label: "포털 안내"}];
  if (courseParent) ancestors.push({...courseLink("course"),
    label: scoped ? `${currentLabel || title} · 선택한 과제` : currentLabel || title});
  if (logout.current === "ended") return <div className={s.portal} data-theme={theme}>
    <main id="main" tabIndex={-1} className={s.privacyScreen} data-testid="student-seat-ended" role="status">
      <h1>이 탭의 이용이 종료됐습니다</h1>
      <p>로그인이 만료되었거나 다른 창이나 기기에서 다시 로그인했습니다. 이 탭에서 학생 정보를 더 이상 표시하지 않습니다.</p>
      <p>이 탭을 닫고 본인이 로그인한 창에서 계속하세요. 이미 접수된 답안과 점수는 서버에 남아 있습니다.</p>
    </main>
  </div>;
  if (logout.current === "peer") return <div className={s.portal} data-theme={theme}>
    <main id="main" tabIndex={-1} className={s.privacyScreen} data-testid="logout-other-session-ended" role="status">
      <h1>다른 탭에서 로그아웃했습니다</h1>
      <p>이 탭을 닫으세요. 제출 여부가 불확실하면 본인 계정으로 다시 로그인해 공식 제출 이력을 확인하세요.</p>
    </main>
  </div>;
  return <div className={s.portal} data-theme={theme}>
    {privacy !== "visible" && <section id="main" tabIndex={-1} className={s.privacyScreen} role="status" aria-live="polite">
      <h1 data-testid={logoutChanged ? "logout-session-changed" : undefined}>{logoutChanged ? "로그인 상태가 바뀌었습니다." : privacy === "blocked" ? "로그인 상태를 다시 확인해 주세요" : privacy === "hidden" ? "학생 화면을 보호하고 있습니다" : "로그인·수강 상태 확인 중"}</h1>
      <p>{logoutChanged ? "새 로그인을 보호하기 위해 이 탭에서는 학생 정보를 표시하거나 로그아웃을 다시 시도하지 않습니다. 이 탭을 닫고 본인이 로그인한 창에서 계속하세요."
        : privacy === "blocked" ? logoutPending
        ? "로그아웃 완료를 확인하지 못했습니다. 자리를 떠나기 전에 ‘로그아웃 다시 시도’를 누르고 로그인 화면이 나오는지 확인하세요."
        : "로그인·수강 상태를 확인하지 못해 학생 정보를 가렸습니다. ‘다시 확인’을 누른 뒤 로그인 화면이 나오면 본인 계정으로 로그인하세요."
        : resumeBarrier.current.waiting ? "이미 보낸 요청의 결과를 확인하고 있습니다. 코드를 다시 발급하지 않아도 됩니다."
        : "돌아오면 본인과 수강 권한을 확인한 뒤 진행하던 화면을 표시합니다."}</p>
      {privacy === "blocked" && <div className={s.actions}>
        {logoutPending && <button className={s.primary} disabled={busy} onClick={() => void endSession()}>로그아웃 다시 시도</button>}
        <button className={logoutPending ? s.secondary : s.primary} onClick={() => resumeAccount.current()}>다시 확인</button>
      </div>}
      {privacy === "blocked" && !boot && !logoutPending && !logoutChanged && <>
        <h2>제출 후 접수번호를 확인하지 못했나요?</h2>
        <SubmissionHistoryHelp />
      </>}
    </section>}
    <div ref={privateSurface} hidden={privacy !== "visible"} inert={privacy !== "visible"} aria-hidden={privacy !== "visible"}>
    <header className={s.header}>
      <div className={s.headerRow}>
        <PortalLink href={homeLink.href} className={s.brand} onFollow={student ? homeLink.onFollow : undefined}>
          <span className={s.mark} aria-hidden="true">A</span>
          <span className={s.wordmark}>Autograde</span>
          <span className={s.audience}>학생 포털</span>
        </PortalLink>
        <div className={s.headerActions}>
          <button className={s.quiet} onClick={() => setTheme(theme === "light" ? "dark" : "light")}>
            {theme === "light" ? "어두운 테마" : "밝은 테마"}
          </button>
          {student && <button className={s.quiet} disabled={busy} onClick={requestLogout}
            aria-haspopup={protectWork ? "dialog" : undefined}>로그아웃</button>}
        </div>
      </div>
      {student && <div className={s.menuRow}>
        <nav className={s.nav} aria-label="학생 메뉴">
          {studentMenu.map(([key, label]) => <PortalLink
            key={key} href={studentAddress(key)} onFollow={() => route(key)}
            aria-current={view === key ? "page" : key === "home" && isCourseView ? "location" : undefined}>
            {googleStudent && key === "catalog" ? "수업 연결" : label}
          </PortalLink>)}
        </nav>
        <div className={s.session}>
          <span className={s.identity}>{student.student_key}</span>
          <span>{Math.floor(remaining / 60)}분 {String(remaining % 60).padStart(2, "0")}초 후 로그인 종료</span>
        </div>
      </div>}
    </header>
    {student && reviewLogout && privacy === "visible" && <dialog ref={logoutDialog} className={s.logoutReview}
      data-testid="logout-review" aria-labelledby="logout-title" aria-describedby="logout-detail"
      onClose={() => setReviewLogout(false)}>
      <h2 id="logout-title">로그아웃하기 전에 확인하세요</h2>
      <div id="logout-detail">
        {peerWork && <p data-testid="logout-other-tab"><strong>{peerWork === "unknown"
          ? "이 브라우저에서는 다른 탭의 작업 상태를 확인할 수 없습니다."
          : "다른 탭에 저장이나 제출 확인이 필요한 작업이 있습니다."}</strong><br />
          로그아웃하면 다른 탭에서 저장하지 않은 내용도 사라집니다. ‘계속 작업하기’를 누르고 답안과 보고서의 저장 상태, 제출 접수번호를 확인하세요.</p>}
        {reportAtRisk && <p><strong>저장을 확인하지 않은 실습 보고서가 있습니다.</strong><br />
          ‘계속 작업하기’를 누르고 보고서가 저장됐는지 확인하세요.</p>}
        {unfinished.length > 0 && <p><strong>이 탭에 작성 중인 답안 {unfinished.length}개</strong><br />
          로그아웃하면 이 탭에서 저장하지 않은 변경 내용이 사라집니다. 필요하면 실습을 다시 열고 main.py를 개인 저장소에 저장하세요.</p>}
        {pendingChecks.length > 0 && <p><strong>접수 확인이 필요한 제출 {pendingChecks.length}건</strong><br />
          로그아웃하면 이 탭의 조회 버튼과 미리보기가 사라집니다. 다시 제출하기 전에 접수번호를 조회하세요.</p>}
        <p>이미 접수된 답안과 점수는 서버에 남습니다.</p>
      </div>
      <div className={s.actions}>
        <button type="button" className={s.primary} onClick={() => {logoutDialog.current?.close(); setReviewLogout(false);}}>계속 작업하기</button>
        <button type="button" className={s.secondary} data-testid="confirm-logout" disabled={busy} onClick={() => {
          if (logoutDialog.current?.open && privacyRef.current === "visible" && document.hasFocus() &&
              document.visibilityState === "visible") void endSession();
        }}>{peerWork === "unknown" ? "확인했습니다. 로그아웃" : peerWork ? "다른 탭의 작업도 지우고 로그아웃" : "이 탭의 작업을 지우고 로그아웃"}</button>
      </div>
    </dialog>}
    {student && <p className={s.seatNotice} data-testid="student-shared-seat">
      <strong>공용 PC 안내</strong> {student?.login_provider === "google" && "포털 로그아웃 후 Google 계정에서도 로그아웃하세요. "}탭을 닫아도 로그인이 유지될 수 있습니다. 자리를 떠나기 전 상단의 ‘로그아웃’을 누르고 로그인 화면을 확인하세요.
    </p>}
    <main className={`${s.main} ${isCourseView ? s.courseMain : ""}`} id={privacy === "visible" ? "main" : undefined} tabIndex={-1}>
      <PortalLocation ancestors={ancestors} current={locationTitle} compactOnMobile={isCourseView && !!currentCourse}
        contextLabel={currentCourse && view === "course" ? currentLabel : undefined}
        backLabel={courseParent ? scoped ? "선택한 실습 과제로 돌아가기" : "이 수업의 실습 과제로 돌아가기"
          : student && view !== "home" ? "내 수업 목록으로 돌아가기" : "포털 안내로 돌아가기"} />
      <div className={s.heading}><div><h1 ref={heading} tabIndex={-1} aria-label={currentCourse && tabTitle ? `${currentLabel} · ${tabTitle}` : undefined}>{title}</h1>{view !== "home" || !student ? <p>{student ? isCourseView && currentCourse ? `${currentCourse.code} · ${courseMeta(currentCourse)}` : view === "privacy" ? "수업을 더 좋게 만드는 연구에 참여할지, 수업별로 편하게 선택하세요." : "계정과 수강 정보를 확인하고 수업을 준비하세요." : boot?.google_login_enabled && auth !== "reset" ? "수업에서 안내받은 계정으로 시작하세요." : authScreens[auth].guide}</p> : null}</div>{student && view !== "privacy" && view !== "home" && !isCourseView && <button className={s.secondary} disabled={busy || loading} onClick={() => isCourseView ? void refreshCourse() : void refreshAccount()}>상태 새로고침</button>}</div>
      {/* Course access comes from the verified enrollment, independently of the current assignment response. */}
      {isCourseView && currentCourse && <nav className={s.courseTabs} aria-label="수업 메뉴">
        {courseMenu.map(([key, label]) =>
          <PortalLink key={key} {...courseLink(key)}
            aria-describedby={scoped && key !== "materials" ? "student-assignment-scope" : undefined}
            aria-current={view === key ? "page" : undefined}>{label}</PortalLink>)}
      </nav>}
      {isCourseView && currentCourse && scoped && <p className={s.assignmentScope} id="student-assignment-scope">
        <span>선택한 과제</span>
        <strong>{opening && openingSnapshot ? "공개 예정" : scopedTask ? assignmentLabel(scopedTask).label
          : unavailableTarget || courseError ? "과제를 확인할 수 없습니다" : "과제 확인 중"}</strong>
      </p>}
      <MaintenanceNotice audience="student" />
      {notice && <div className={s.notice} role="status">{notice}<button aria-label="알림 닫기" onClick={() => setNotice("")}>×</button></div>}
      {error && <div className={s.error} role="alert"><p>{error}</p>{!boot && <button className={s.secondary} onClick={() => void refreshAccount()}>다시 연결</button>}{boot && <button className={s.quiet} disabled={busy || loading} onClick={() => void refreshAccount(guestLogin)}>{guestLogin ? "로그인 상태 확인" : "로그인·수강 상태 다시 확인"}</button>}</div>}
      {student && remaining > 0 && remaining <= 60 && <p className={s.warning} role="status">곧 로그인이 종료됩니다. 종료되면 다시 로그인해야 합니다. 수령 코드는 화면에서 지워집니다.</p>}
      {loading && !boot && <p role="status" className={s.empty}>학생 포털에 연결하고 있습니다…</p>}
      {boot && student?.verified && pendingChecks.map(item => {
        if (!courseLabels.has(item.course) || student.student_key !== item.student ||
            (submittingId === item.assignment && selectedCourse === item.course)) return null;
        const closed = item.dueAt && Date.parse(item.dueAt) <= serverNow;
        const checking = checkingId === item.requestId;
        const planned = automaticCheck.current?.requestId === item.requestId && automaticCheck.current.at && !checking;
        const wait = Math.max(0, Math.ceil(((item.retryAt ?? 0) - now) / 1000));
        const retained = fileRevisions.get(draftKeyFor(item.student, boot.csrf, item.course, item.assignment))?.pending;
        const reviewable = item.missing && !closed && !checking && remaining > 0 && retained?.requestId === item.requestId;
        const reviewing = reviewable && reviewRequest === item.requestId;
        return <section key={item.requestId} className={s.warning} data-testid={closed ? "web-deadline-issue" : "web-receipt-issue"}
          tabIndex={-1} ref={panel => {
            if (panel && wait > 0 && privacy === "visible" && focusCheck.current === item.requestId) {
              focusCheck.current = ""; panel.focus();
            }
          }}>
          <strong>{courseLabels.get(item.course)} · {item.title} · {closed ? "제출 마감" : "접수 확인 필요"}</strong>
          <p role="alert">{item.retryAt ? "서버 응답이 지연되어 접수 여부를 확인하지 못했습니다." :
            "응답이 끊겨 접수 여부를 확인할 수 없습니다."} {planned ? "접수번호를 한 번 자동으로 조회합니다."
              : checking ? "접수 여부를 확인하고 있습니다." : "먼저 ‘접수번호만 조회’를 누르세요."} 조회할 때는 답안을 보내지 않습니다.</p>
          {wait > 0 && <p role="timer">접수번호 조회까지 {wait}초 · 이 탭을 열어 두세요.</p>}
          {item.issue && !checking && <p role="status">{item.issue}
            {reviewable && " 마감 전에는 처음 보낸 코드 그대로 다시 제출할 수 있습니다."}</p>}
          <div className={s.actions}>
            <button type="button" className={s.primary} data-testid="web-receipt-lookup" disabled={busy || claimBusy || wait > 0}
              ref={button => {
                // A long preview may put this recovery action several screens above the editor.
                if (button && !button.disabled && privacy === "visible" && focusCheck.current === item.requestId) {
                  focusCheck.current = ""; button.focus();
                }
              }}
              onClick={() => void lookupReceipt(item)}>{checking ? "접수번호 조회 중…" : "접수번호만 조회"}</button>
            {reviewable && !reviewing && <button type="button" className={s.primary} data-testid="web-receipt-review"
              disabled={busy || claimBusy || privacy !== "visible"} onClick={() => {
                if (!document.hasFocus() || privacyRef.current !== "visible" || resumeBarrier.current.waiting) return;
                // Even when we are already on this exercise, read the current
                // grant, deadline and revision before revealing any source.
                const same = view === "course" && selectedCourse === item.course && assignmentTarget === item.assignment;
                route("course", item.course, item.assignment);
                setNavigationFocus(null); setReviewRequest(item.requestId); setData(null);
                if (same) void refreshCourse();
              }}>같은 답안 다시 확인</button>}
            <PortalLink className={s.secondary} href={studentAddress("scores", item.course, item.assignment)}
              onFollow={() => route("scores", item.course, item.assignment)}>이 과제 제출 기록과 점수 확인</PortalLink>
            <button type="button" className={s.quiet} disabled={busy || claimBusy}
              onClick={() => forgetCheck(item.requestId)}>조회 중단 및 미리보기 지우기</button>
          </div>
          <p className={s.muted}>조회 중단, 새로고침, 로그아웃 시 이 탭의 조회 버튼과 재시도용 사본이 지워집니다. 이미 접수된 제출물은 유지됩니다.</p>
        </section>;
      })}
      {homeDrafts.length > 0 && <section className={s.draftShelf} aria-label="이 탭에서 작성 중인 답안" data-testid="practice-drafts">
        <h2>작성 중인 답안 {homeDrafts.length}개</h2>
        <p>새로고침하거나 로그아웃하면 이 탭에서 저장하지 않은 변경 내용이 사라집니다. 떠나기 전에 파일로 저장하거나, 서버 임시본을 지원하는 과제에서는 마지막 저장 시각을 확인하세요.</p>
        <ul>{homeDrafts.map(draft => <li key={JSON.stringify([draft.course, draft.assignment])}>
          <PortalLink href={studentAddress("course", draft.course, draft.assignment)}
            onFollow={() => route("course", draft.course, draft.assignment)}>
            <span><small>{courseLabels.get(draft.course)}</small>{draft.title}</span><strong>과제 열기 →</strong>
          </PortalLink>
        </li>)}</ul>
      </section>}
      {boot && !student && <div className={s.authLayout}><section className={s.panel}>
        {boot.google_login_enabled && <section className={s.googleLogin} aria-label="Google 로그인">
          <a className={s.secondary} href={studentAddress(view, selectedCourse, assignmentTarget).replace("/app/student", "/student/google/login")}>Google 계정으로 계속</a>
          <p>교수자에게 제출한 Google 계정을 선택하세요. 수강 명단과 일치하면 별도 가입 없이 연결됩니다.</p>
          <small>공용 PC에서는 시크릿 창을 사용하고, 실습 후 모든 시크릿 창을 닫으세요.</small>
        </section>}
        {boot.google_login_enabled && <h2>포털 계정 이용</h2>}
        <div className={s.tabs} aria-label="계정 시작">
          {([["login", "로그인"], ["register", "회원가입"], ["reset", "비밀번호 분실"]] as const).map(([key, label]) =>
            <button key={key} disabled={busy || loading} aria-pressed={auth === key} onClick={() => { if (key !== auth) setLoginPause(null); setAuth(key); setError(""); }}>{label}</button>)}
        </div>
        <form key={auth} aria-busy={busy || loading} onSubmit={event => submitForm(event, auth)}>
          <label>학번<input name="student_key" inputMode="numeric" pattern="[0-9]{4,20}" minLength={4} maxLength={20} autoComplete="off" disabled={busy || loading} required
            onInput={() => { if (loginPause?.limited) setLoginPause(null); }} /></label>
          {guestLogin && loginPause && <div className={s.warning} id="login-recovery">
            <p role="status" aria-atomic="true">{loginWait
              ? (loginPause.limited ? "로그인 시도가 많아 잠시 기다려 주세요." : "서버가 혼잡해 로그인을 확인하지 못했습니다.") + " 비밀번호는 지웠습니다."
              : loginPause.checkSession ? "로그인 상태를 먼저 확인하세요. 로그인되지 않았다면 비밀번호를 다시 입력하세요."
              : "이제 비밀번호를 다시 입력하고 로그인하세요."}</p>
            {loginWait > 0 && <p role="timer" aria-live="off">
              {loginWait >= 60 ? Math.floor(loginWait / 60) + "분 " : ""}{loginWait % 60}초 후 다시 시도할 수 있습니다.
            </p>}
            {!loginWait && loginPause.checkSession && <button type="button" className={s.secondary}
              disabled={busy || loading} onClick={() => void refreshAccount(true)}>로그인 상태 확인</button>}
          </div>}
          {auth === "reset" && <label>관리자가 제공한 재설정 코드<input name="token" autoComplete="off" maxLength={256} disabled={busy || loading} required /></label>}
          <label>{auth === "reset" ? "새 회원 비밀번호" : auth === "register" ? "회원 비밀번호" : "비밀번호"}
            <input ref={guestLogin ? loginPassword : undefined} name={auth === "reset" ? "new_password" : "password"} type="password" autoComplete="off"
              minLength={8} maxLength={128} aria-describedby={guestLogin && loginPause ? "login-recovery" : undefined}
              disabled={busy || loading || loginWait > 0} required />
          </label>
          {auth === "reset" && <label>새 회원 비밀번호 확인<input name="confirm_password" type="password" autoComplete="off" minLength={8} maxLength={128} disabled={busy || loading} required /></label>}
          <p className={s.muted}>비밀번호는 8~128자입니다. 공용 PC에 비밀번호를 저장하지 마세요.</p>
          <button className={s.primary} disabled={busy || loading || loginWait > 0}>{guestLogin && (busy || loading) ? "로그인 확인 중…" : busy ? "처리 중…" : auth === "register" ? "가입하고 수업 선택" : auth === "reset" ? "비밀번호 재설정" : "로그인"}</button>
        </form>
        {guestLogin && <LoginProgress sending={busy} checking={loading} />}
      </section><aside className={s.guide}><h2>처음 수업을 시작할 때</h2><ol>
          {boot.google_login_enabled ? <>
            <li>{boot.google_classroom_enabled
              ? "Google Classroom을 쓰는 분반은 수업에 참여한 계정으로 로그인하세요. 수업이 보이지 않으면 교수자에게 이메일과 명단 동기화를 확인해 달라고 요청하세요."
              : "Google로 참여하는 분반은 교수자에게 제출한 계정으로 로그인하세요. 수업이 보이지 않으면 등록된 학번과 이메일을 확인하세요."}</li>
            <li>포털 계정을 쓰는 분반은 학번으로 가입하고 수업을 신청한 뒤 교수자가 제공한 활성화 코드를 입력하세요.</li>
          </> : <><li>학번과 개인 비밀번호로 회원가입하고 수강할 수업을 신청하세요.</li><li>교수자에게 받은 활성화 코드로 본인 확인을 마치고 수강 명단과 학번이 일치하면 수업을 이용할 수 있습니다.</li></>}<li>{courseInvitation ? "로그인이나 회원가입 후 이 링크의 수업명과 분반을 확인하세요. 이미 수강 중이면 실습 과제가 열립니다." : assignmentTarget === null ? "내 수업에서 분반과 과제를 선택하세요." :
          !assignmentTarget || !selectedCourse ? "과제 링크의 수업과 과제를 확인하세요. 전체 링크를 다시 열거나 로그인 후 수업을 직접 선택하세요." :
          view === "scores" ? "로그인 후 해당 수업의 수강 상태를 확인하고 링크의 과제 결과를 엽니다." :
          "로그인 후 링크의 과제가 열립니다. 과제명과 분반을 확인하세요."}</li>
          <li>‘브라우저에서 실습’이 보이면 설치 없이 코드를 작성하고 예제를 실행할 수 있습니다. 점수를 받으려면 ‘제출 전 확인하기’를 거쳐 공식 제출하세요.</li>
          <li>‘웹에서 공식 제출’이 있는 Python 과제는 수령 코드 없이 .py 파일을 제출할 수 있습니다. IDE에서 실습하려면 과제에서 수령 코드를 발급해 Autograde IDE에 입력하세요.</li>
          <li>제출 후 ‘내 점수’에서 채점 결과를 확인하세요.</li></ol>
          <details><summary>제출 후 접수번호를 확인하지 못했나요?</summary><SubmissionHistoryHelp /></details>
          <p>비밀번호를 잊었다면 관리자에게 재설정 코드를 받아 ‘비밀번호 분실’에서 새 비밀번호를 설정하세요.</p></aside></div>}
      {student && !student.verified && !googleStudent && view === "catalog" && (!enrolled.length || awaitingActivation) &&
        <div className={s.warning}><strong>계정 활성화가 필요합니다.</strong>
          <p>{awaitingActivation ? "‘계정 활성화 대기’로 표시된 분반의 교수자에게 본인 확인을 받으세요."
            : "먼저 수업을 신청하세요. 명단 확인이 끝난 분반에서 계정을 한 번 활성화하면 연결된 수업을 이용할 수 있습니다."}</p>
          {awaitingActivation && <button className={s.secondary} onClick={() => route("account")}>활성화 코드 입력</button>}
        </div>}
      {student && view === "home" && <StudentHome key={`${boot.csrf}:${historyEntry}`} navigationScope={boot.navigation_scope} courses={enrolled} verified={student.verified} google={googleStudent} busy={busy} home={home.data} homeLoading={home.loading} homeError={home.error} refreshHome={home.refresh} now={serverNow} navigate={route} refresh={() => void refreshAccount()} withdraw={key => void action("withdraw", {course_key: key})} />}
      {boot && googleStudent && view === "catalog" && <section className={s.panel}>
        <h2>Google 계정으로 수업 연결하기</h2>
        <p>교수자 명단의 학번과 Google 이메일이 일치하면 수업이 자동으로 연결됩니다.
          {boot.google_classroom_enabled && " Classroom 연동 분반은 같은 계정으로 Classroom에도 참여해야 합니다."}</p>
        <p>{boot.google_classroom_enabled ? "빠진 수업이 있으면 교수자에게 이메일과 Classroom 명단 동기화를 확인한 뒤 다시 로그인하세요."
          : "빠진 수업이 있으면 교수자에게 등록된 학번과 Google 이메일을 확인하세요."}</p>
        <button className={s.primary} onClick={() => route("home")}>내 수업 보기</button>
      </section>}
      {student && !googleStudent && view === "catalog" && <StudentCourseCatalog courses={boot.courses} verified={student.verified}
        search={search} onSearch={setSearch} selected={selected} onSelect={setSelected} busy={busy}
        onEnroll={keys => void action("enroll", {course_keys: JSON.stringify(keys)}, () => route("home"))} />}
      {student && view === "account" && <div className={s.grid}><section className={s.panel}><h2>계정 정보</h2><dl><dt>학번</dt><dd>{student.student_key}</dd><dt>계정 상태</dt><dd>{student.verified ? "활성화 완료" : "교수자 본인 확인 필요"}</dd><dt>웹 로그인 만료</dt><dd>{timeText(boot.expires_at)} KST</dd></dl>{!student.verified && <ActivationForm key={boot.csrf} busy={busy} activate={token => action("activate", {token})} />}
        {student.login_provider !== "google" && <p className={s.muted}>활성화 코드는 IDE에 입력하는 과제 수령 코드와 다릅니다.</p>}</section>
        {student.login_provider === "google" ? <section className={s.panel}><h2>Google 계정으로 로그인 중</h2>
          <p>비밀번호는 Google에서 관리합니다. 포털에서 로그아웃해도 Google 계정은 브라우저에 남을 수 있습니다.</p>
          <p>공용 PC에서는 Google 계정도 로그아웃하고 시크릿 창을 모두 닫으세요.</p></section>
        : <section className={s.panel}><h2>회원 비밀번호 변경</h2><PasswordChangeForm key={boot.csrf} busy={busy} change={fields => action("password", fields)} /></section>}</div>}
      {student && isCourseView && <>
        <div className={s.courseContext}>
          {(enrolledCourses.length > 1 || chooseCourse || !currentCourse && scoped && enrolledCourses.length > 0) &&
            <label>현재 수업<select aria-label="현재 수업" title={currentCourse ? currentLabel : undefined} value={currentCourse ? selectedCourse : ""}
              disabled={submitting} onChange={event => route(view, event.target.value, currentCourse ? null : assignmentTarget)}>
              <option value="" disabled>수업 선택</option>
              {enrolledCourses.map(item => <option key={item.course_key} value={item.course_key}>{courseLabels.get(item.course_key)}</option>)}
            </select></label>}
          {activeData && <p className={s.muted}>서버 확인 {timeText(activeData.server_time, "second")} KST{!courseError && !opening && ` · ${courseRefreshSeconds}초마다 자동 갱신`}</p>}
          <div className={s.courseActions} role="group" aria-label="수업 조회">
            {currentCourse && assignmentTarget !== null && <PortalLink className={s.secondary}
              href={studentAddress(view, selectedCourse)} onFollow={() => route(view, selectedCourse)}>
              {view === "scores" ? "이 수업 전체 점수 보기" : "이 수업 전체 과제 보기"}
            </PortalLink>}
            {currentCourse && privacy === "visible" && <StudentIdeConnection
              key={`${student.student_key}:${boot.csrf}:${selectedCourse}:${historyEntry}`}
              course={selectedCourse} label={currentLabel || currentCourse.name} student={student.student_key} csrf={boot.csrf}
              disabled={busy || claimBusy || submitting || loading || reviewLogout}
              canAct={() => !disposed.current && !logout.current && !actionController.current && !resumeBarrier.current.waiting &&
                privacyRef.current === "visible" && currentSession.current === boot.csrf &&
                selectedCourseRef.current === selectedCourse && remainingSeconds(boot.expires_at, Date.now() + clockOffset) > 0}
              onDenied={feedbackDenied}
              onStart={() => {resumeBarrier.current.begin(); setBusy(true); forgetClaim();}}
              onFinish={confirmed => {
                if (confirmed) announceDisconnect(boot.navigation_scope, selectedCourse);
                if (!disposed.current) setBusy(false);
                finishMutation();
              }} />}
            <button className={s.secondary} disabled={refreshDisabled} onClick={() => currentCourse ? refreshStatus() : void refreshAccount()}>상태 새로고침</button>
          </div>
        </div>
        {linkedEnrollment && <LinkedEnrollment key={boot.csrf + ":" + selectedCourse} course={linkedEnrollment}
          verified={student.verified} busy={busy || loading} hasAssignment={Boolean(assignmentTarget)}
          refreshDisabled={refreshDisabled} refresh={() => void refreshAccount()}
          enroll={() => void action("enroll", {course_keys: JSON.stringify([linkedEnrollment.course_key])})}
          activate={token => action("activate", {token})} catalog={() => route("catalog")} />}
        {!currentCourse && !linkedEnrollment && <div className={s.empty}>
          <h2>{scoped && !selectedCourse ? "과제 링크의 수업을 확인해 주세요" : chooseCourse && !scoped
            ? "확인할 수업을 선택하세요" : "이 수업을 아직 이용할 수 없습니다."}</h2>
          <p>{scoped && enrolledCourses.length ? "위에서 수강 중인 분반을 선택하면 해당 과제를 다시 확인합니다." :
            chooseCourse ? `위의 ‘현재 수업’에서 수강 중인 분반을 선택하면 ‘${tabTitle}’ 화면으로 이동합니다.` :
            googleStudent ? "교수자 명단에 등록된 Google 계정인지 확인하세요." : "수강 선택과 계정 활성화, 교수자 명단 연결 상태를 확인하세요."}</p>
          <button className={s.secondary} onClick={() => route("catalog")}>수강 상태 확인</button>
        </div>}
        {deadlineIssue && currentCourse && view === "course" &&
          <section className={s.warning} role="alert" data-testid="web-deadline-issue">
            <strong>{deadlineIssue.title} · 제출 마감</strong>
            <p>이번 요청으로 새 접수번호를 받지 못했습니다.
              {" "}이전 제출과 구분하려면 해당 과제의 제출 시각과 접수번호를 확인하세요. 기록이 없으면 교수자에게 문의하세요.</p>
            <PortalLink className={s.secondary} href={studentAddress("scores", selectedCourse, deadlineIssue.assignmentId)}
              onFollow={() => route("scores", selectedCourse, deadlineIssue.assignmentId)}>이 과제 제출 기록과 점수 확인</PortalLink>
          </section>}
        {currentReceipt && <WebSubmissionProgress receipt={currentReceipt} attempt={submittedRow}
          data={activeData} stale={Boolean(courseError) || unavailableTarget} recovering={recoveringReceipt} />}
        {courseLoading && !activeData && !unavailableTarget && <p role="status">수업 정보를 확인하고 있습니다…</p>}
        {typeof courseError === "string" && courseError && <div className={s.error}><p role="alert">{courseError}</p>{activeData && <p>마지막 확인 자료입니다. 최신 상태로 확정하지 마세요.</p>}
          {retryDelayed && <p role="timer">{Math.ceil((courseRetryAt - now) / 1000)}초 후 다시 조회할 수 있습니다.</p>}
          {interruptedDrafts.length > 0 && <p>작성한 코드가 이 탭에 남아 있습니다. 새로고침하거나 로그인이 끝나기 전에 아래에서 저장하세요.</p>}
          <button className={s.secondary} disabled={retryDelayed || courseLoading} onClick={refreshStatus}>다시 조회</button></div>}
        {interruptedDrafts.map(draft => <div className={s.interruptedDraft} key={draft.assignment}>
          <strong>{draft.title}</strong>
          <PracticeRecovery name={draft.title} code={draft.code} closed={false} interrupted />
        </div>)}
        {currentCourse && assignmentTarget !== null && (opening || unavailableTarget) && <section className={opening ? s.reservation : s.empty}>
          {opening && openingSnapshot ? <div data-testid="reserved-opening">
            <h2 data-unavailable-assignment tabIndex={-1}>실습 시작 전입니다</h2>
            <div className={s.openingClock}>
              <time dateTime={opening}>{timeText(opening, "second")} KST 시작</time>
              <strong role="timer">{remainingOpeningTime(remainingSeconds(opening, Math.max(serverNow, Date.parse(openingSnapshot))))}</strong>
            </div>
            <p>로그인한 채로 이 화면을 열어 두세요. 시작 시각에 서버에서 공개 상태를 확인하고 과제를 표시합니다.</p>
            {boot?.expires_at && Date.parse(boot.expires_at) <= Date.parse(opening) &&
              <p className={s.warning}>실습 전에 로그인이 만료됩니다. 시작할 때 이 링크에서 다시 로그인하세요.</p>}
          </div> : unavailableTarget && <><h2 data-unavailable-assignment tabIndex={-1}>이 링크의 과제를 확인할 수 없습니다</h2><p>{currentLabel}에서 현재 열 수 있는 과제인지 확인해 주세요.</p>
            {view === "scores" && <PortalLink className={s.secondary} href={studentAddress("course", selectedCourse)} onFollow={() => route("course", selectedCourse)}>실습 과제 목록으로</PortalLink>}</>}
        </section>}
        {activeData && !unavailableTarget && <>
        {view === "scores" && <StudentScores key={`${activeData.student_key}:${activeData.csrf}:${selectedCourse}:${historyEntry}`}
          navigationScope={boot?.navigation_scope} data={activeData} now={serverNow} stale={Boolean(courseError)} records={records}
          sourceAction={sourceAction} reopenSource={(assignment, receipt) => submittedFile(assignment, receipt)?.origin}
          reportAction={reportAction} webReceipt={currentReceipt} {...guidanceActions} onOpenAssignment={id => route("course", selectedCourse, id)}
          onOpenRecord={id => route("scores", selectedCourse, id)} />}
        {view === "materials" && <StudentMaterials key={`${activeData.student_key}:${activeData.csrf}:${selectedCourse}:${historyEntry}`} navigationScope={boot?.navigation_scope} data={activeData} onRefresh={() => void refreshCourse()} />}
        {view === "course" && <>
        {claim && !claimClosed && <section className={s.claim} aria-label="과제 수령 코드"><div className={s.sectionHeading}><h2 ref={claimHeading} tabIndex={-1}>{claimedLabel?.heading ?? claim.title} · IDE에서 이어가기</h2><button className={s.quiet} onClick={() => { setClaim(null); setCopyStatus(""); }}>코드 지우기</button></div>{claimedLabel?.detail && <p>{claimedLabel.detail}</p>}<ol className={s.handoffSteps}><li><strong>수령 코드 발급 완료</strong><p>아래 코드를 복사해 Autograde IDE의 수령 코드 입력란에 붙여넣으세요.</p></li><li><strong>IDE에서 과제 다운로드 또는 기존 실습 열기</strong><p>웹 비밀번호는 IDE에 입력하지 않습니다. 새 과제는 다운로드하고 이미 받은 과제는 ‘내 실습’에서 이어갑니다.</p></li><li><strong>IDE에서 수락 결과 확인</strong><p>이 웹으로 돌아와도 유효한 코드와 같은 과제 화면을 유지합니다.</p></li></ol><code tabIndex={0} aria-label="발급한 수령 코드">{claim.code}</code><div className={s.actions}><button className={s.primary} onClick={() => void copyClaim("code")}>수령 코드 복사</button><button className={s.secondary} onClick={() => void copyClaim("address")}>서버 주소 복사</button></div><p role="status" aria-live="polite" className={s.copyStatus}>{copyStatus}</p><p>{timeText(claim.expires_at)} KST 만료 · {remainingSeconds(claim.expires_at, serverNow)}초 남음</p><p>IDE 서버 주소: <span className={s.mono}>{claim.api_url}</span></p><div className={s.handoffCheck}><button className={s.secondary} disabled={courseLoading} onClick={() => void refreshCourse()}>IDE 수락 기록 확인</button><p>{claimedAssignment?.accepted_at ? `이 과제의 IDE 수락 기록: ${timeText(claimedAssignment.accepted_at)} KST. 이전 수락일 수 있으므로 현재 PC의 연결 결과는 IDE에서 확인하세요.` : "아직 이 과제의 IDE 수락 기록이 없습니다. 코드를 입력한 뒤 다시 확인하세요."}</p></div><details><summary>코드가 만료되었거나 이미 사용되었다고 나오나요?</summary><p>IDE에서 사용할 수 없다고 안내한 경우에만 새 코드를 발급하세요. 코드 복사나 웹 복귀만으로 다시 발급할 필요는 없습니다.</p><button className={s.secondary} disabled={busy || claimBusy || Boolean(courseError)} onClick={() => void issueClaim(claim.assignment_id, true)}>새 수령 코드 발급</button></details></section>}
        <section><div className={s.sectionHeading}>
          {assignmentTarget !== null ? <h2>선택한 실습 과제</h2> : <>
          <h2>실습 과제 <span data-recent-records role="status">{activeData.overview.assignments_truncated ? "조회한" : "전체"} {activeData.overview.assignments.length}개{taskFilter !== "all" && ` 중 ${assignmentRows.length}개 표시`}</span></h2>
          <label data-recent-records>표시할 과제<select ref={assignmentFilterField} value={taskFilter} disabled={submitting || !activeData.overview.assignments.length} onChange={event => setTaskFilter(event.target.value)}>
            <option value="all">전체</option><option value="open">진행 가능 · 공식 제출 전</option><option value="pending">접수·채점 중</option><option value="awaiting_publication">채점 완료 · 공개 대기</option><option value="attention">확인 필요</option><option value="completed">결과 공개</option>
          </select></label></>}
        </div>
        {records}
        {hiddenDrafts.map(({task, code}) => {
          const name = assignmentLabel(task).label;
          return <div className={s.warning} key={task.assignment_id}>
            <strong role="status">{name} · 제출 마감</strong>
            <PracticeRecovery name={name} code={code} closed />
          </div>;
        })}
        <div className={s.grid} data-recent-records>{assignmentRows.map(({assignment, receipt, state, missingIsUnknown}) => {
          const issuing = issuingAssignment === assignment.assignment_id;
          const closed = Boolean(assignment.due_at && Date.parse(assignment.due_at) <= serverNow);
          const webOpen = assignmentOpen(assignment, serverNow);
          const failure = claimFailure?.assignmentId === assignment.assignment_id ? claimFailure : null;
          const {heading: taskHeading, detail, label: name} = assignmentLabel(assignment);
          const claimAction = issuing ? "수령 코드 발급 중…" : closed ? "수령 기간 마감" : !webOpen ? "공개 예정" : failure?.requestId ? "수령 코드 발급 다시 확인"
            : usableClaim(claim, assignment.assignment_id, serverNow) ? "발급한 코드 보기" : assignment.accepted_at ? "이 실습 연결 코드 발급" : "수령 코드 발급";
          const python = assignment.environment_package === "python-3.12";
          const grading = python ? gradingNotice(assignment) : "";
          // A server-accepted request can return just after the deadline. Keep
          // its panel mounted until that request finishes, without enabling a new one.
          const sending = submittingId === assignment.assignment_id;
          const pending = currentChecks.find(item => item.assignment === assignment.assignment_id);
          const pendingLabel = sending ? "공식 제출 접수 확인 중" :
            pending ? "접수 여부 확인 필요" : "";
          const practiceDisabled = busy || claimBusy || courseLoading || Boolean(courseError) || privacy !== "visible";
          const webRevision = webOpen || sending ? assignment.web_submission_revision : undefined;
          const draftKey = draftKeyFor(activeData.student_key, activeData.csrf, selectedCourse, assignment.assignment_id);
          const copy = fileRevisions.get(draftKey);
          const review = (pending?.missing || sending) && pending?.requestId === reviewRequest &&
            copy?.revision === webRevision && copy?.pending?.requestId === reviewRequest ? copy.pending : undefined;
          const draft = python && (!assignment.opens_at || Date.parse(assignment.opens_at) <= serverNow)
            ? practiceDrafts.get(draftKey) : undefined;
          const practice = python && assignment.practice_zip === true && webOpen &&
                <PracticeDownload key={`${activeData.student_key}:${activeData.csrf}:${selectedCourse}:${historyEntry}`}
                  course={selectedCourse} assignment={assignment} csrf={activeData.csrf}
                  disabled={busy || Boolean(courseError) || privacy !== "visible"} refresh={() => void refreshCourse()} />;
          const guide = python && assignmentTarget !== null && webOpen && !courseError && !pendingLabel && !receipt && !missingIsUnknown;
          const waiting = receipt && state.stage >= 0 && state.stage < 4;
          const pendingNotes = pendingGuidance(receipt);
          return <article className={s.course} key={assignment.assignment_id} data-assignment={assignment.assignment_id}
            data-focus-task={assignmentTarget !== null || undefined} data-guided={guide || undefined}>
            <div className={s.taskDetails}>
              <div className={s.taskStatus}>
                <span className={s.badge} role="status" aria-label={name} data-tone={pendingLabel ? "info" : state.tone}>{pendingLabel || state.label}</span>
                {python && <strong>Python 3.12</strong>}
              </div>
              <h3>{taskHeading}</h3>
              <p className={s.muted} id={`claim-context-${assignment.assignment_id}`}>{detail || (assignment.due_at ? `마감 ${timeText(assignment.due_at)} KST` : "마감일 미설정")}{closed && " · 마감됨"}</p>
              {python && webOpen && <p data-testid="assignment-grading">{grading}</p>}
              {assignment.accepted_at && <p className={s.muted}>IDE 수락 {timeText(assignment.accepted_at)} KST</p>}
              {!pendingLabel && receipt && <ReceiptSummary row={receipt} history={activeData.overview.history} pending={waiting && <PendingReceipt receipt={receipt} state={state} dueAt={assignment.due_at} checkedAt={activeData.server_time} stale={Boolean(courseError)} />} />}
              {!pendingLabel && !guide && !waiting && <p>{state.scored ? receipt?.feedback_policy === "score_only" ? "내 점수에서 공개된 총점을 확인하세요." : "내 점수에서 평가 항목과 수정 힌트를 확인하세요." : state.hint}</p>}
              {!pendingLabel && missingIsUnknown && assignmentTarget === null && !courseError &&
                <PortalLink className={s.secondary} href={studentAddress("scores", selectedCourse, assignment.assignment_id)}
                  aria-label={name + " · 이 과제 제출 기록 확인"} onFollow={() => route("scores", selectedCourse, assignment.assignment_id)}>이 과제 제출 기록 확인</PortalLink>}
              {!pendingLabel && pendingNotes > 0 && <p><strong>미확인 교수자 피드백 {pendingNotes}건</strong></p>}
              {!pendingLabel && (state.scored || pendingNotes > 0) && <button className={s.secondary}
                aria-label={name + (pendingNotes ? " · 교수자 피드백 보기" : " · 평가 결과 보기")}
                onClick={() => route("scores", selectedCourse, assignment.assignment_id)}>{pendingNotes ? "교수자 피드백 보기" : "평가 결과 보기"}</button>}
              {failure && <p role="alert" className={s.error}>{failure.message}</p>}
              {draft?.code && !sending && (!practice || draft.revision !== webRevision) && privacy === "visible" && !courseError &&
                <PracticeRecovery name={name} code={draft.code} closed={closed} />}
              {reportAction(assignment)}
              {webRevision && <PythonSubmission
                key={JSON.stringify([activeData.student_key, activeData.csrf, selectedCourse, historyEntry, assignment.assignment_id, webRevision, Boolean(review)])}
                student={activeData.student_key} course={selectedCourse} assignment={assignment.assignment_id} title={name}
                deadline={{dueAt: assignment.due_at, now: serverNow}}
                grading={grading}
                csrf={activeData.csrf} revision={webRevision} resubmission={Boolean(receipt || assignment.has_submission)}
                practice={practice ? {
                  saved: assignment.practice_draft,
                  guidance: !practiceDisabled && !pendingLabel && activeData.csrf === boot?.csrf && state.scored &&
                    receipt?.assignment_id === assignment.assignment_id && receipt.feedback_policy === "details_allowed" &&
                    receipt.instructor_guidance ? <SubmissionGuidance practice data={activeData} receipt={receipt}
                      {...guidanceActions} onGuidanceChange={message => {
                        if (privacyRef.current !== "visible" || currentSession.current !== activeData.csrf ||
                            selectedCourseRef.current !== selectedCourse) return;
                        setNotice(message);
                        // Keep the editor, unsent draft and run results active while updating the summary.
                        void refreshCourse(true);
                      }} /> : undefined,
                  onReportRun: assignment.report_enabled ? run => setReportRun({key:draftKey, course:selectedCourse, revision:webRevision, run}) : undefined,
                  draft: draft?.revision === webRevision ? draft.code : undefined,
                  submitted: submittedFile(assignment, receipt),
                  hasEarlierDraft: Boolean(draft?.code && draft.revision !== webRevision),
                  remainingSeconds: remaining, resume: draft?.resume === true && draft.revision === webRevision,
                  onResume: () => { if (draft) draft.resume = false; },
                  googleRenewal: googleStudent ? {
                    id: googlePractice.current?.key === draftKey ? googlePractice.current.id : undefined,
                    proof: boot.google_renewal, now: serverNow,
                    begin: id => { googlePractice.current = {key: draftKey, id, pending: true}; },
                  } : undefined,
                  onRenew: googleStudent && !boot.google_login_enabled ? undefined : (password, code) => renewPractice(assignment.assignment_id, webRevision, password, code),
                  onDraft: (code, starter, acceptedId) => {
                    const previous = practiceDrafts.get(draftKey);
                    const sameRevision = previous?.revision === webRevision;
                    const baseline = acceptedId ? code : sameRevision ? previous.baseline : starter;
                    practiceDrafts.set(draftKey, {course:selectedCourse, assignment:assignment.assignment_id,
                      title:name, revision:webRevision, code, baseline,
                      acceptedId:acceptedId ?? (sameRevision ? previous.acceptedId : undefined),
                      pendingRequest:sameRevision && previous.code === code ? previous.pendingRequest : undefined});
                    if (!sameRevision || (previous.code !== previous.baseline) !== (code !== baseline)) {
                      refreshDraftStatus(value => value + 1);
                    }
                  },
                } : undefined}
                disabled={practiceDisabled}
                pendingId={pending?.requestId} review={review} forget={forgetCheck}
                begin={(id, preview, uploaded) => beginSubmission(assignment.assignment_id, name, assignment.due_at, id, webRevision, preview, uploaded, !!practice)}
                finish={() => { setSubmittingId(null); finishMutation(); }}
                onAccepted={submitted} onDenied={feedbackDenied} onFailure={(message, refresh, hold) => {
                  if (hold) {
                    const check = automaticCheck.current;
                    if (check?.requestId === hold.requestId) {
                      check.at = Math.max(hold.retryAt ?? 0, Date.now() + 2000 + Math.floor(Math.random() * 500));
                    }
                    setPendingChecks(items => items.map(check => check.requestId === hold.requestId
                      ? {...check, retryAt:hold.retryAt} : check));
                  } else if (review && message) {
                    setPendingChecks(items => items.map(check => check.requestId === review.requestId
                      ? {...check, issue:message} : check));
                  }
                  // The response may arrive after the last clock tick. Keep a safe
                  // recovery link when the upload panel is about to be removed.
                  if (message && !pending && assignment.due_at && Date.parse(assignment.due_at) <= Date.now() + clockOffset) {
                    setDeadlineIssue({assignmentId:assignment.assignment_id, title:name});
                  } else if (refresh && message) setNotice(message);
                  if (refresh) void refreshCourse();
                }} />}
              <button className={waiting || webRevision ? s.secondary : s.primary} aria-label={taskHeading + (webRevision ? " · IDE · " : " · ") + claimAction} disabled={!webOpen || busy || claimBusy || Boolean(courseError)} aria-busy={issuing || undefined} aria-describedby={`claim-context-${assignment.assignment_id}`} onClick={() => void issueClaim(assignment.assignment_id)}>{webRevision && "IDE · "}{claimAction}</button>
              {assignment.accepted_at && webOpen && !courseError && <p className={s.muted}>IDE의 ‘내 실습’에서 같은 과제를 선택해 기존 작업을 이어갈 수 있습니다.</p>}
              {practice}
            </div>
            {guide && <div className={s.taskGuide}>
              <h4>실습 순서</h4>
              <ol>
                <li>{webRevision && assignment.practice_zip ? "브라우저 실습에서 문제를 읽고 Python 코드를 작성하세요." : webRevision ? "과제 안내에 따라 Python 답안을 준비하세요." : assignment.accepted_at ? "다른 PC에서는 새 연결 코드를 IDE에 입력하세요." : "수령 코드를 발급받아 Autograde IDE에 입력하세요."}</li>
                <li>{webRevision && assignment.practice_zip ? <>공개 예제를 실행하고 <strong>제출 전 확인하기</strong>를 누르세요.</> : webRevision ? <>코드를 실행해 출력이 예제와 일치하는지 확인하세요.</> : <>README를 읽고 <code>main.py</code>를 수정한 뒤 실행하세요.</>}</li>
                <li>{webRevision && assignment.practice_zip ? <>코드를 확인하고 <strong>이 코드로 공식 제출</strong>을 누르세요. 연습 결과는 성적에 반영되지 않습니다.</> : webRevision ? <>저장한 파일을 <strong>웹에서 공식 제출</strong>하거나 IDE에서 제출하세요.</> : <>{assignment.practice_zip && "연습 ZIP을 사용했다면 수정한 main.py를 과제 폴더에 옮기세요. "}IDE에서 <strong>공식 제출</strong>을 눌러야 채점됩니다.</>}</li>
              </ol>
            </div>}
          </article>;
        })}</div>{!activeData.overview.assignments.length ? <p data-recent-records className={s.empty}>공개된 과제가 없습니다. 교수자의 과제 공개를 기다려 주세요.</p> : !assignmentRows.length && <div data-recent-records className={s.empty}>
          <p>{activeData.overview.assignments_truncated || activeData.overview.latest_truncated ? "조회한 범위에서 이 조건에 해당하는 과제가 없습니다." : taskFilter === "completed" ? "아직 결과가 공개된 과제가 없습니다." : "선택한 조건에 해당하는 과제가 없습니다."}</p>
          <button className={s.secondary} onClick={() => {setTaskFilter("all"); assignmentFilterField.current?.focus();}}>필터 초기화</button>
        </div>}</section></>}
        {view !== "materials" && <details data-recent-records className={s.panel}>
          <summary className={s.historyHeading}>공식 제출 이력 <span>{activeData.overview.history_truncated && "최근 "}{activeData.overview.history.length}건</span></summary>
          <p className={s.muted}>버전을 열어 코드 정보와 공개된 평가 항목을 확인하세요. 자동 저장은 공식 제출에 포함되지 않습니다. 모든 시각은 한국 시간입니다.</p>
          {!activeData.overview.history.length && <p>아직 공식 제출한 기록이 없습니다.</p>}
          {activeData.overview.history.map(row => {
            const state = submissionState(row);
            return <details key={row.submission_id} id={`history-${row.submission_id}`} className={s.history}>
              <summary>
                <span className={s.historyTitle}>{`${assignmentLabel(row).label} · 버전 ${row.version}`}</span>
                <span className={s.historyResult}>{state.scored ? scoreText(row.score, row.max_score) : state.label}
                  {row.instructor_guidance && <small> · {row.instructor_guidance.acknowledged_at ? "교수자 피드백 확인" : "새 교수자 피드백"}</small>}
                </span>
                <time dateTime={row.received_at}>{timeText(row.received_at, "second")}</time>
              </summary>
              <ReceiptSummary row={row} history={activeData.overview.history} previous={false} />
              {sourceAction(row)}
              <SubmissionGuidance data={activeData} receipt={row} history stale={Boolean(courseError)} {...guidanceActions} />
              <ReceiptFeedback data={activeData} receipt={row} history stale={Boolean(courseError)} onDenied={feedbackDenied} />
            </details>;
          })}
          {activeData.overview.history_truncated && <p className={s.muted}>이전 버전은 <a href={`/courses/${selectedCourse}/results?kind=history&page=1${assignmentTarget ? "&assignment="+encodeURIComponent(assignmentTarget) : ""}`}>전체 제출 이력 페이지</a>에서 확인하세요.</p>}
        </details>}
      </>}</>}
      {student && <StudentPrivacy key={student.student_key} studentKey={student.student_key} sessionKey={boot.csrf}
        renewed={renewedSession.current === boot.csrf} visible={privacy === "visible"} settings={view === "privacy"}
        preferredCourse={selectedCourse} onOpenSettings={() => route("privacy")}
        onMutationStart={() => resumeBarrier.current.begin()} onMutationEnd={finishMutation} />}
      <footer className={s.footer}><span>Autograde · 학생 포털</span>{student ? <button className={s.quiet} onClick={() => route("privacy")}>정보 활용 설정</button> : <a href="/student/privacy">정보 활용 안내</a>}<span>공용 PC에서는 내려받은 파일을 지우고 로그아웃하세요. IDE를 사용했다면 함께 종료하세요.</span></footer>
    </main>
    </div>
  </div>;
}

function ReceiptSummary({ row, history, previous = true, pending }: { row: Receipt; history: Receipt[]; previous?: boolean; pending?: ReactNode }) {
  const state = submissionState(row);
  return <div className={s.receipt}>
    {pending}
    {!previous && state.tone === "error" && <p>{state.hint}</p>}
    <ol className={s.progress} aria-label="현재 제출 처리 단계">{stages.map((label, index) => <li key={label} data-active={index === state.stage} aria-current={index === state.stage ? "step" : undefined} data-complete={index < state.stage}><span>{label}</span></li>)}</ol>
    <dl className={s.scores}>
      <div><dt>{previous ? "이번 제출 점수" : `버전 ${row.version} 점수`}</dt>
        <dd>{state.scored ? scoreText(row.score, row.max_score) : "점수 미확정"}</dd>
        <ScoreChange receipt={row} history={history} />
      </div>
      {previous && <PreviousBest receipt={row} history={history} />}
    </dl>
    {!pending && <><p className={s.muted}>접수 {timeText(row.received_at, "second")} KST · 버전 {row.version}</p><p className={s.muted}>접수번호 <span className={s.mono}>{row.submission_id}</span></p></>}
    <details><summary>코드 버전 확인</summary><code className={s.mono}>{row.code_version}</code></details>
  </div>;
}
