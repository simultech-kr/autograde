import type { CaseInsightsData } from "../../lib/contracts/instructor";
import { caseTeachingURL, precheckTeachingURL } from "./downloads";
import { caseLabels, caseSelection } from "./query";
import styles from "./caseInsights.module.css";

type Controls = {
  active: string;
  onSelect: (value: string) => void;
};
type Props = Controls & {
  insights?: CaseInsightsData;
  courseKey: string;
  assignmentId?: string;
};
type Item = CaseInsightsData["cases"][number];
const people = (count: number) => `${count.toLocaleString("ko-KR")}명`;

function TeachingLink({ href, index }: { href: string; index?: number }) {
  const description = `${index ? `테스트 ${index}` : "Python 문법 점검"} · 새 탭에서 열기`;
  return (
    <a className={styles.teach} data-testid={index ? "case-teach" : "precheck-teach"}
      href={href} target="_blank" rel="noopener noreferrer" aria-description={description} title={description}>
      {index ? "수업 설명 화면 열기" : "문법 점검 예시 열기"}
      <svg aria-hidden="true" width="16" height="16" viewBox="0 0 20 20" fill="none"
        stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
        <path d="M8 4H3v13h13v-5M11 3h6v6M17 3l-9 9" />
      </svg>
    </a>
  );
}

function TestRow({ item, reason, active, onSelect }: Controls & { item: Item; reason?: string }) {
  const label = `테스트 ${item.index}`;
  const evaluation = item.evaluation.trim();
  function filter(kind: keyof typeof caseLabels) {
    const value = `${kind}:${item.index}`;
    const text = `${caseLabels[kind]} ${people(item[kind] ?? 0)}`;
    if (!item[kind]) return <span>{text}</span>;
    return (
      <button
        type="button"
        data-case-filter={value}
        data-testid={`case-${kind}-${item.index}`}
        aria-label={`${label} ${text} 보기`}
        aria-pressed={value === active}
        onClick={() => onSelect(value === active ? "" : value)}
      >
        {text}
      </button>
    );
  }
  return (
    <div className={styles.row} data-testid={`case-row-${item.index}`}>
      <div className={styles.criterion}>
        <strong>{label}</strong>
        {reason && <span className={styles.reason}> · {reason}</span>}
        {evaluation.length > 180 ? (
          <details className={styles.longCriterion}>
            <summary><span>{Array.from(evaluation).slice(0, 80).join("")}… </span>평가 요소 전체 보기</summary>
            <p>{evaluation}</p>
          </details>
        ) : evaluation && <p>{evaluation}</p>}
      </div>
      <div className={styles.counts} role="group" aria-label={`${label} 최신 제출`}>
        {filter("failed")}
        {filter("blocked")}
        <span>통과 {people(item.passed)}</span>
      </div>
      {!!item.compared && (
        <div className={styles.comparison} role="group" aria-label={`${label} 직전 제출과 비교`}
          data-testid={`case-comparison-${item.index}`}>
          <p>
            직전 제출과 비교 <strong>{people(item.compared)}</strong>
            <span> · 연속 통과 {people(item.compared - (item.resolved ?? 0) - (item.repeated ?? 0) - (item.regressed ?? 0))}</span>
          </p>
          <div className={styles.counts}>
            {filter("resolved")}
            {filter("repeated")}
            {filter("regressed")}
          </div>
        </div>
      )}
    </div>
  );
}

