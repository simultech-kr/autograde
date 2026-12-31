"use client";

import { courseLocationLabels } from "../../lib/courseLabel.ts";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { AppShell, PageHeading } from "../../components/InstructorUI";
import { ApiError, bootstrap, entryURL, progress, results, terminalError } from "../../lib/api/client";
import { ContractError, type Bootstrap, type Course, type ProgressSnapshot, type Results } from "../../lib/contracts/instructor";
import { availableModules } from "../registry";
import { CourseHelp, CourseNotice, CourseStart, coursePicker } from "../CourseNotice";
import { hasAccountPage, selectedCourse, selectionIssue, studentResultsURL } from "../navigation";
import { caseSelection, defaultQuery, filterKey, formatTime, pageURL, parseQuery, pollDelay, statusNames, statuses, type ResultsQuery, type Sort, type Status } from "./query";
import { AssignmentDownloadsLink, refreshPresentation, ResultsOverview, ResultsTable } from "./ResultsView";
import { CaseInsights } from "./CaseInsights";
import { GradingStatus } from "./GradingStatus";
import { assignmentLabels } from "./assignmentLabels";
import { guidanceFollowupURL } from "./downloads";
import styles from "./dashboard.module.css";

type Failure = {
  message: string; requestId: string; code: string; terminal: boolean;
  unavailable?: "assignment" | "course";
};
// Choosing a single assignment scopes the monitor. A narrower search, a
// drill-down or manual ordering is a reading task and must keep its position.
function monitorPage(query: ResultsQuery) {
  return query.page === 1 && query.sort === "recent" && query.status === "all" && !query.student && !query.caseFilter;
}

function readingResults(search: HTMLInputElement | null) {
  return Boolean(document.activeElement?.closest("[data-result-list], [data-case-insights]") ||
    (search && document.activeElement === search) || document.getSelection()?.isCollapsed === false);
}

function failure(error: unknown, resultsQuery?: ResultsQuery): Failure {
  // A deleted assignment must not send a signed-in teacher back through
  // /entry with the same unusable assignment_id and case_filter.
  if (error instanceof ApiError && error.status === 404 &&
      (error.code === "course_not_available" || (resultsQuery && error.code === "not_found"))) {
    const assignment = Boolean(resultsQuery?.assignment);
    return {
      message: assignment ? "과제가 삭제되었거나 현재 이 분반에서 조회할 수 없습니다. 전체 과제에서 다시 선택해 주세요."
        : "현재 조회할 수 있는 담당 수업을 다시 확인해 주세요.",
      requestId: error.requestId, code: error.code, terminal: true, unavailable: assignment ? "assignment" : "course",
    };
  }
  if (error instanceof ApiError) return { message: error.status === 401 ? "교수자 로그인이 필요합니다. 로그인 후 담당 수업을 다시 선택해 주세요." : error.code === "next_ui_disabled" ? "이 수업의 새 결과 화면 사용 설정을 확인해야 합니다. 교수자 포털에서 기존 결과를 확인하고, 운영자에게 수업별 화면 연결을 요청하세요." : error.message,
    requestId: error.requestId, code: error.code, terminal: terminalError(error) };
  if (error instanceof ContractError) return { message: error.message, requestId: "", code: "contract_mismatch", terminal: true };
  return { message: "서버에 연결하지 못했습니다. 마지막 확인 시각을 확인하고 연결 상태를 점검해 주세요.", requestId: "", code: "network_error", terminal: false };
}

// Only the course overview knows the invitation roster and release windows.
// Zero active enrollments is not evidence that the teacher skipped the CSV.
function setupHelp(course: Course, results: Results) {
  if (results.total || results.rows.length) return null;
  if (course.status === "archived")
    return <CourseHelp testId="results-archived" course={course} links={["home"]} title="보관된 분반입니다"
      description="이 분반에서 조회할 수 있는 학생별 제출 결과가 없습니다. 다른 분반의 결과는 상단에서 분반을 전환해 확인하세요." />;
  if (course.status === "preparation")
    return <CourseHelp testId="results-preparation" course={course} links={["home", "settings"]} title="수업 운영 전입니다"
      description="수업 개요에서 명단과 운영 상태를 확인하세요. 수업 운영을 시작하면 학생이 분반에 참여할 수 있습니다." />;
  if (course.status !== "active") return null;
  if (!results.summary.active_students)
    return <CourseHelp testId="results-no-students" course={course} links={["home", "students"]} title="수강이 연결된 학생이 없습니다"
      description="수업 개요에서 등록 명단과 수강 연결 현황을 확인하세요. 학생이 본인 확인과 수강 연결을 마치면 제출 현황에 표시됩니다." />;
  if (!results.assignments.length)
    return <CourseHelp testId="results-no-assignments" course={course} links={["assignments", "home"]} title="제출 현황을 볼 과제가 없습니다"
      description="과제의 검증 결과와 공개 일정을 확인하세요. 과제가 공개되면 아직 제출하지 않은 학생도 목록에 표시됩니다." />;
  return null;
}

