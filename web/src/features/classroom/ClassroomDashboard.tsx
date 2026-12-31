"use client";

import { courseLocationLabels } from "../../lib/courseLabel.ts";
import { useEffect, useRef, useState } from "react";
import { AppShell, PageHeading } from "../../components/InstructorUI";
import { ApiError } from "../../lib/api/client";
import { classroom, classroomBootstrap, classroomDetail, classroomEntry, classroomURL, type CommandRequest } from "../../lib/api/classroom";
import { ContractError, type Bootstrap } from "../../lib/contracts/instructor";
import { parseClassroom, type ClassroomDetail, type ClassroomSnapshot, type ClassroomStudent } from "../../lib/contracts/classroom";
import { activityLabel, connectionLabels, displayTime, stableStudents, submissionLabel, submissionScore, needsAttention, noMatch, receiptGroup, rosterTotals, type SubmissionFilter, type AttentionFilter } from "./presentation";
import { assignmentLabels } from "../results/assignmentLabels";
import { availableModules } from "../registry";
import { RoomStart, CourseHelp, CourseNotice, CourseStart, coursePicker } from "../CourseNotice";
import { assignmentResultsURL, hasAccountPage, selectedCourse, selectionIssue } from "../navigation";
import { initialFocus, snapshotFocus, hasReceipt, type ClassroomFocus } from "./receiptFocus";
import { ClassroomControls } from "./ClassroomControls";
import { ClassroomScreenShare } from "./ClassroomScreenShare";
import styles from "./classroom.module.css";

type Stream = "connecting" | "live" | "reconnecting" | "paused" | "denied";
type Failure = { message: string; terminal: boolean; unavailable?: "course" | "assignment" | "student"; requestId?: string; permissionDenied?: boolean; reauthTask?: string };
function failure(error: unknown, scope?: Failure["unavailable"]): Failure {
  if (error instanceof ApiError) {
    const { status, code, requestId } = error;
    if (status === 403 && (code === "classroom_disabled" || code === "access_denied"))
      return { message: "현재 계정에 실습 교실 조회 권한이 없습니다. 담당 수업을 확인하거나 기관 관리자에게 권한을 요청하세요.",
        terminal: true, permissionDenied: true, requestId };
    const missing = status === 404 && code === "not_found";
    if ((status === 404 && code === "course_not_available") || (missing && scope === "course"))
      return { message: "링크에서 수업을 확인할 수 없습니다. 담당 수업에서 분반을 다시 선택해 주세요.", terminal: true, unavailable: "course", requestId };
    if (scope === "assignment" && (missing || status === 400 && code === "invalid_query"))
      return { message: "이 분반에서 선택한 과제를 확인할 수 없습니다. 현재 열려 있는 과제를 다시 선택해 주세요.", terminal: true, unavailable: "assignment", requestId };
    if (scope === "student" && missing)
      return { message: "학생의 현재 기록을 확인할 수 없습니다. 교실에서 명단을 다시 확인해 주세요.", terminal: true, unavailable: "student", requestId };
    return { message: error.message, terminal: [401, 403, 404].includes(status), requestId };
  }
  return error instanceof ContractError ? { message: error.message, terminal: true }
    : { message: "서버에 연결하지 못했습니다. 연결 상태와 마지막 확인 시각을 점검해 주세요.", terminal: false };
}

function roomURL(course: string, assignment = "") {
  return `/app/classroom?${new URLSearchParams({ course_key: course, ...(assignment ? { assignment_id: assignment } : {}) })}`;
}

// The server uses UTC timestamps with up to six fractional digits. Date.parse
// alone accepts local times and silently moves e.g. 30 February into March.
function heartbeatTime(data: string): string | null {
  let time: unknown;
  try { time = JSON.parse(data)?.server_time; } catch { return null; }
  if (typeof time !== "string" || !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z$/.test(time)) return null;
  const parsed = Date.parse(time);
  return Number.isFinite(parsed) && new Date(parsed).toISOString().slice(0, 19) === time.slice(0, 19) ? time : null;
}

