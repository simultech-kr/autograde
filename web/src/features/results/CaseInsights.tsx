import type { CaseInsightsData, FailureReason } from "../../lib/contracts/instructor";
import { caseBatchGuidanceURL, caseTeachingURL, precheckTeachingURL } from "./downloads";
import { caseCount, caseLabels, caseSelection, failureLabels, isFailureReason } from "./query";
import styles from "./caseInsights.module.css";

type Controls = {
  active: string;
  onSelect: (value: string) => void;
  previousAsOf?: string;
};
type Props = Controls & {
  insights?: CaseInsightsData;
  courseKey: string;
  assignmentId?: string;
  batchTotal?: number;
};
type Item = CaseInsightsData["cases"][number];
const people = (count: number) => `${count.toLocaleString("ko-KR")}명`;
const failureKinds = Object.keys(failureLabels) as FailureReason[];
const teachingHint: Record<FailureReason, string> = {
  mismatch: "공개 예제로 예상 출력과 실제 출력이 처음 달라지는 위치를 찾고, 공백과 마지막 줄바꿈도 비교해 보세요.",
  runtime: "공개 예제를 다시 실행하며 오류가 난 줄과 입력 자료형, 리스트 인덱스를 함께 확인해 보세요.",
  timeout: "작은 입력으로 반복문을 따라가며 종료 조건과 반복할 때마다 바뀌는 값을 확인해 보세요.",
  overflow: "반복문 안의 print 호출 횟수를 세고 중간 확인용 출력을 지워 보세요.",
  unknown: "채점 기록만으로 원인을 구분하기 어렵습니다. 학생별 제출 이력에서 코드와 평가 항목을 함께 확인하세요.",
};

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

