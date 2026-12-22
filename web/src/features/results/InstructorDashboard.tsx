"use client";

import { courseLocationLabels } from "../../lib/courseLabel.ts";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { AppShell, PageHeading } from "../../components/InstructorUI";
import { ApiError, bootstrap, entryURL, progress, results, terminalError } from "../../lib/api/client";
import { ContractError, type Bootstrap, type ProgressSnapshot, type Results } from "../../lib/contracts/instructor";
import { availableModules } from "../registry";
import { selectedCourse, studentResultsURL } from "../navigation";
import { caseSelection, defaultQuery, filterKey, formatTime, pageURL, parseQuery, pollDelay, statusNames, statuses, type ResultsQuery, type Sort, type Status } from "./query";
import { AssignmentDownloadsLink, refreshPresentation, ResultsOverview, ResultsTable } from "./ResultsView";
import { CaseInsights } from "./CaseInsights";
import { GradingStatus } from "./GradingStatus";
import { assignmentLabels } from "./assignmentLabels";
import styles from "./dashboard.module.css";

type Failure = { message: string; requestId: string; code: string; terminal: boolean };
function failure(error: unknown): Failure {
  if (error instanceof ApiError) return { message: error.status === 401 ? "교수자 로그인이 필요합니다. 로그인 후 담당 수업을 다시 선택해 주세요." : error.code === "next_ui_disabled" ? "이 수업의 새 결과 화면 사용 설정을 확인해야 합니다. 교수자 포털에서 기존 결과를 확인하고, 운영자에게 수업별 화면 연결을 요청하세요." : error.message,
    requestId: error.requestId, code: error.code, terminal: terminalError(error) };
  if (error instanceof ContractError) return { message: error.message, requestId: "", code: "contract_mismatch", terminal: true };
  return { message: "서버에 연결하지 못했습니다. 마지막 확인 시각을 확인하고 연결 상태를 점검해 주세요.", requestId: "", code: "network_error", terminal: false };
}