export function CaseInsights({ insights, courseKey, assignmentId, active, onSelect }: Props) {
  if ((!insights?.total || !insights.cases.length) && !active) return null;
  // A learner can fail more than one test. Never add columns across tests to count students.
  const cases = [...(insights?.cases ?? [])].sort((a, b) => b.failed - a.failed || a.index - b.index);
  const selection = caseSelection(active);
  const selected = cases.find(item => item.index === selection?.index);
  const precheck = insights?.precheck_failed ?? 0;
  const selectedPrecheck = selection?.kind === "precheck";
  const noRuns = cases.length > 0 && !cases.some(item => item.passed || item.failed);
  const onlyPrecheck = precheck > 0 && cases.every(item => !item.failed && item.blocked === precheck);
  const mostBlocked = cases.reduce<Item | undefined>((top, item) =>
    item.blocked > (top?.blocked ?? 0) ? item : top, undefined);
  const allPassed = cases.length > 0 && !cases[0].failed && !mostBlocked;
  const mostResolved = cases.filter(item => item.compared).sort((a, b) =>
    (b.resolved ?? 0) - (a.resolved ?? 0) || (b.compared ?? 0) - (a.compared ?? 0))[0];
  // A stale URL must never open a different teaching topic.
  const focus = active ? selected : noRuns || onlyPrecheck ? undefined : cases[0]?.failed ? cases[0] : mostBlocked ?? mostResolved;
  const lesson = noRuns || onlyPrecheck || selectedPrecheck ? undefined : active ? selected : focus ?? cases[0];
  const teachURL = insights?.total && assignmentId && lesson
    ? caseTeachingURL(courseKey, assignmentId, lesson.index) : null;
  const remaining = cases.filter(item => item !== focus);
  const hasMatches = selection && (selection.kind === "precheck" ? precheck : selected?.[selection.kind]);
  const precheckURL = insights?.precheck_language === "python" && precheck > 0 && assignmentId && (!active || hasMatches)
    ? precheckTeachingURL(courseKey, assignmentId) : null;
  const reason = selected ? "선택한 항목" : focus?.failed ? "실패가 가장 많은 항목"
    : mostBlocked ? "미검사가 가장 많은 항목" : mostResolved?.resolved ? "실패 후 통과가 가장 많은 항목" : "재제출 비교";

  return (
    <section className={styles.panel} aria-label="테스트별 학습 현황" data-case-insights data-testid="case-insights">
      <div className={styles.intro}>
        <div>
          <div className={styles.heading}>
            <h3>테스트별 학습 현황</h3>
            {insights && insights.total > 0 && (
              <p>
                집계 <strong>{people(insights.total)}</strong> · 만점 <strong>{people(insights.perfect)}</strong>
                {insights.improved > 0 && <span> (재제출로 만점 {people(insights.improved)})</span>}
              </p>
            )}
          </div>
          <p className={styles.note}>
            최신 제출의 모든 테스트 결과가 공개된 수강생만 집계합니다.
            {mostResolved && " 직전 제출과의 비교는 두 번 모두 이 테스트를 실행하고 결과가 공개된 학생만 포함합니다."}
            {(cases[0]?.failed > 0 || mostBlocked || mostResolved?.resolved) ? " 인원 버튼을 누르면 해당 학생만 표시됩니다." : null}
          </p>
        </div>
        {teachURL && lesson && <TeachingLink href={teachURL} index={lesson.index} />}
      </div>
      {precheck > 0 && <div className={styles.precheck} data-testid="precheck-failed">
        <button type="button" data-case-filter="precheck" data-testid="case-precheck" aria-pressed={selectedPrecheck}
          onClick={() => onSelect(selectedPrecheck ? "" : "precheck")}>실행 전 점검 실패 {people(precheck)} 보기</button>
        <p>이 학생들은 모든 테스트가 미검사로 표시됩니다. {insights?.precheck_language === "python"
          ? "제출 폴더의 main.py와 문법 검사 결과를 확인하세요. 오류가 표시된 줄과 바로 위 줄의 들여쓰기, 콜론, 괄호부터 살펴보세요."
          : `제출 폴더의 ${insights?.precheck_language === "c" ? "main.c" : "main.cpp"} 파일과 첫 번째 컴파일 오류를 확인하세요.`}</p>
        {precheckURL && <TeachingLink href={precheckURL} />}
      </div>}
      {noRuns && <p className={styles.note}>실행된 테스트가 없어 평가 요소별 이해도를 판단할 수 없습니다.</p>}
      {onlyPrecheck && !noRuns && <p className={styles.note}>실행된 테스트는 모두 통과했습니다. 실행 전 점검에 실패한 학생을 먼저 확인하세요.</p>}
      {allPassed && (
        <p className={styles.success}>집계 대상 학생 모두 테스트 {cases.length}개를 통과했습니다.</p>
      )}
      {focus && <TestRow item={focus} reason={reason} active={active} onSelect={onSelect} />}
      {remaining.length > 0 && (
        <details className={styles.more} data-testid="case-insights-more">
          <summary>{focus && "나머지 "}테스트 {remaining.length}개 보기</summary>
          <div className={styles.list} tabIndex={0} role="group" aria-label="테스트별 평가 요소와 결과">
            {remaining.map(item => <TestRow key={item.index} item={item} active={active} onSelect={onSelect} />)}
          </div>
        </details>
      )}
      {mostBlocked && mostBlocked.blocked > precheck && <p className={styles.note}>미검사는 테스트를 실행하지 못한 경우입니다. 제출 이력에서 문법·컴파일 오류나 앞선 테스트의 실행 시간 초과를 확인하세요.</p>}
      {selection && (
        <div className={styles.selection}>
          <p role="status">{selection.index && `테스트 ${selection.index} · `}{selection.label}
            {!selectedPrecheck && !selected && cases.length > 0 ? " · 현재 과제에 이 번호의 테스트가 없습니다."
              : hasMatches ? " 학생만 표시 중" : "에 해당하는 최신 공개 결과가 없습니다."}
          </p>
          <button type="button" data-testid="case-filter-clear" data-case-filter="" onClick={() => onSelect("")}>
            테스트 필터 해제
          </button>
        </div>
      )}
    </section>
  );
}