export function InstructorDashboard({onSession}: {onSession?: (value: Bootstrap) => void}) {
  const [identity, setIdentity] = useState<Bootstrap | null>(null);
  const [course, setCourse] = useState("");
  const [query, setQuery] = useState<ResultsQuery>(defaultQuery);
  const [studentInput, setStudentInput] = useState("");
  const [data, setData] = useState<{ key: string; value: Results; live?: ProgressSnapshot } | null>(null);
  const [error, setError] = useState<Failure | null>(null);
  const [loading, setLoading] = useState(true);
  const [booting, setBooting] = useState(true);
  const [changed, setChanged] = useState(false);
  const [automatic, setAutomatic] = useState(true);
  const [follow, setFollow] = useState(false);
  const [reading, setReading] = useState(false);
  const [paused, setPaused] = useState(false);
  const [bootEpoch, setBootEpoch] = useState(0);
  const [refreshEpoch, setRefreshEpoch] = useState(0);
  const studentSearch = useRef<HTMLInputElement>(null);
  const resultsPanel = useRef<HTMLElement>(null);
  const pendingCaseFocus = useRef<ResultsQuery | null>(null);
  const pendingCaseView = useRef<ResultsQuery | null>(null);
  const version = useRef<{ scope: string; value: string; watchKey?: string; guidance?: string } | null>(null);
  const automaticRef = useRef(true);
  const followRef = useRef(false);
  const pollControl = useRef<() => void>(() => {});
  const viewKey = JSON.stringify([course, query]);
  const visibleData = data?.key === viewKey ? data.value : null;
  const live = data?.key === viewKey ? data.live : undefined;
  const grading = live?.grading_progress || visibleData?.grading_progress;
  const lastSuccess = visibleData && live?.version === visibleData.version ? live.server_time : visibleData?.server_time || "";
  const guidanceEnabled = identity?.capabilities.includes("results.guidance");
  const guidanceUnavailable = query.status === "guidance_pending" && !guidanceEnabled;
  const unavailable = !!error?.unavailable;

  useEffect(() => {
    if (!follow) return;
    const sync = () => setReading(readingResults(studentSearch.current));
    sync();
    document.addEventListener("focusin", sync);
    document.addEventListener("focusout", sync);
    document.addEventListener("selectionchange", sync);
    return () => {
      document.removeEventListener("focusin", sync);
      document.removeEventListener("focusout", sync);
      document.removeEventListener("selectionchange", sync);
    };
  }, [follow]);

  // Give a count opened from assignment detail (or a test button) a useful
  // landing position. Do not move the page on background refresh or search.
  useEffect(() => {
    if (pendingCaseView.current !== query || !visibleData) return;
    pendingCaseView.current = null;
    const panel = resultsPanel.current?.querySelector<HTMLElement>("[data-case-insights]");
    const list = resultsPanel.current?.querySelector<HTMLElement>("[data-result-list]");
    if (panel && list && list.getBoundingClientRect().top + 240 > window.innerHeight) {
      panel.scrollIntoView?.({ block: "start" });
    }
  }, [query, visibleData]);

  // Case buttons unmount during a scoped request. Restore keyboard focus only
  // for that action, never during polling, history navigation or a later search.
  useEffect(() => {
    if (!pendingCaseFocus.current) return;
    if (pendingCaseFocus.current !== query || !identity || error || changed || paused) {
      pendingCaseFocus.current = null;
      return;
    }
    if (!visibleData) return;
    pendingCaseFocus.current = null;
    if (document.activeElement !== document.body) return;
    const selector = query.caseFilter ? '[data-case-filter][aria-pressed="true"], [data-case-filter=""]' : '[data-case-filter]';
    const button = resultsPanel.current?.querySelector<HTMLButtonElement>(selector);
    (button || resultsPanel.current?.querySelector<HTMLElement>("[data-result-list]"))?.focus();
  }, [query, visibleData, identity, error, changed, paused]);

  // Reauthenticate after history restoration: do not redisplay a previous user's data.
  useEffect(() => {
    const restore = (event: PageTransitionEvent) => { if (event.persisted) { setIdentity(null); setData(null); setBootEpoch(n => n + 1); } };
    const history = () => { setIdentity(null); setData(null); setBootEpoch(n => n + 1); };
    window.addEventListener("pageshow", restore); window.addEventListener("popstate", history);
    return () => { window.removeEventListener("pageshow", restore); window.removeEventListener("popstate", history); };
  }, []);

  useEffect(() => {
    const controller = new AbortController(); let alive = true;
    let timedOut = false;
    const timeout = setTimeout(() => { timedOut = true; controller.abort(); }, 15000);
    setBooting(true); setLoading(true); setError(null); setData(null); setIdentity(null);
    followRef.current = false; setFollow(false);
    version.current = null;
    const params = new URLSearchParams(window.location.search); const initial = parseQuery(params);
    pendingCaseView.current = initial.caseFilter ? initial : null;
    setQuery(initial); setStudentInput(initial.student); setCourse(params.get("course_key") || "");
    bootstrap(controller.signal).then(value => {
      if (!alive || controller.signal.aborted) return;
      onSession?.(value);
      if (!availableModules(value.capabilities).some(m => m.id === "results")) {
        throw new ApiError(404, "next_ui_disabled", "새 현황 화면이 허용되지 않았습니다.");
      }
      const requested = params.get("course_key");
      const issue = selectionIssue(value.courses, params, "results");
      if (issue === "course") {
        // The signed-in menu is valid, but the requested course is not.
        // Keep the switcher usable without loading the first course.
        setIdentity(value); setCourse(""); setLoading(false);
        setError(failure(new ApiError(404, "course_not_available", "")));
        return;
      }
      if (issue === "assignment") {
        setError({message: "과제 링크를 확인할 수 없습니다. 전체 과제에서 다시 선택해 주세요.",
          terminal: true, code: "invalid_query", requestId: "", unavailable: "assignment"});
      }
      setIdentity(value); setCourse(requested || value.courses[0]?.course_key || ""); setLoading(false);
    }).catch(err => { if (alive && (!controller.signal.aborted || timedOut)) { setError(failure(err)); setLoading(false); } })
      .finally(() => { clearTimeout(timeout); if (alive) setBooting(false); });
    return () => { alive = false; controller.abort(); clearTimeout(timeout); };
  }, [bootEpoch, onSession]);

  useEffect(() => {
    // A bookmarked guidance filter must not silently broaden into all students
    // if this installation no longer supports private feedback.
    if (!identity || !course || guidanceUnavailable || unavailable) return;
    window.history.replaceState(null, "", pageURL(course, query));
    const scope = `${course}:${filterKey(query)}`;
    if (version.current?.scope !== scope) version.current = null;
    if (version.current && version.current.watchKey !== viewKey) version.current.watchKey = undefined;
    let alive = true; let inFlight = false; let stopped = false; let failures = 0;
    let activity = identity.capabilities.includes("results.activity");
    let controller: AbortController | null = null; let timer: ReturnType<typeof setTimeout> | undefined;
    if (version.current?.watchKey !== viewKey) setChanged(false);
    setError(null); setLoading(true);
    setData(previous => previous?.key === viewKey ? previous : null);
    const available = () => document.visibilityState !== "hidden" && navigator.onLine;
    // Check the DOM again after the request. A teacher may have begun reading
    // or typing while the server was assembling the next page.
    const canFollow = () => followRef.current && automaticRef.current && available() && monitorPage(query) &&
      !studentSearch.current?.value && !readingResults(studentSearch.current);
    const schedule = () => { if (alive && !stopped && automaticRef.current && available()) timer = setTimeout(load, pollDelay(failures)); };
    const load = async () => {
      if (!alive || stopped || inFlight || !available()) { if (alive) { setPaused(!available()); setLoading(false); } return; }
      setPaused(false); inFlight = true; controller = new AbortController(); const current = controller;
      let timedOut = false; const timeout = setTimeout(() => { timedOut = true; current.abort(); }, 15000);
      let pending: ProgressSnapshot | undefined;
      const retain = (snapshot: ProgressSnapshot) => {
        setData(previous => previous?.key === viewKey ? { ...previous, live: snapshot } : previous);
        setChanged(snapshot.version !== version.current?.value);
      };
      try {
        // Watch the aggregate first. Only opt-in monitoring can replace the
        // pinned list and its version together after a change.
        if (version.current?.watchKey === viewKey) {
          const expected = version.current.value;
          try {
            const snapshot = await progress(course, query.assignment, current.signal, query.status === "guidance_pending", activity);
            if (!alive || current.signal.aborted) return;
            if (snapshot.version !== expected && canFollow()) {
              pending = snapshot;
            } else if (snapshot.version !== expected || snapshot.guidance_version === version.current?.guidance) {
              retain(snapshot);
              setError(null); failures = 0;
              return;
            }
            // Only feedback badges changed. Re-read this page with its existing
            // version, so an intervening submission still triggers a conflict.
          } catch (err) {
            if (!alive || (current.signal.aborted && !timedOut)) return;
            // A server rollback may no longer understand progress_only.
            if (!(err instanceof ApiError && err.status === 400 && ["invalid_query", "invalid_request"].includes(err.code))) throw err;
            activity = false;
            version.current = { scope, value: expected };
          }
        }
        const pinned = !pending && version.current?.scope === scope ? version.current.value : undefined;
        const response = await results(course, query, current.signal, pinned, activity).catch(err => {
          // A deployment can roll back between bootstrap and the initial read.
          if (!activity || current.signal.aborted || !(err instanceof ApiError) || err.status !== 400 ||
              !["invalid_query", "invalid_request"].includes(err.code)) throw err;
          activity = false;
          return results(course, query, current.signal, pinned);
        });
        if (!alive || current.signal.aborted) return;
        if (response.course_key !== course || response.page !== query.page) throw new ContractError();
        if (pending && !canFollow()) {
          retain(pending); setError(null); failures = 0;
          return;
        }
        version.current = { scope, value: response.version, guidance: response.guidance_version,
          watchKey: response.grading_progress ? viewKey : undefined };
        setData({ key: viewKey, value: response });
        setChanged(false); setError(null); failures = 0;
      } catch (err) {
        if (!alive || (current.signal.aborted && !timedOut)) return;
        if (pending) retain(pending);
        if (err instanceof ApiError && err.code === "result_set_changed") {
          stopped = !version.current?.watchKey; setChanged(true); setError(null);
        } else {
          const next = failure(err, query); setError(next); failures++;
          if (next.terminal) {
            stopped = true; setData(null); version.current = null;
            if (next.unavailable !== "assignment") setIdentity(null);
          }
        }
      } finally {
        clearTimeout(timeout); inFlight = false;
        if (alive) { setLoading(false); schedule(); }
      }
    };
    const visibility = () => {
      clearTimeout(timer); setPaused(!available());
      if (!available()) controller?.abort(); else if (automaticRef.current) void load();
    };
    pollControl.current = () => {
      clearTimeout(timer);
      if (automaticRef.current) void load(); else controller?.abort();
    };
    document.addEventListener("visibilitychange", visibility); window.addEventListener("online", visibility); window.addEventListener("offline", visibility);
    void load();
    return () => { alive = false; controller?.abort(); clearTimeout(timer); pollControl.current = () => {}; document.removeEventListener("visibilitychange", visibility); window.removeEventListener("online", visibility); window.removeEventListener("offline", visibility); };
  }, [identity, course, query, refreshEpoch, viewKey, guidanceUnavailable, unavailable]);

  function navigate(next: ResultsQuery, destination = course) {
    // Back from a test group restores the exact search that led to it. Polls,
    // retries and pagination continue to replace the current history item.
    if (destination !== course || next.assignment !== query.assignment || next.caseFilter !== query.caseFilter)
      window.history.pushState(null, "", pageURL(destination, next));
    setQuery(next);
  }
  function changeCourse(key: string) {
    followRef.current = false; setFollow(false);
    version.current = null; setData(null); setError(null); setCourse(key); navigate(defaultQuery, key); setStudentInput("");
  }
  function changeFilters(patch: Partial<ResultsQuery>) {
    navigate({ ...query, ...patch, page: 1 });
  }
  function selectCase(caseFilter: string) {
    const next = { ...query, caseFilter, page: 1 };
    if (caseFilter) { setStudentInput(""); next.student = ""; next.status = "all"; }
    pendingCaseFocus.current = next;
    pendingCaseView.current = next.caseFilter ? next : null;
    navigate(next);
  }
  function resetFilters() { navigate(defaultQuery); setStudentInput(""); studentSearch.current?.focus(); }
  function clearSearch() {
    changeFilters({ student: "", status: "all", caseFilter: "" });
    setStudentInput("");
    studentSearch.current?.focus();
  }
  function firstPage() {
    navigate({ ...query, page: 1 });
    resultsPanel.current?.querySelector<HTMLElement>("[data-result-list]")?.focus();
  }
  function refresh() { setRefreshEpoch(n => n + 1); }
  function applyLatest() { version.current = null; setData(null); setQuery(q => ({ ...q, page: 1 })); }
  function showPending() {
    version.current = null; setData(null); setStudentInput("");
    navigate({ ...query, student: "", caseFilter: "", status: "pending", page: 1 });
  }
  function search(event: FormEvent<HTMLFormElement>) { event.preventDefault(); changeFilters({ student: studentInput.trim() }); }
  const assignments = visibleData?.assignments || [];
  const unknownAssignment = query.assignment && !assignments.some(a => a.assignment_id === query.assignment);
  const selectedAssignment = assignments.find(a => a.assignment_id === query.assignment);
  const labels = assignmentLabels(assignments);
  const assignmentLabel = query.assignment ? labels.get(query.assignment) || "선택한 과제" : "전체 과제";
  const selectedLabel = selectedAssignment && assignmentLabel + (selectedAssignment.ready ? "" : " · 비공개");
  const activeCourse = selectedCourse(identity?.courses, course);
  const authURL = entryURL(course, query.assignment, query.caseFilter);
  const selectedCase = caseSelection(query.caseFilter);
  const classicParams = new URLSearchParams({legacy: "1"});
  if (query.assignment) classicParams.set("assignment_id", query.assignment);
  const dropsGuidanceFilter = guidanceUnavailable;
  if (query.caseFilter) {
    classicParams.set("case_filter", query.caseFilter);
    if (query.student) classicParams.set("student", query.student);
    if (query.sort !== "recent") classicParams.set("sort", query.sort);
    if (!dropsGuidanceFilter && query.page > 1) classicParams.set("page", String(query.page));
  }
  if (query.status !== "all" && !dropsGuidanceFilter) classicParams.set("status", query.status);
  const classicURL = activeCourse ? `/courses/${activeCourse.course_key}/instructor/submissions?${classicParams}` : "/instructor";
  const refreshState = refreshPresentation({ changed, paused, automatic, failed: Boolean(error), loading, lastSuccess });
  const hasFilters = query.assignment !== defaultQuery.assignment || query.status !== defaultQuery.status ||
    query.student !== defaultQuery.student || query.sort !== defaultQuery.sort || query.page !== defaultQuery.page;
  const canMonitor = monitorPage(query) && !studentInput;
  const followStatus = !automatic ? "자동 확인을 켜면 새 제출을 목록에 반영할 수 있습니다."
    : !canMonitor ? "검색·상태·테스트 필터 없이 최근 제출순 첫 페이지에서만 자동 반영할 수 있습니다."
    : !follow ? "새 제출 자동 반영을 켜면 최근 제출순 첫 페이지가 자동으로 바뀝니다."
    : paused ? "연결되면 보이는 탭에서 자동 반영을 재개합니다."
    : error ? "연결을 확인한 뒤 새 결과를 반영합니다."
    : reading ? "목록 유지 중 · 선택을 해제하고 목록 밖을 누르면 다음 확인 때 반영합니다."
    : "자동 반영 중 · 약 5초마다 확인하고 새 제출과 채점 결과를 반영합니다.";

  const courseLabels = courseLocationLabels(identity?.courses || []);
  const currentCourse = selectedCourse(identity?.courses, course);
  const setup = visibleData && currentCourse && !changed && !error && !paused
    ? setupHelp(currentCourse, visibleData) : null;
  const showFilters = !setup || hasFilters || Boolean(studentInput);
  const empty = changed || error || paused ? null : visibleData && visibleData.total > 0 && query.page > 1 ? (
    <CourseHelp testId="results-page-missing" title="이 페이지에 표시할 결과가 없습니다"
      description="조회 범위를 벗어났습니다. 현재 과제와 검색 조건을 유지한 채 첫 페이지로 이동할 수 있습니다.">
      <button type="button" onClick={firstPage}>첫 페이지 보기</button>
    </CourseHelp>
  ) : query.student || query.status !== "all" || query.caseFilter ? (
    <CourseHelp testId="results-no-matches" title="표시할 결과가 없습니다"
      description="현재 검색 조건에 맞는 학생이 없습니다. 과제와 정렬 순서를 유지하고 학생 검색, 제출 상태와 테스트 필터를 해제할 수 있습니다.">
      <button type="button" onClick={clearSearch}>검색 조건 해제</button>
    </CourseHelp>
  ) : undefined;
  const studentResultsHref = studentResultsURL(currentCourse);
  const followupHref = identity?.capabilities.includes("results.guidance.followup") &&
    currentCourse?.status === "active" && query.assignment && selectedAssignment?.ready && !selectedAssignment.followup_unavailable
    ? guidanceFollowupURL(course, selectedAssignment.assignment_id) : null;
  // The composer operates across pages. A narrower search or an outdated
  // snapshot must never expand into a larger set of students on navigation.
  const batchTotal = identity?.capabilities.includes("results.guidance.batch") && currentCourse?.status === "active" &&
    query.caseFilter && query.status === "all" && !query.student && !studentInput.trim() &&
    !changed && !loading && !error && !paused && visibleData &&
    visibleData.rows.some(row => row.assignment_ready && row.can_write_guidance &&
      (!row.instructor_guidance || visibleData.total > visibleData.rows.length))
    ? visibleData.total : undefined;
  return (
    <AppShell testId="dashboard" course={currentCourse} courseLabel={courseLabels.get(course)} section="results" identity={identity} courseLabels={courseLabels} onCourseChange={changeCourse} resultsEnabled={identity?.capabilities.includes("results.read")}
      assignmentContext={visibleData && selectedAssignment?.ready && !changed && !error
        ? { course_key: visibleData.course_key, assignment_id: selectedAssignment.assignment_id } : undefined}>
      <PageHeading
        title="제출·채점 현황"
        description="학생별 최신 제출 점수와 이전 최고점을 구분해 확인합니다."
      />

      {error && (
        <CourseNotice title={error.unavailable === "assignment" ? "과제 결과를 열 수 없습니다" :
            error.unavailable === "course" ? "분반을 열 수 없습니다" :
            error.terminal ? "접근을 확인해 주세요" : "연결을 확인해 주세요"}
          message={error.code === "access_denied" ? "현재 계정으로 이 분반의 결과를 볼 수 없습니다. 담당 수업을 확인하거나 기관 관리자에게 권한을 요청하세요." : error.message}
          requestId={error.requestId}>
          {error.unavailable === "assignment" && (
            <a data-testid="recover-assignment" href={pageURL(course, defaultQuery)}>이 분반 전체 과제 보기</a>
          )}
          {error.unavailable ? (
            <a data-testid="recover-course" href={coursePicker(identity, "results")}>담당 분반 다시 선택</a>
          ) : error.code === "access_denied" ? (
            <a data-testid="auth-entry" href="/instructor">담당 수업 확인</a>
          ) : <>
            {!identity && !error.terminal && <button onClick={() => setBootEpoch(n => n + 1)}>다시 연결</button>}
            {identity && !error.terminal && <button onClick={refresh}>다시 조회</button>}
            {error.code !== "next_ui_disabled" && (error.terminal || !identity) && (
              <a data-testid="auth-entry" href={authURL}>교수자 인증</a>
            )}
            <a href="/instructor">교수자 포털</a>
          </>}
        </CourseNotice>
      )}

      {booting && (
        <section className={styles.notice}>
          <p role="status">교수자 접근 권한을 확인하고 있습니다…</p>
          <a data-testid="auth-entry" className={styles.button} href={authURL}>
            교수자 인증
          </a>
          <p className={styles.helpText}>
            처음 접속하거나 인증 창이 표시되지 않으면 교수자 인증을 선택해 주세요.
          </p>
        </section>
      )}

      {!identity && !booting && !error && (
        <section className={styles.notice}>
          <h2>교수자 인증</h2>
          <p>기존 교수자 계정으로 인증한 후 담당 수업을 확인할 수 있습니다.</p>
          <a data-testid="auth-entry" className={styles.button} href={authURL}>
            교수자 인증
          </a>
        </section>
      )}

      {identity && !unavailable && (
        <>
          {!course && <CourseStart identity={identity} section="results" />}

          {course && guidanceUnavailable && (
            <div role="status" className={styles.notice} data-testid="guidance-unavailable">
              이 서버에서 요청한 피드백 필터를 사용할 수 없습니다. 과제와 학생 검색 조건을 유지하고 전체 상태를 조회할 수 있습니다.
              <button type="button" onClick={() => changeFilters({ status: "all" })}>전체 상태 보기</button>
            </div>
          )}
          {course && !guidanceUnavailable && (
            <>
              {visibleData && (
                <ResultsOverview summary={visibleData.summary} assignmentLabel={assignmentLabel} stale={changed} />
              )}

              <section className={styles.results} aria-label="학생 결과" ref={resultsPanel}>
                <div className={styles.sectionHeading}>
                  <h2>과제별 제출 현황</h2>
                  <p>접수·채점 대기는 0점이 아닙니다.</p>
                  {followupHref && (
                    <a className={styles.assignmentDownloadsLink} href={followupHref} data-testid="guidance-followup"
                      target="_blank" rel="noopener noreferrer"
                      aria-label={`피드백 이후 변화 · ${assignmentLabel} 전체 · 새 탭에서 열기`}
                      title="선택한 과제 전체의 피드백과 재제출 결과를 새 탭에서 확인합니다.">
                      피드백 이후 변화<span aria-hidden="true">&nbsp;↗</span>
                    </a>
                  )}
                  {studentResultsHref && (
                    <a className={styles.button} href={studentResultsHref} data-testid="student-results">
                      학생별 과제 결과
                    </a>
                  )}
                </div>
                {setup}
                {showFilters && <>
                <form data-testid="filter-form" aria-label="학생 결과 필터" className={styles.filters} onSubmit={search}>
                  <label>
                    실습 과제
                    <select
                      data-testid="assignment-select"
                      value={query.assignment}
                      onChange={e => changeFilters({ assignment: e.target.value, caseFilter: "" })}
                    >
                      <option value="">전체 과제</option>
                      {unknownAssignment && (
                        <option value={query.assignment}>선택한 과제 · 조회 대기</option>
                      )}
                      {assignments.map(a => (
                        <option key={a.assignment_id} value={a.assignment_id}>
                          {labels.get(a.assignment_id)}{!a.ready ? " · 비공개" : ""}
                        </option>
                      ))}
                    </select>
                  </label>
                  {/* Native select exposes the complete option to assistive technology, even when clipped. */}
                  {selectedLabel && <p className={styles.selectedAssignment} data-testid="assignment-selection"
                    aria-hidden="true">{selectedLabel}</p>}
                  <label>
                    제출 상태
                    <select
                      data-testid="status-select"
                      value={query.status}
                      aria-describedby={query.status === "guidance_pending" ? "guidance-scope" : undefined}
                      onChange={e => changeFilters({ status: e.target.value as Status })}
                    >
                      {statuses.map(s => s === "guidance_pending" && !guidanceEnabled ? null :
                        <option key={s} value={s}>{statusNames[s]}</option>)}
                    </select>
                  </label>
                  <label>
                    정렬
                    <select
                      data-testid="sort-select"
                      value={query.sort}
                      onChange={e => changeFilters({ sort: e.target.value as Sort })}
                    >
                      <option value="recent">최근 제출 우선</option>
                      <option value="student">학생 순</option>
                      <option value="assignment">과제 순</option>
                    </select>
                  </label>
                  <label className={styles.search}>
                    학생 검색
                    <input
                      ref={studentSearch}
                      data-testid="student-search"
                      type="search"
                      maxLength={100}
                      placeholder="학번 또는 이름"
                      value={studentInput}
                      onChange={e => setStudentInput(e.target.value)}
                    />
                  </label>
                  <button data-testid="apply-filters" type="submit" className={styles.secondary}>
                    검색
                  </button>
                </form>

                <p className={styles.filterScope} data-testid="filter-scope">
                  <span className={styles.filterDescription}>
                    <strong>목록 조건</strong> {!selectedLabel && assignmentLabel + " · "}{statusNames[query.status]}
                    {selectedCase && <> · {selectedCase.index && `테스트 ${selectedCase.index} `}{selectedCase.label}</>}
                    {query.student && <> · 학생 검색: <strong>{query.student}</strong></>}
                    {visibleData && <span>조건에 맞는 결과 <strong>{visibleData.total.toLocaleString("ko-KR")}건</strong></span>}
                  </span>
                  {hasFilters && <span className={styles.filterActions}>
                    <button type="button" data-testid="reset-filters" className={styles.secondary} onClick={resetFilters}>필터 초기화</button>
                    <AssignmentDownloadsLink courseKey={course} assignment={selectedAssignment} />
                  </span>}
                </p>
                {query.status === "guidance_pending" && (
                  <p className={styles.filterScope} id="guidance-scope">
                    각 과제의 최신 제출에 공개한 피드백 중 학생이 아직 확인 응답을 보내지 않은 건만 표시합니다.
                    확인 응답이 없어도 학생이 내용을 읽었을 수 있습니다.
                  </p>
                )}
                </>}

                <div className={styles.liveBar}>
                  <p data-testid="last-success" role="status" aria-atomic="true" data-tone={refreshState.tone}>
                    <span className={styles.connectionDot} aria-hidden="true" />
                    <strong>{refreshState.label}</strong>
                    <span className={styles.lastTime}>
                      {lastSuccess ? `마지막 확인 ${formatTime(lastSuccess)}` : "아직 확인되지 않음"}
                    </span>
                  </p>
                  <div className={styles.liveActions}>
                    <label className={styles.toggle}>
                      <input
                        data-testid="poll-toggle"
                        type="checkbox"
                        checked={automatic}
                        onChange={e => {
                          automaticRef.current = e.target.checked;
                          setAutomatic(e.target.checked);
                          pollControl.current();
                        }}
                      />
                      자동 확인
                    </label>
                    {visibleData?.grading_progress && (
                      <label className={styles.toggle}>
                        <input
                          type="checkbox"
                          data-testid="live-results-toggle"
                          aria-describedby="live-results-status"
                          checked={follow}
                          disabled={!follow && (!automatic || !canMonitor)}
                          onChange={e => {
                            followRef.current = e.target.checked;
                            setFollow(e.target.checked);
                            if (e.target.checked && changed) pollControl.current();
                          }}
                        />
                        새 제출 자동 반영
                      </label>
                    )}
                    <button
                      type="button"
                      data-testid="refresh-results"
                      className={styles.secondary}
                      onClick={refresh}
                      disabled={loading || changed}
                    >
                      {loading ? "확인 중…" : "새로고침"}
                    </button>
                  </div>
                  {visibleData?.grading_progress && (
                    <p id="live-results-status" data-testid="live-results-status" className={styles.liveHint} role="status">
                      {followStatus}
                    </p>
                  )}
                </div>

                {grading && visibleData && (
                  <GradingStatus courseKey={visibleData.course_key} progress={grading} asOf={live?.server_time || visibleData.server_time}
                    scope={assignmentLabel} changed={changed} inactive={paused || Boolean(error) || !automatic}
                    operations={Boolean(identity.portal_navigation?.some(group => group.items.some(item => item.href === "/instructor/operations")))}
                    pendingView={query.status === "pending" && !query.caseFilter && !query.student && !changed}
                    onPending={showPending} />
                )}
                {changed && (
                  <div role="status" data-testid="update-notice" className={styles.notice}>
                    <strong>목록이 변경되었습니다.</strong>
                    <span> {visibleData && "읽는 중인 결과를 유지했습니다. "}
                      {follow && automatic && canMonitor ? "자동 반영을 기다리거나 지금 반영하세요." : "최신 목록은 첫 페이지부터 다시 확인해 주세요."}
                    </span>
                    <button type="button" onClick={applyLatest}>최신 결과 반영</button>
                  </div>
                )}

                {visibleData && selectedAssignment && (
                  <CaseInsights
                    insights={visibleData.case_insights}
                    courseKey={visibleData.course_key}
                    assignmentId={selectedAssignment.ready ? selectedAssignment.assignment_id : undefined}
                    batchTotal={batchTotal}
                    previousAsOf={changed ? formatTime(visibleData.server_time) : undefined}
                    active={query.caseFilter}
                    onSelect={selectCase}
                  />
                )}
                {!setup && <div aria-busy={loading} className={styles.tableArea} data-result-list tabIndex={-1}>
                  {loading && !visibleData ? (
                    <p role="status" className={styles.loading}>제출 결과를 불러오고 있습니다…</p>
                  ) : visibleData ? (
                    <ResultsTable rows={visibleData.rows} assignments={visibleData.assignments} query={query} empty={empty}
                      snapshotAt={changed || error || paused ? visibleData.server_time : undefined}
                      courseKey={visibleData.course_key} studentResultsHref={studentResultsHref} caseIndex={selectedCase?.index} />
                  ) : !error && !changed ? (
                    <p className={styles.loading}>연결되면 결과를 표시합니다.</p>
                  ) : null}
                </div>}

                {(!visibleData || visibleData.rows.length > 0) && <footer className={styles.pagination}>
                  <span>
                    {visibleData
                      ? `학생 × 과제 ${visibleData.total.toLocaleString("ko-KR")}건 · ${visibleData.page.toLocaleString("ko-KR")} / ${Math.max(1, Math.ceil(visibleData.total / visibleData.page_size)).toLocaleString("ko-KR")}페이지`
                      : "목록 확인 대기"}
                  </span>
                  <div>
                    <button
                      data-testid="previous-page"
                      className={styles.secondary}
                      disabled={loading || changed || query.page <= 1}
                      onClick={() => setQuery(q => ({ ...q, page: q.page - 1 }))}
                    >
                      이전
                    </button>
                    <button
                      data-testid="next-page"
                      className={styles.secondary}
                      disabled={loading || changed || !visibleData || query.page * visibleData.page_size >= visibleData.total}
                      onClick={() => setQuery(q => ({ ...q, page: q.page + 1 }))}
                    >
                      다음
                    </button>
                  </div>
                </footer>}
              </section>
            </>
          )}
        </>
      )}

      <footer className={styles.footnote}>
        <details className={styles.helpDetails}>
          <summary>점수 안내·화면 도움말</summary>
          <p>접수·채점 대기·오류는 0점이 아닙니다. 이전 최고점은 현재 제출을 제외한 결과입니다. 평가 항목·코드는 제출 이력에서 확인하세요.</p>
          {activeCourse && !unavailable && <a href={classicURL}>기존 제출·채점 화면 열기{dropsGuidanceFilter && " · 피드백 확인 대기 필터 해제"}</a>}
        </details>
        {identity && (hasAccountPage(identity.portal_navigation) ? <p>공용 기기에서는 사용 후 상단의 계정·포털에서 로그아웃하세요. <a href="/instructor/account">내 계정</a></p> : <p>공용 PC에서는 사용 후 모든 브라우저 창을 종료하세요.</p>)}
      </footer>
    </AppShell>
  );
}