export function InstructorDashboard() {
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
  const [paused, setPaused] = useState(false);
  const [bootEpoch, setBootEpoch] = useState(0);
  const [refreshEpoch, setRefreshEpoch] = useState(0);
  const studentSearch = useRef<HTMLInputElement>(null);
  const resultsPanel = useRef<HTMLElement>(null);
  const pendingCaseFocus = useRef<ResultsQuery | null>(null);
  const pendingCaseView = useRef<ResultsQuery | null>(null);
  const version = useRef<{ scope: string; value: string; watchKey?: string } | null>(null);
  const automaticRef = useRef(true);
  const pollControl = useRef<() => void>(() => {});
  const viewKey = JSON.stringify([course, query]);
  const visibleData = data?.key === viewKey ? data.value : null;
  const live = data?.key === viewKey ? data.live : undefined;
  const grading = live?.grading_progress || visibleData?.grading_progress;
  const lastSuccess = visibleData && live?.version === visibleData.version ? live.server_time : visibleData?.server_time || "";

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
    version.current = null;
    const params = new URLSearchParams(window.location.search); const initial = parseQuery(params);
    pendingCaseView.current = initial.caseFilter ? initial : null;
    setQuery(initial); setStudentInput(initial.student); setCourse(params.get("course_key") || "");
    bootstrap(controller.signal).then(value => {
      if (!alive || controller.signal.aborted) return;
      if (!availableModules(value.capabilities).some(m => m.id === "results")) {
        throw new ApiError(404, "next_ui_disabled", "새 현황 화면이 허용되지 않았습니다.");
      }
      const requested = params.get("course_key");
      if (requested && !value.courses.some(c => c.course_key === requested)) {
        throw new ApiError(404, "course_not_available", "요청한 수업에 접근할 수 없습니다. 기존 교수자 화면에서 담당 수업을 확인해 주세요.");
      }
      setIdentity(value); setCourse(requested || value.courses[0]?.course_key || ""); setLoading(false);
    }).catch(err => { if (alive && (!controller.signal.aborted || timedOut)) { setError(failure(err)); setLoading(false); } })
      .finally(() => { clearTimeout(timeout); if (alive) setBooting(false); });
    return () => { alive = false; controller.abort(); clearTimeout(timeout); };
  }, [bootEpoch]);

  useEffect(() => {
    if (!identity || !course) return;
    window.history.replaceState(null, "", pageURL(course, query));
    const scope = `${course}:${filterKey(query)}`;
    if (version.current?.scope !== scope) version.current = null;
    if (version.current && version.current.watchKey !== viewKey) version.current.watchKey = undefined;
    let alive = true; let inFlight = false; let stopped = false; let failures = 0;
    let controller: AbortController | null = null; let timer: ReturnType<typeof setTimeout> | undefined;
    if (version.current?.watchKey !== viewKey) setChanged(false);
    setError(null); setLoading(true);
    setData(previous => previous?.key === viewKey ? previous : null);
    const available = () => document.visibilityState !== "hidden" && navigator.onLine;
    const schedule = () => { if (alive && !stopped && automaticRef.current && available()) timer = setTimeout(load, pollDelay(failures)); };
    const load = async () => {
      if (!alive || stopped || inFlight || !available()) { if (alive) { setPaused(!available()); setLoading(false); } return; }
      setPaused(false); inFlight = true; controller = new AbortController(); const current = controller;
      let timedOut = false; const timeout = setTimeout(() => { timedOut = true; current.abort(); }, 15000);
      try {
        // Poll only the aggregate for the current page. The list and its
        // version stay paired until the instructor chooses to replace them.
        if (version.current?.watchKey === viewKey) {
          const expected = version.current.value;
          try {
            const snapshot = await progress(course, query.assignment, current.signal);
            if (!alive || current.signal.aborted) return;
            setData(previous => previous?.key === viewKey ? { ...previous, live: snapshot } : previous);
            setChanged(snapshot.version !== expected);
            setError(null); failures = 0;
            return;
          } catch (err) {
            if (!alive || (current.signal.aborted && !timedOut)) return;
            // A server rollback may no longer understand progress_only.
            if (!(err instanceof ApiError && err.status === 400 && ["invalid_query", "invalid_request"].includes(err.code))) throw err;
            version.current = { scope, value: expected };
          }
        }
        const response = await results(course, query, current.signal, version.current?.scope === scope ? version.current.value : undefined);
        if (!alive || current.signal.aborted) return;
        if (response.course_key !== course || response.page !== query.page) throw new ContractError();
        version.current = { scope, value: response.version, watchKey: response.grading_progress ? viewKey : undefined };
        setData({ key: viewKey, value: response });
        setChanged(false); setError(null); failures = 0;
      } catch (err) {
        if (!alive || (current.signal.aborted && !timedOut)) return;
        if (err instanceof ApiError && err.code === "result_set_changed") {
          stopped = true; setChanged(true); setError(null);
        } else {
          const next = failure(err); setError(next); failures++;
          if (next.terminal) { stopped = true; setData(null); setIdentity(null); version.current = null; }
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
  }, [identity, course, query, refreshEpoch, viewKey]);

  function navigate(next: ResultsQuery, destination = course) {
    // Back from a test group restores the exact search that led to it. Polls,
    // retries and pagination continue to replace the current history item.
    if (next.caseFilter !== query.caseFilter) window.history.pushState(null, "", pageURL(destination, next));
    setQuery(next);
  }
  function changeCourse(key: string) {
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
  const activeCourse = selectedCourse(identity?.courses, course);
  const authURL = entryURL(course, query.assignment, query.caseFilter);
  const selectedCase = caseSelection(query.caseFilter);
  const classicParams = new URLSearchParams({legacy: "1"});
  if (query.assignment) classicParams.set("assignment_id", query.assignment);
  if (query.caseFilter) {
    classicParams.set("case_filter", query.caseFilter);
    if (query.student) classicParams.set("student", query.student);
    if (query.sort !== "recent") classicParams.set("sort", query.sort);
    if (query.page > 1) classicParams.set("page", String(query.page));
  }
  if (query.status !== "all") classicParams.set("status", query.status);
  const classicURL = activeCourse ? `/courses/${activeCourse.course_key}/instructor/submissions?${classicParams}` : "/instructor";
  const refreshState = refreshPresentation({ changed, paused, automatic, failed: Boolean(error), loading, lastSuccess });
  const hasFilters = query.assignment !== defaultQuery.assignment || query.status !== defaultQuery.status ||
    query.student !== defaultQuery.student || query.sort !== defaultQuery.sort || query.page !== defaultQuery.page;

  const courseLabels = courseLocationLabels(identity?.courses || []);
  const currentCourse = selectedCourse(identity?.courses, course);
  const studentResultsHref = studentResultsURL(currentCourse);
  return (
    <AppShell testId="dashboard" course={currentCourse} courseLabel={courseLabels.get(course)} section="results" portalNavigation={identity?.portal_navigation} resultsEnabled={identity?.capabilities.includes("results.read")}>
      <PageHeading
        title="제출·채점 현황"
        description="학생별 최신 제출 점수와 이전 최고점을 구분해 확인합니다."
      />

      {error && (
        <section role="alert" data-testid="api-error" className={styles.error}>
          <h2>{error.terminal ? "접근을 확인해 주세요" : "연결을 확인해 주세요"}</h2>
          <p>{error.message}</p>
          {error.requestId && <p className={styles.requestId}>문의용 요청 ID: {error.requestId}</p>}
          <div className={styles.messageActions}>
            {error.code !== "next_ui_disabled" && (error.terminal || !identity) && (
              <a data-testid="auth-entry" className={styles.button} href={authURL}>
                교수자 인증
              </a>
            )}
            {!identity && !error.terminal && (
              <button onClick={() => setBootEpoch(n => n + 1)}>다시 연결</button>
            )}
            {identity && !error.terminal && <button onClick={refresh}>다시 조회</button>}
            <a className={styles.inlineLink} href="/instructor">교수자 포털</a>
          </div>
        </section>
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

      {identity && (
        <>
          <section className={styles.context} aria-label="수업 선택">
            <label htmlFor="course-select">교과목 · 분반</label>
            <select
              id="course-select"
              data-testid="course-select"
              value={course}
              onChange={e => changeCourse(e.target.value)}
              disabled={!identity.courses.length}
            >
              {!identity.courses.length && <option value="">허용된 수업 없음</option>}
              {identity.courses.map(c => (
                <option key={c.course_key} value={c.course_key}>
                  {courseLabels.get(c.course_key)}
                </option>
              ))}
            </select>
            <span className={styles.identity}>
              {identity.principal.display_name || "교수자"} · {identity.principal.mode === "shared" ? "공유 인증" : "개인 인증"}
            </span>
          </section>

          {!course && (
            <p className={styles.notice}>
              새 화면에 허용된 담당 수업이 없습니다. 기존 관리 화면에서 수업과 권한을 확인해 주세요.
            </p>
          )}

          {course && (
            <>
              {visibleData && (
                <ResultsOverview summary={visibleData.summary} assignmentLabel={assignmentLabel} stale={changed} />
              )}

              <section className={styles.results} aria-label="학생 결과" ref={resultsPanel}>
                <div className={styles.sectionHeading}>
                  <h2>과제별 제출 현황</h2>
                  <p>접수·채점 대기는 0점이 아닙니다.</p>
                  {studentResultsHref && (
                    <a className={styles.button} href={studentResultsHref} data-testid="student-results">
                      학생별 과제 결과
                    </a>
                  )}
                </div>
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
                  <label>
                    제출 상태
                    <select
                      data-testid="status-select"
                      value={query.status}
                      onChange={e => changeFilters({ status: e.target.value as Status })}
                    >
                      {statuses.map(s => <option key={s} value={s}>{statusNames[s]}</option>)}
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
                  <strong>목록 조건</strong> {assignmentLabel} · {statusNames[query.status]}
                  {selectedCase && <> · {selectedCase.index && `테스트 ${selectedCase.index} `}{selectedCase.label}</>}
                  {query.student && <> · 학생 검색: <strong>{query.student}</strong></>}
                  {visibleData && <span>조건에 맞는 결과 <strong>{visibleData.total.toLocaleString("ko-KR")}건</strong></span>}
                  {hasFilters && <button type="button" data-testid="reset-filters" className={`${styles.secondary} ${styles.resetFilters}`} onClick={resetFilters}>필터 초기화</button>}
                  <AssignmentDownloadsLink courseKey={course} assignment={selectedAssignment} />
                </p>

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
                </div>

                {grading && visibleData && (
                  <GradingStatus progress={grading} asOf={live?.server_time || visibleData.server_time}
                    scope={assignmentLabel} changed={changed} inactive={paused || Boolean(error) || !automatic}
                    operations={Boolean(identity.portal_navigation?.some(group => group.items.some(item => item.href === "/instructor/operations")))}
                    pendingView={query.status === "pending" && !query.caseFilter && !query.student && !changed}
                    onPending={showPending} />
                )}
                {changed && (
                  <div role="status" data-testid="update-notice" className={styles.notice}>
                    <strong>목록이 변경되었습니다.</strong>
                    <span> {visibleData && "읽는 중인 결과를 유지했습니다. "}최신 목록은 첫 페이지부터 다시 확인해 주세요.</span>
                    <button type="button" onClick={applyLatest}>최신 결과 반영</button>
                  </div>
                )}

                {visibleData && selectedAssignment && (
                  <CaseInsights
                    insights={visibleData.case_insights}
                    courseKey={visibleData.course_key}
                    assignmentId={selectedAssignment.ready ? selectedAssignment.assignment_id : undefined}
                    active={query.caseFilter}
                    onSelect={selectCase}
                  />
                )}
                <div aria-busy={loading} className={styles.tableArea} data-result-list tabIndex={-1}>
                  {loading && !visibleData ? (
                    <p role="status" className={styles.loading}>제출 결과를 불러오고 있습니다…</p>
                  ) : visibleData ? (
                    <ResultsTable rows={visibleData.rows} assignments={visibleData.assignments}
                      courseKey={visibleData.course_key} studentResultsHref={studentResultsHref} caseIndex={selectedCase?.index} />
                  ) : !error && !changed ? (
                    <p className={styles.loading}>연결되면 결과를 표시합니다.</p>
                  ) : null}
                </div>

                <footer className={styles.pagination}>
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
                </footer>
              </section>
            </>
          )}
        </>
      )}

      <footer className={styles.footnote}>
        <details className={styles.helpDetails}>
          <summary>점수 안내·화면 도움말</summary>
          <p>접수·채점 대기·오류는 0점이 아닙니다. 이전 최고점은 현재 제출을 제외한 결과입니다. 평가 항목·코드는 제출 이력에서 확인하세요.</p>
          {identity && <a href={classicURL}>기존 제출·채점 화면 열기</a>}
        </details>
        {identity?.principal.mode === "personal" ? <p>공용 기기에서는 <a href="/instructor/account">내 계정·로그아웃</a>에서 접속을 종료하세요.</p> : <p>공유 인증을 사용한 공용 PC에서는 사용 후 모든 브라우저 창을 종료하세요.</p>}
      </footer>
    </AppShell>
  );
}