export function StudentCard({ student, onOpen }: { student: ClassroomStudent; onOpen: () => void }) {
  return <button className={`${styles.student} ${styles[student.connection.state]}`} aria-haspopup="dialog" onClick={onOpen} data-student={student.student_key}>
    <span className={styles.studentKey}>{student.student_key}</span>
    {student.student_name && <span className={styles.studentName}>{student.student_name}</span>}
    <span className={styles.connection}><span className={styles.dot} aria-hidden="true" />{connectionLabels[student.connection.state]}</span>
    <span className={styles.metric}><span aria-hidden="true">↗</span><span>{activityLabel(student.activity?.kind)}<small>{student.activity && displayTime(student.activity.received_at)}</small></span></span>
    <span className={styles.metric}><span aria-hidden="true">{student.submission.submitted ? "✓" : "○"}</span>{submissionLabel(student)}</span>
  </button>;
}

function SubmissionOverview({ student }: { student: ClassroomDetail["student"] }) {
  const { latest, previous_best: best } = student.submission;
  return <>
    <p className={styles.receiptStatus}>{submissionLabel(student)}</p>
    <dl className={styles.scores}>
      <div>
        <dt>최신 제출 점수</dt>
        <dd data-testid="classroom-current-score">{submissionScore(latest)}</dd>
        {latest && <dd className={styles.scoreNote}><time dateTime={latest.received_at}>{displayTime(latest.received_at)}</time></dd>}
      </div>
      <div>
        <dt>이전 최고점</dt>
        <dd data-testid="classroom-previous-best">{best
          ? <>{best.score} / {best.max_score}점<span className={styles.scoreNote}> · 최신 제출 제외</span></>
          : "공개된 이전 점수 없음"}</dd>
      </div>
    </dl>
    {student.submissions.length > 0 && <>
      <h3>제출 이력{student.submissions.length >= 20 && " · 최근 20건"}</h3>
      <ol className={styles.attempts}>
        {student.submissions.map((s, index) => (
          <li key={s.submission_id}>
            <div>
              <strong>{index === 0 ? "최신" : index === 1 ? "직전" : `${index}회 전`}</strong>
              <time dateTime={s.received_at}>{displayTime(s.received_at)}</time>
            </div>
            <div>
              <strong>{submissionScore(s)}</strong>
              {s.status_label && <span>{s.status_label}</span>}
            </div>
            {s.code_version
              ? <details><summary>코드 버전 보기</summary><code>{s.code_version}</code></details>
              : <span>코드 버전 기록 없음</span>}
          </li>
        ))}
      </ol>
    </>}
    <details className={styles.storage}>
      <summary>서버 코드 보관 · {student.code_storage.state === "receipt_recorded" ? "제출 접수 기록 있음" : "접수 기록 없음"}</summary>
      <p>{student.code_storage.message}</p>
    </details>
  </>;
}

