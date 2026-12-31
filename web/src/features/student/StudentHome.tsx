import {assignmentLabel} from "../results/assignmentLabels.ts";
import { courseLocationLabels } from "../../lib/courseLabel.ts";
import {courseMeta, enrollmentGuide, pendingGuidance, timeText, scoreText, type Course, type LearningHome} from "./model";
import {useStudentListHistory} from "./useStudentListHistory";
import {learningTasks} from "./learningTasks";
import s from "./student.module.css";
import h from "./learningHome.module.css";

type Destination = "catalog" | "account" | "privacy" | "course" | "scores" | "materials";
export function StudentHome({courses, verified, google = false, busy, navigate, refresh, withdraw, home = null, homeLoading = false, homeError = "", refreshHome = refresh, now = Date.now(), navigationScope}: {
  navigationScope?: string;
  courses: Course[]; verified: boolean; google?: boolean; busy: boolean;
  home?: LearningHome | null; homeLoading?: boolean; homeError?: string; refreshHome?: () => void; now?:number;
  navigate: (view: Destination, course?: string, assignment?:string) => void; refresh: () => void; withdraw: (course: string) => void;
}) {
  const {option: filter, choose: setFilter, expanded, expand} = useStudentListHistory(navigationScope, "home", ["all", "work", "pending", "results", "closed", "guidance"]);
  const learning = courses.filter(course => course.enrolled), tasks = home ? learningTasks(home, courses, now) : [];
  const courseLabels = courseLocationLabels(courses);
  const repeatedTitles = new Set<string>(), seenTitles = new Set<string>();
  for (const task of tasks) {
    if (seenTitles.has(task.assignment.title)) repeatedTitles.add(task.assignment.title);
    seenTitles.add(task.assignment.title);
  }
  const pending = tasks.filter(task => pendingGuidance(task.receipt) > 0);
  const selected = filter === "guidance" ? pending : tasks.filter(task => filter === "all" || task.category === filter);
  const displayed = expanded ? selected : selected.slice(0, 6);
  const incomplete = home?.courses_truncated || home?.courses.some(item => item.overview.assignments_truncated || item.overview.latest_truncated);
  return <>
    {verified && learning.length > 0 && <section className={h.workbench} aria-labelledby="learning-tasks-heading">
      <div className={h.title}><div><h2 id="learning-tasks-heading">지금 확인할 실습</h2><p>지금 진행할 실습을 먼저, 마감이 가까운 순서로 표시합니다.</p></div><button className={s.quiet} disabled={homeLoading} onClick={refreshHome}>실습 상태 새로고침</button></div>
      {homeError && <div className={s.error} role="alert"><p>{homeError}</p>{home && <p>아래는 마지막 확인한 상태입니다.</p>}<button className={s.secondary} onClick={refreshHome}>다시 불러오기</button></div>}
      {homeLoading && !home && <p role="status" className={h.loading}>수업별 실습과 제출 상태를 확인하고 있습니다…</p>}
      {home && <>
        <div className={h.filters} aria-label="실습 상태 필터">
          {([["all","전체"],["work","진행 가능"],["pending","처리·공개 대기"],["results","결과 확인"],["closed","미제출 마감"]] as const).map(([value,label]) => <button key={value} aria-pressed={filter === value} onClick={() => setFilter(value)}>{label}<span>{value === "all" ? tasks.length : tasks.filter(task=>task.category === value).length}</span></button>)}
          {(pending.length > 0 || filter === "guidance") && <button aria-pressed={filter === "guidance"}
            onClick={() => setFilter("guidance")}>새 피드백이 있는 과제<span>{pending.length}</span></button>}
        </div>
        <ul className={h.tasks}>{displayed.map(task => {
          const count = pendingGuidance(task.receipt);
          const {heading, detail, label} = assignmentLabel(task.assignment);
          const action = count ? "교수자 피드백 보기" : task.action;
          return <li key={`${task.course.course_key}:${task.assignment.assignment_id}`}>
          <div className={h.taskInfo}><div className={h.meta}><span>{courseLabels.get(task.course.course_key)}</span><span className={s.badge} data-tone={task.tone}>{task.label}</span></div><h3>{heading}</h3>
            <p>{detail || (task.receiptOnly ? "마감 정보는 수업에서 확인" : task.assignment.due_at ? `마감 ${timeText(task.assignment.due_at)} KST` : "마감일 미설정")}
              {task.receipt && (task.category === "pending" ? ` · 공식 제출 v${task.receipt.version} 접수 ${timeText(task.receipt.received_at, "second")} KST` : ` · 제출 v${task.receipt.version}`)}
              {task.category === "results" && task.receipt?.published_at && task.receipt.state === "published" && ` · 이번 점수 ${scoreText(task.receipt.score,task.receipt.max_score)}`}
              {count > 0 && <strong> · 미확인 교수자 피드백 {count}건</strong>}
            </p>
          </div>
          <button data-task-course={task.course.course_key} data-task-assignment={task.assignment.assignment_id} className={task.category === "work" ? s.primary : s.secondary} aria-label={[label, repeatedTitles.has(task.assignment.title) && courseLabels.get(task.course.course_key), action].filter(Boolean).join(" · ")} onClick={() => navigate(task.destination, task.course.course_key, task.assignment.assignment_id)}>{action}<span aria-hidden="true">→</span></button>
        </li>;})}</ul>
        {!selected.length && <p className={h.empty}>{filter === "all" ? "현재 확인할 공개 실습이 없습니다. 아래에서 수업 자료를 확인할 수 있습니다." : filter === "guidance" ? "표시 중인 과제에 새 피드백이 없습니다. 전체 과제를 확인하려면 ‘전체’를 선택하세요." : "이 상태에 해당하는 실습이 없습니다."}</p>}
        {selected.length > 6 && <button className={s.quiet} onClick={() => expand(!expanded)}>{expanded ? "간단히 보기" : `실습 ${selected.length - 6}개 더 보기`}</button>}
        <p className={h.checked}>확인 {timeText(home.server_time)} KST · 화면을 보고 있을 때 30초마다 갱신{incomplete && " · 조회 범위 내 실습입니다. 전체 내역은 각 수업에서 확인하세요."}</p>
      </>}
    </section>}
    <div className={s.sectionHeading}><h2>내 수업 목록 <span>{courses.length}</span></h2><button className={s.secondary} onClick={() => navigate("catalog")}>{google ? "수업 연결 확인" : "수업 추가"}</button></div>
    {!courses.length && google && <p>연결된 수업이 없습니다. 교수자에게 등록한 이메일을 확인하세요.</p>}
    {!courses.length && !google && <div className={s.empty}><h2>수강할 수업을 선택해 주세요</h2><p>교과목명과 분반을 확인하고 신청하세요.</p><button className={s.primary} onClick={() => navigate("catalog")}>수강할 수업 선택</button></div>}
    <div className={s.grid}>{courses.map(course => {
      const {step, label, hint} = enrollmentGuide(course, verified, google);
      return <article className={s.course} key={course.course_key} aria-label={`${courseLabels.get(course.course_key)} 수업`}>
      <div className={s.courseCardTop}><span className={s.eyebrow}>{course.code}</span><span className={s.badge} data-tone={step === "open" ? "success" : "warning"}>{label}</span></div>
      <h3>{course.name || course.course_key}</h3><p className={s.muted}>{courseMeta(course)}</p>
      {step !== "open" && <p>{hint}</p>}
      <div className={s.actions}>{step === "open" ? <>
        <button className={s.primary} onClick={() => navigate("course", course.course_key)}>수업 열기 <span aria-hidden="true">→</span></button>
        <button className={s.quiet} onClick={() => navigate("materials", course.course_key)}>자료 받기</button>
        <button className={s.quiet} onClick={() => navigate("scores", course.course_key)}>점수 확인</button>
      </> : step === "activate" ?
        <button className={s.primary} onClick={() => navigate("account")}>계정 활성화</button> :
        <button className={s.secondary} onClick={refresh}>{course.status === "suspended" ? "수강 상태 다시 확인" : "명단 연결 다시 확인"}</button>}
      {course.can_withdraw && <button className={s.quiet} disabled={busy} onClick={() => withdraw(course.course_key)}>신청 취소</button>}</div>
    </article>;
    })}</div>
    <details className={h.help}><summary>수업 이용과 IDE 연결 안내</summary>
      <p>‘브라우저에서 실습’이 보이면 설치 없이 코드를 작성하고 예제를 실행할 수 있습니다. 점수를 받으려면 ‘제출 전 확인하기’를 거쳐 공식 제출하세요.</p>
      <p>‘웹에서 공식 제출’이 있는 Python 과제는 IDE 없이도 .py 답안 파일을 제출할 수 있습니다. 연습 ZIP을 받는 것만으로는 제출되지 않습니다.</p>
      <ol><li>IDE를 이용하려면 과제를 선택하고 수령 코드를 발급합니다.</li><li>Autograde IDE에 코드를 입력하고 실습을 작성·실행합니다.</li><li>IDE에서 공식 제출한 뒤 웹 또는 IDE에서 결과를 확인합니다.</li></ol>
      <p>공용 PC를 떠날 때는 IDE를 종료하고 웹에서도 로그아웃하세요.</p>
    </details>
  </>;
}