function TestRow({ item, reason, active, onSelect, previousAsOf }: Controls & { item: Item; reason?: string }) {
  const label = `테스트 ${item.index}`;
  const evaluation = item.evaluation.trim();
  const reasons = failureKinds.filter(kind => caseCount(item, kind) > 0)
    .sort((a, b) => caseCount(item, b) - caseCount(item, a));
  const selected = reasons.find(kind => active === `${kind}:${item.index}`);
  function filter(kind: keyof typeof caseLabels) {
    const value = `${kind}:${item.index}`;
    const count = caseCount(item, kind);
    const text = `${caseLabels[kind]} ${people(count)}`;
    if (previousAsOf || !count) return <span key={kind}>{text}</span>;
    return (
      <button
        key={kind}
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
      <div className={styles.counts} role="group" aria-label={`${label} ${previousAsOf ? "갱신 전 제출" : "최신 제출"}`}>
        {filter("failed")}
        {filter("blocked")}
        <span>통과 {people(item.passed)}</span>
      </div>
      {reasons.length > 0 && (
        <div className={styles.failures} role="group" aria-label={`${label} 실패 원인별 학생`}
          data-testid={`case-reasons-${item.index}`}>
          <strong>실패 원인</strong>
          {reasons.map(filter)}
          {selected && !previousAsOf && (
            <p className={styles.hint} data-testid="case-reason-hint">
              <strong>지도 제안</strong> {teachingHint[selected]}
            </p>
          )}
        </div>
      )}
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

export function CaseInsights({ insights, courseKey, assignmentId, batchTotal, active, onSelect, previousAsOf }: Props) {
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
  const teachURL = !previousAsOf && insights?.total && assignmentId && lesson
    ? caseTeachingURL(courseKey, assignmentId, lesson.index) : null;
  const remaining = cases.filter(item => item !== focus);
  const hasMatches = selection && (selection.kind === "precheck" ? precheck : caseCount(selected, selection.kind));
  const reasonFilter = Boolean(selection && isFailureReason(selection.kind));
  const batchURL = !reasonFilter && !previousAsOf && assignmentId && hasMatches && hasMatches === batchTotal
    ? caseBatchGuidanceURL(courseKey, assignmentId, active) : null;
  const precheckURL = !previousAsOf && insights?.precheck_language === "python" && precheck > 0 && assignmentId && (!active || hasMatches)
    ? precheckTeachingURL(courseKey, assignmentId) : null;
  const reason = selected ? "선택한 항목" : focus?.failed ? "실패가 가장 많은 항목"
    : mostBlocked ? "미검사가 가장 많은 항목" : mostResolved?.resolved ? "실패 후 통과가 가장 많은 항목" : "재제출 비교";

  return (
    <section className={styles.panel} aria-label="테스트별 학습 현황" data-case-insights data-testid="case-insights">
      <div className={styles.intro}>
        <div>
          <div className={styles.heading}>
            <h3>{previousAsOf && "갱신 전 "}테스트별 학습 현황</h3>
            {insights && insights.total > 0 && (
              <p>
                집계 <strong>{people(insights.total)}</strong> · 만점 <strong>{people(insights.perfect)}</strong>
                {insights.improved > 0 && <span> (재제출로 만점 {people(insights.improved)})</span>}
              </p>
            )}
          </div>
          {previousAsOf ? (
            <p className={styles.note} data-testid="case-insights-stale">
              {previousAsOf} 기준입니다. 학생을 찾거나 수업 설명을 열기 전에 위의 ‘최신 결과 반영’을 눌러 주세요.
            </p>
          ) : <p className={styles.note}>
            최신 제출의 모든 테스트 결과가 공개된 수강생만 집계합니다.
            {mostResolved && " 직전 제출과의 비교는 두 번 모두 이 테스트를 실행하고 결과가 공개된 학생만 포함합니다."}
            {(cases[0]?.failed > 0 || mostBlocked || mostResolved?.resolved) ? " 인원 버튼을 누르면 해당 학생만 표시됩니다." : null}
          </p>}
        </div>
        {teachURL && lesson && <TeachingLink href={teachURL} index={lesson.index} />}
      </div>
      {precheck > 0 && <div className={styles.precheck} data-testid="precheck-failed">
        {previousAsOf ? <strong>실행 전 점검 실패 {people(precheck)}</strong> :
          <button type="button" data-case-filter="precheck" data-testid="case-precheck" aria-pressed={selectedPrecheck}
            onClick={() => onSelect(selectedPrecheck ? "" : "precheck")}>실행 전 점검 실패 {people(precheck)} 보기</button>}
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
      {focus && <TestRow item={focus} reason={reason} active={active} onSelect={onSelect} previousAsOf={previousAsOf} />}
      {remaining.length > 0 && (
        <details className={styles.more} data-testid="case-insights-more">
          <summary>{focus && "나머지 "}테스트 {remaining.length}개 보기</summary>
          <div className={styles.list} tabIndex={0} role="group" aria-label="테스트별 평가 요소와 결과">
            {remaining.map(item => <TestRow key={item.index} item={item} active={active} onSelect={onSelect} previousAsOf={previousAsOf} />)}
          </div>
        </details>
      )}
      {mostBlocked && mostBlocked.blocked > precheck && <p className={styles.note}>미검사는 테스트를 실행하지 못한 경우입니다. 제출 이력에서 문법·컴파일 오류나 앞선 테스트의 실행 시간 초과를 확인하세요.</p>}
      {selection && (
        <div className={styles.selection}>
          <p role="status">{selection.index && `테스트 ${selection.index} · `}{selection.label}
            {previousAsOf ? " · 갱신 전 목록 표시 중" : !selectedPrecheck && !selected && cases.length > 0 ? " · 현재 과제에 이 번호의 테스트가 없습니다."
              : hasMatches ? " 학생만 표시 중" : "에 해당하는 최신 공개 결과가 없습니다."}
          </p>
          {batchURL && (
            <a className={styles.teach} data-testid="case-batch-guidance" href={batchURL}
              target="_blank" rel="noopener noreferrer" aria-describedby="case-batch-scope">
              공통 피드백 작성
            </a>
          )}
          <button type="button" data-testid="case-filter-clear" data-case-filter="" onClick={() => onSelect("")}>
            테스트 필터 해제
          </button>
          {reasonFilter && Boolean(hasMatches) && !previousAsOf && (
            <p className={styles.batchScope}>원인별 목록에서는 학생의 제출 이력을 확인하고 피드백 권한이 있으면 개별로 안내하세요.</p>
          )}
          {batchURL && (
            <p className={styles.batchScope} id="case-batch-scope">
              현재 필터는 유지됩니다. 새 탭에서 과제 전체를 기준으로 같은 조건에 해당하는 학생을 최대 100명까지 직접 선택하세요. 기존 피드백이 있는 제출은 제외됩니다.
            </p>
          )}
        </div>
      )}
    </section>
  );
}