export function ClassroomDashboard({onSession}: {onSession?: (value: Bootstrap) => void}) {
  const [identity, setIdentity] = useState<Bootstrap | null>(null), [course, setCourse] = useState(""), [assignment, setAssignment] = useState("");
  const [data, setData] = useState<ClassroomSnapshot | null>(null), [error, setError] = useState<Failure | null>(null), [stream, setStream] = useState<Stream>("connecting");
  const [filter, setFilter] = useState<SubmissionFilter>("all"), [search, setSearch] = useState("");
  const [focus, setFocus] = useState<ClassroomFocus>(null);
  const readEntry = useRef(false);
  const outdated = useRef<HTMLParagraphElement>(null);
  const searchBox = useRef<HTMLInputElement>(null);
  const rosterFilter = useRef<HTMLSelectElement>(null);
  const selected = focus && focus !== "stale" ? focus.student : null;
  const receipt = focus && focus !== "stale" ? focus.receipt : undefined;
  const [attention, setAttention] = useState<AttentionFilter>("all");
  const [detail, setDetail] = useState<ClassroomDetail | null>(null), [detailError, setDetailError] = useState(""), [tab, setTab] = useState("overview");
  const [boot, setBoot] = useState(0), [refresh, setRefresh] = useState(0);
  const [detailRefresh, setDetailRefresh] = useState(0);
  const commandIntents = useRef(new Map<string, CommandRequest>());
  const dialog = useRef<HTMLDialogElement>(null), lastButton = useRef<HTMLButtonElement | null>(null);
  const validData = data?.course_key === course && data.selected_assignment_id === (assignment || null) ? data : null;
  const assignmentNames = assignmentLabels(validData?.assignments || []);
  const selectedLabel = assignmentNames.get(assignment);
  const picker = useRef<HTMLSelectElement>(null);
  const fullTitle = useRef<HTMLParagraphElement>(null);
  useEffect(() => {
    const select = picker.current, title = fullTitle.current;
    if (!select || !title || !selectedLabel || typeof ResizeObserver === "undefined") return;
    // Native selects do not report the width of the clipped option. Keep the
    // wrapped copy when the field cannot display the title and its deadline.
    const measure = document.createElement("canvas").getContext("2d");
    if (!measure) return;
    const update = () => {
      const style = getComputedStyle(select);
      measure.font = style.font;
      const padding = parseFloat(style.paddingLeft) + parseFloat(style.paddingRight);
      const arrow = 2 * parseFloat(style.fontSize);
      title.hidden = measure.measureText(selectedLabel).width + padding + arrow <= select.clientWidth;
    };
    const resize = new ResizeObserver(update);
    resize.observe(select);
    document.fonts?.addEventListener("loadingdone", update);
    update();
    return () => {
      resize.disconnect();
      document.fonts?.removeEventListener("loadingdone", update);
    };
  }, [selectedLabel]);
  const selectedCard = validData?.students.find(s => s.student_key === selected);
  const scopedDetail = detail?.course_key === course && detail.selected_assignment_id === (assignment || null) && detail.student.student_key === selected ? detail.student : null;
  const validDetail = scopedDetail && JSON.stringify(scopedDetail.submission) === JSON.stringify(selectedCard?.submission) ? scopedDetail : null;

  const waitingForReceipt = !!receipt && (!validDetail || !!detailError || stream !== "live");
  const unavailable = !!error?.unavailable;

  useEffect(() => {
    const restore = () => {
      // An explicit same-page #submission link is a fresh, one-shot request.
      // A history entry whose fragment was already consumed cannot reopen it.
      readEntry.current = false;
      setData(null); setDetail(null); setFocus(null); setIdentity(null);
      setSearch(""); setAttention("all"); setFilter("all"); setBoot(n => n + 1);
    };
    const show = (event: PageTransitionEvent) => { if (event.persisted) restore(); };
    window.addEventListener("pageshow", show);
    window.addEventListener("popstate", restore);
    return () => { window.removeEventListener("pageshow", show); window.removeEventListener("popstate", restore); };
  }, []);
  useEffect(() => {
    const controller = new AbortController(); let alive = true;
    setError(null); setIdentity(null); setData(null); commandIntents.current.clear();
    const timeout = setTimeout(() => controller.abort(), 15000);
    const params = new URLSearchParams(window.location.search);
    if (!readEntry.current) {
      readEntry.current = true;
      setFocus(initialFocus(params, window.location.hash));
      if (window.location.hash) window.history.replaceState(window.history.state, "", window.location.pathname + window.location.search);
    }
    classroomBootstrap(controller.signal).then(value => {
      if (!alive) return;
      onSession?.(value);
      const requested = params.get("course_key") || "";
      if (!availableModules(value.capabilities).some(module => module.id === "classroom")) throw new ApiError(403, "classroom_disabled", "교실 조회 권한이 없습니다.");
      const issue = selectionIssue(value.courses, params, "classroom");
      if (issue === "course") {
        setIdentity(value); setCourse(""); setAssignment(""); setFocus(null);
        setError(failure(new ApiError(404, "course_not_available", "")));
        return;
      }
      setCourse(requested || value.courses[0]?.course_key || "");
      const task = params.get("assignment_id") || "";
      if (issue === "assignment") {
        setIdentity(value); setAssignment(""); setFocus(null);
        setError(failure(new ApiError(400, "invalid_query", ""), "assignment"));
        return;
      }
      setAssignment(task); setIdentity(value);
    }).catch(error => { if (alive) setError(failure(error)); }).finally(() => clearTimeout(timeout));
    return () => { alive = false; clearTimeout(timeout); controller.abort(); };
  }, [boot, onSession]);

  useEffect(() => {
    if (!identity || !course || unavailable) return;
    let alive = true, source: EventSource | null = null, controller: AbortController | null = null, timer: ReturnType<typeof setTimeout> | undefined;
    let watchdog: ReturnType<typeof setTimeout> | undefined, attempts = 0, stopped = false, generation = 0;
    window.history.replaceState(null, "", roomURL(course, assignment));
    const available = () => navigator.onLine !== false && !document.hidden;
    const clear = () => { generation++; source?.close(); source = null; controller?.abort(); clearTimeout(timer); clearTimeout(watchdog); };
    const scope = assignment ? "assignment" : "course";
    let confirmed = "";
    const terminal = (err: unknown) => {
      const next = failure(err, scope);
      if (err instanceof ApiError && err.status === 401 && confirmed) next.reauthTask = confirmed;
      stopped = true; clear(); setData(null); setDetail(null); setFocus(null); setStream("denied"); setError(next);
      if (next.unavailable !== "assignment") setIdentity(null);
    };
    const apply = (value: ClassroomSnapshot) => {
      if (value.course_key !== course || value.selected_assignment_id !== (assignment || null)) throw new ContractError();
      confirmed = assignment;
      setData(old => {
        if (old?.course_key !== course || old.selected_assignment_id !== value.selected_assignment_id) return value;
        const snapshot = old.version === value.version ? old : value;
        const time = Date.parse(value.server_time) > Date.parse(old.server_time) ? value.server_time : old.server_time;
        return snapshot.server_time === time ? snapshot : { ...snapshot, server_time: time };
      });
      setFocus(current => snapshotFocus(current, value));
      setError(null);
    };
    const retry = () => {
      clear();
      if (!alive || stopped) return;
      setStream(available() ? "reconnecting" : "paused");
      clearTimeout(timer); if (available()) timer = setTimeout(connect, Math.min(30000, 1000 * 2 ** Math.min(attempts++, 5)));
    };
    const pulse = () => { clearTimeout(watchdog); watchdog = setTimeout(retry, 45000); };
    const connect = async () => {
      if (!alive || stopped || !available()) { if (alive && !stopped) setStream("paused"); return; }
      clear(); const token = generation; controller = new AbortController(); const current = controller;
      const timeout = setTimeout(() => current.abort(), 15000);
      try {
        const response = await classroom(course, assignment, current.signal);
        if (!alive || token !== generation) return;
        apply(response);
        if (!window.EventSource) { setStream("reconnecting"); timer = setTimeout(connect, 5000); return; }
        source = new EventSource(classroomURL(course, assignment, "/events"));
        source.addEventListener("snapshot", event => {
          if (!alive || token !== generation) return;
          try { apply(parseClassroom(JSON.parse((event as MessageEvent).data))); attempts = 0; setStream("live"); pulse(); }
          catch (error) { terminal(error); }
        });
        source.addEventListener("heartbeat", event => {
          if (!alive || token !== generation) return;
          const time = heartbeatTime((event as MessageEvent).data);
          if (!time) return;
          // The clock advances independently of the version. Keep an idle
          // class's wait filters current without forcing a student detail read.
          setData(old => old?.course_key === course && old.selected_assignment_id === (assignment || null) &&
            Date.parse(time) > Date.parse(old.server_time) ? { ...old, server_time: time } : old);
          setStream("live"); pulse();
        });
        source.addEventListener("access_revoked", event => {
          if (!alive || token !== generation) return;
          // The transport closes on either lost access or a removed resource.
          // Discard the old snapshot immediately in both cases.
          let code: unknown;
          try { code = JSON.parse((event as MessageEvent).data)?.error?.code; }
          catch { /* An unknown event always requires fresh authorization. */ }
          const status = code === "instructor_auth_required" ? 401 : 403;
          terminal(code === "not_found" ? new ApiError(404, "not_found", "")
            : new ApiError(status, "access_revoked", "교수자 세션 또는 수업 권한이 변경되었습니다. 다시 인증해 주세요."));
        });
        source.onerror = () => { if (alive && token === generation) retry(); }; pulse();
      } catch (err) {
        if (!alive || token !== generation) return;
        const next = failure(err, scope); if (next.terminal) terminal(err); else { setError(next); retry(); }
      } finally { clearTimeout(timeout); }
    };
    const visibility = () => { clear(); if (!stopped && alive) { if (available()) void connect(); else setStream("paused"); } };
    document.addEventListener("visibilitychange", visibility); window.addEventListener("online", visibility); window.addEventListener("offline", visibility);
    setStream("connecting"); setError(null); void connect();
    return () => { alive = false; clear(); document.removeEventListener("visibilitychange", visibility); window.removeEventListener("online", visibility); window.removeEventListener("offline", visibility); };
  }, [identity, course, assignment, refresh, unavailable]);

  useEffect(() => {
    if (!selected || !validData || stream === "denied") { setDetail(null); return; }
    const controller = new AbortController(); let alive = true;
    const timeout = setTimeout(() => controller.abort(), 15000);
    if (!receipt) setDetailError("");
    classroomDetail(course, assignment, selected, controller.signal).then(value => {
      if (!alive) return;
      if (value.course_key !== course || value.selected_assignment_id !== (assignment || null) || value.student.student_key !== selected) throw new ContractError();
      if (receipt && !hasReceipt(value.student, receipt)) {
        setFocus(current => current === focus ? "stale" : current);
        setDetail(null);
        return;
      }
      setDetailError(""); setDetail(value);
    }).catch(err => { if (alive) {
      const next = failure(err, "student"); setDetailError(next.message);
      if (next.terminal) {
        setDetail(null); setFocus(null); setData(null); setError(next);
        if (next.unavailable !== "student") setIdentity(null);
      }
    } }).finally(() => clearTimeout(timeout));
    return () => { alive = false; controller.abort(); clearTimeout(timeout); };
  }, [course, assignment, focus, selected, receipt, validData?.version, stream === "denied", detailRefresh]);

  useEffect(() => {
    if (selected && dialog.current && !dialog.current.open) {
      if (receipt) lastButton.current = null;
      dialog.current.showModal();
    }
    if (!selected && dialog.current?.open) { dialog.current.close(); lastButton.current?.focus(); }
    if (focus === "stale" && outdated.current) {
      outdated.current.focus({ preventScroll: true });
      outdated.current.scrollIntoView?.({ block: "center" });
    }
  }, [selected, receipt, focus, identity]);
  const open = (student: string) => { lastButton.current = document.activeElement instanceof HTMLButtonElement ? document.activeElement : null; setTab("overview"); setDetail(null); setDetailError(""); setFocus({ student }); };
  function changeScope(key: string, task: string) {
    if (key === course && task === assignment) return;
    window.history.pushState(null, "", roomURL(key, task));
    setFocus(null); setDetail(null); setData(null); setAttention("all"); setFilter("all");
    if (key !== course) setSearch("");
    setError(null); setCourse(key); setAssignment(task);
  }
  function resetFilters() {
    setSearch(""); setAttention("all"); setFilter("all"); searchBox.current?.focus();
  }
  const attentionCount = validData?.students.filter(s => needsAttention(s, "attention", validData.server_time)).length || 0;
  const totals = rosterTotals(validData?.students || []);
  const needle = search.trim().toLocaleLowerCase("ko-KR");
  const students = stableStudents(validData?.students || []).filter(s =>
    (!needle || `${s.student_key} ${s.student_name}`.toLocaleLowerCase("ko-KR").includes(needle)) &&
    needsAttention(s, attention, validData?.server_time || "") &&
    (!assignment || filter === "all" || receiptGroup(s) === filter));
  const [emptyTitle, emptyHint] = noMatch(filter, totals, !!needle || attention !== "all" || stream !== "live" || !!error);
  function listMissing() {
    setAttention("all"); setSearch(""); setFilter("unsubmitted");
    rosterFilter.current?.focus();
  }
  const courseLabels = courseLocationLabels(identity?.courses || []);
  const currentCourse = selectedCourse(identity?.courses, course);
  const active = currentCourse?.status === "active";
  const controls = active && identity?.capabilities.includes("classroom.control");
  const gradedAssignment = validData?.assignments.find(a => a.assignment_id === assignment && a.delivery_mode === "bundle");
  const assignmentResults = gradedAssignment ? assignmentResultsURL(currentCourse, assignment) : null;
  const returnToResults = focus === "stale" ? assignmentResults : null;
  return <AppShell testId="classroom-dashboard" course={currentCourse} courseLabel={courseLabels.get(course)} section="classroom" identity={identity} courseLabels={courseLabels} onCourseChange={key => changeScope(key, "")} resultsEnabled={identity?.capabilities.includes("results.read")}
    assignmentContext={validData && gradedAssignment && !error
      ? { course_key: validData.course_key, assignment_id: gradedAssignment.assignment_id } : undefined}>
    <PageHeading title="실습 교실" description="학생의 IDE 연결 상태와 수업 활동, 공식 제출 여부를 확인합니다."
      label={controls && !unavailable ? "IDE 작업 요청 · 학생 확인 후 실행" : undefined} />
    {error && <CourseNotice title={error.unavailable === "course" ? "분반을 열 수 없습니다" :
        error.unavailable === "assignment" ? "과제를 열 수 없습니다" :
        error.unavailable === "student" ? "학생 정보를 열 수 없습니다" :
        error.terminal ? "접근을 확인해 주세요" : "연결을 확인해 주세요"}
      message={error.message} requestId={error.requestId}>
      {error.unavailable === "course" ? <a data-testid="recover-course" href={coursePicker(identity, "classroom")}>담당 분반 다시 선택</a>
        : error.unavailable === "assignment" ? <a data-testid="recover-assignment" href={roomURL(course)}>과제 다시 선택</a>
        : error.unavailable === "student" ? <a href={roomURL(course, assignment)}>학생 목록 확인</a>
        : error.permissionDenied ? <a href="/instructor">담당 수업 확인</a>
        : error.terminal ? <a href={classroomEntry(course, error.reauthTask)}>교수자 인증</a>
        : identity ? <button onClick={() => setRefresh(n => n + 1)}>다시 연결</button>
        : <button onClick={() => setBoot(n => n + 1)}>다시 조회</button>}
      {error.unavailable === "assignment" && <a data-testid="recover-course" href={coursePicker(identity, "classroom")}>담당 분반 다시 선택</a>}
    </CourseNotice>}
    {!identity && !error && <p role="status">교수자 접근 권한 확인 중… <a href={classroomEntry(course)}>교수자 인증</a></p>}
    {identity && !unavailable && !course && <CourseStart identity={identity} section="classroom" />}
    {identity && !unavailable && course && <>
      <section className={`${styles.filters} ${styles.assignmentPicker}`} aria-label="수업과 과제 선택">
        <label>공식 제출 확인 과제<select ref={picker} aria-label="공식 제출 확인 과제" disabled={validData?.assignments.length === 0} value={assignment} onChange={e => changeScope(course, e.target.value)}>
          <option value="">{validData && !validData.assignments.length ? "선택 가능한 과제 없음" : "과제 선택 · 전체 수업 활동"}</option>
          {!validData && assignment && <option value={assignment} disabled>과제 확인 중…</option>}
          {validData?.assignments.map(a => <option key={a.assignment_id} value={a.assignment_id}>{assignmentNames.get(a.assignment_id)}</option>)}
        </select></label>
        <div className={styles.pickerActions}>
          <button onClick={() => setRefresh(n => n + 1)}>다시 연결</button>
          {validData && !error && currentCourse &&
            <a data-testid="classroom-legacy" href={`/courses/${currentCourse.course_key}/instructor/classroom?legacy=1${assignment ? "&assignment_id=" + encodeURIComponent(assignment) : ""}`}>기본 실습 교실 열기</a>}
        </div>
        {selectedLabel && <p ref={fullTitle} className={styles.selectedAssignment} data-testid="classroom-assignment-selection"
          aria-hidden="true">{selectedLabel}</p>}
      </section>
      {hasAccountPage(identity.portal_navigation) && <p className={styles.footnote}>공용 기기에서는 사용 후 상단의 계정·포털에서 로그아웃하세요. <a href="/instructor/account">내 계정</a></p>}
      <div className={styles.live} data-stream={stream}>
        <div role="status">{stream === "live" ? "● 실시간 수신" : stream === "paused" ? "수신 일시 중단" : stream === "denied" ? "접근 종료" : "실시간 연결 확인 중"}</div>
        <span>마지막 확인: {displayTime(validData?.server_time)}</span>
      </div>
      {stream !== "live" && validData && <p className={styles.notice}>브라우저의 수신이 중단되었거나 재연결 중입니다. 카드는 마지막 확인 상태이며, 학생 IDE의 연결 종료를 뜻하지 않습니다.</p>}
      {focus === "stale" && <p ref={outdated} tabIndex={-1} role="status" className={styles.notice} data-testid="classroom-receipt-stale">
        선택한 제출을 최신 기록에서 확인할 수 없습니다. 재제출 여부를 확인하고 학생 카드를 다시 선택하세요.
        {returnToResults && <a className={styles.returnLink} href={returnToResults}>이 과제 최신 결과 보기</a>}
      </p>}
      {validData && <>
        {currentCourse && !error && <RoomStart course={currentCourse} emptyRoster={!validData.students.length}
          noTask={!validData.assignments.length} noRecipient={!!assignment && !totals.assigned} />}
        {validData.students.length > 0 && <>
        <div className={styles.summary} data-testid="classroom-counts">
          <span>수강생 <strong>{validData.summary.total}명</strong></span>
          <span>IDE 연결 <strong>{validData.summary.online}명</strong></span>
          <span>신호 지연 <strong>{validData.summary.stale}명</strong></span>
          <span>공식 제출 <strong>{assignment
            ? totals.assigned ? `${totals.submitted} / ${totals.assigned}명` : "대상 없음"
            : validData.assignments.length ? "과제 선택" : "과제 없음"}</strong></span>
        </div>
        {assignment && totals.assigned > 0 && <div className={styles.receiptTools} data-testid="room-receipts">
          <p>제출 대상 {totals.assigned}명 · 미제출 {totals.missing}명
            {totals.assigned < validData.students.length && <> · 배정 제외 {validData.students.length - totals.assigned}명</>}
          </p>
          {filter === "unsubmitted" && !needle && attention === "all"
            ? students.length > 0 && <button type="button" onClick={resetFilters}>전체 학생 보기</button>
            : totals.missing > 0 && <button type="button" onClick={listMissing}>미제출만 보기</button>}
          {active && !error && assignmentResults &&
            <a href={assignmentResults}>이 과제 채점 결과</a>}
        </div>}
        <div className={styles.filters}><label>학생 검색<input ref={searchBox} aria-label="학생 검색" value={search} onChange={e => setSearch(e.target.value)} placeholder="학번 또는 이름" /></label><label>제출 상태<select ref={rosterFilter} aria-label="제출 상태" value={filter} onChange={e => setFilter(e.target.value as SubmissionFilter)} disabled={!assignment || !totals.assigned}><option value="all">전체</option><option value="submitted">제출</option><option value="unsubmitted">미제출</option></select></label>
          <label>조치 필요<select aria-label="조치 필요" value={attention} onChange={e => setAttention(e.target.value as AttentionFilter)}><option value="all">전체 학생</option><option value="attention">조치 필요 {attentionCount}명</option><option value="connection">IDE 신호 지연·연결 끊김</option><option value="never_connected">연결 기록 없음</option><option value="grading_error" disabled={!assignment}>제출·채점 오류</option><option value="grading_wait" disabled={!assignment}>채점 접수 후 10분 이상 대기</option><option value="command">IDE 요청 실패·만료</option></select></label><span role="status">{students.length}명 · 학번순 고정</span></div>
        {attention !== "all" && <p className={styles.footnote}>마지막 서버 확인 상태를 기준으로 분류합니다. 요청 실패·만료는 최근 20개 요청 중 같은 작업·과제의 마지막 상태이며, 과제 선택 시 채점 상태도 확인합니다. 학생 카드에서 원인과 처리 결과를 확인하세요.</p>}
        <div className={styles.grid} aria-label="학생별 현재 상태">{students.map(s => <StudentCard key={s.student_key} student={s} onOpen={() => open(s.student_key)} />)}</div>
        {!students.length && <CourseHelp testId="room-no-matches" title={emptyTitle} description={emptyHint}>
          <button type="button" onClick={resetFilters}>검색·필터 초기화</button>
        </CourseHelp>}
        <p className={styles.footnote}>카드 선택 → 코드·제출 / 활동·분석 / IDE 요청. 접속 여부나 저장 횟수만으로 출석·집중도·성실도를 판단하지 않습니다.</p>
        </>}
      </>}
    </>}
    {identity && currentCourse && !unavailable && <dialog className={styles.dialog} ref={dialog} onCancel={() => setFocus(null)} onClose={() => setFocus(current => current === "stale" ? current : null)} aria-labelledby="classroom-student-title">
      <header className={styles.dialogHeader}>
        <div><h2 id="classroom-student-title">{receipt && !scopedDetail ? "선택한 제출 확인" : <>{selected} {selectedCard?.student_name}</>}</h2>
          {selectedCard && (!receipt || scopedDetail) && <p>{connectionLabels[selectedCard.connection.state]} · 마지막 신호 {displayTime(selectedCard.connection.last_seen_at)}</p>}
        </div>
        <button onClick={() => setFocus(null)} aria-label="학생 상세 닫기">닫기</button>
      </header>
      <nav className={styles.tabs} aria-label="학생 상세 메뉴">{[["overview", "코드·제출"], ["activity", "활동·분석"], ["control", "IDE 요청"]].map(([key, text]) => <button key={key} aria-pressed={tab === key} onClick={() => setTab(key)}>{text}</button>)}</nav>
      {assignment && (tab !== "control" || waitingForReceipt) &&
        <p className={styles.assignmentName}>{assignmentNames.get(assignment) || "선택한 과제"}</p>}
      {stream !== "live" && <p className={styles.notice}>실시간 수신 확인 중 · 마지막 확인 기록</p>}
      {detailError && selected && <p role="alert">{detailError} <button type="button" onClick={() => setDetailRefresh(n => n + 1)}>상세 다시 조회</button></p>}
      {!validDetail && !detailError && <p role="status">상세 기록을 확인하고 있습니다…</p>}
      {validDetail && tab === "overview" && <SubmissionOverview student={validDetail} />}
      {validDetail && tab === "activity" && <>
        <h3>관측된 수업 활동</h3><dl className={styles.facts}><dt>과제 열기</dt><dd>{validDetail.analysis.workspace_opened}회</dd><dt>파일 저장</dt><dd>{validDetail.analysis.file_saved}회</dd><dt>제출 시도</dt><dd>{validDetail.analysis.submission_started}회</dd><dt>제출 응답 확인</dt><dd>{validDetail.analysis.submission_finished}회 · 공식 접수와 별도</dd></dl><p>{validDetail.analysis.note}</p>
        <ol className={styles.history}>{validDetail.activities.map((a, i) => <li key={`${a.received_at}-${i}`}><span>{activityLabel(a.kind)}</span><time>{displayTime(a.received_at)}</time></li>)}</ol><p className={styles.footnote}>IDE가 보고한 수업 활동만 표시합니다. 다른 앱·키 입력·웹 검색·화면은 수집하지 않습니다.</p>
      </>}
      {waitingForReceipt && tab === "control" &&
        <p className={styles.notice}>최신 제출과 실시간 연결을 확인한 뒤 IDE 요청을 사용할 수 있습니다.</p>}
      {selected && identity && tab === "control" && <>
        {active && identity.capabilities.includes("classroom.screen_share") && currentCourse?.screen_share && stream !== "denied" &&
          (receipt ? <p className={styles.footnote}>화면 공유를 요청하려면 상세 창을 닫고 학생 카드를 직접 선택하세요.</p> :
            <ClassroomScreenShare key={JSON.stringify([course, selected, identity.csrf])} course={course} student={selected} csrf={identity.csrf} />)}
        <ClassroomControls key={JSON.stringify([course, selected, assignment, receipt?.id])}
          course={course} student={selected} assignment={assignment} assignmentNames={assignmentNames} csrf={identity.csrf}
          allowed={!!controls && stream !== "denied"}
          supported={!!scopedDetail?.controls.supported} actions={scopedDetail?.controls.actions || []} commands={scopedDetail?.commands || []}
          historyStale={!!detailError || !scopedDetail || scopedDetail.commands_version !== selectedCard?.commands_version}
          expectedSubmission={receipt?.id} waitingForReceipt={waitingForReceipt} intents={commandIntents.current}
          onReceiptChanged={() => { setFocus(current => current === focus ? "stale" : current); setDetail(null); setRefresh(n => n + 1); }}
          onCreated={() => setDetailRefresh(n => n + 1)}
          onDenied={err => { commandIntents.current.clear(); setFocus(null); setDetail(null); setData(null); setError(failure(err)); setIdentity(null); }} />
      </>}
    </dialog>}
  </AppShell>;
}
