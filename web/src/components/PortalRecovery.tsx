import s from "./portalRecovery.module.css";

// This fallback can be reached before a session or user role is known.
// Keep its destinations independent of the failed URL and any cached identity.
export function PortalRecovery({ reset }: { reset?: () => void }) {
  return <main id="main" tabIndex={-1} className={s.page} aria-labelledby="recovery-heading">
    <a className={s.home} href="/" rel="noreferrer">Autograde <span>포털 홈</span></a>
    <section className={s.panel}>
      <h1 id="recovery-heading">{reset ? "화면을 표시하지 못했습니다" : "화면을 찾을 수 없습니다"}</h1>
      {reset ? <>
        <p role="alert">화면을 다시 열어 보세요. 오류가 반복되면 아래에서 포털을 선택하세요.</p>
        <button type="button" onClick={reset}>화면 다시 열기</button>
      </> : <p>주소를 확인하거나 아래에서 포털을 선택해 수업을 다시 여세요.</p>}
      <nav className={s.destinations} aria-label="포털 선택">
        <a href="/app/student" rel="noreferrer">학생 포털<span>실습 과제와 내 점수</span></a>
        <a href="/instructor" rel="noreferrer">교수자 포털<span>수업과 과제 관리</span></a>
      </nav>
      <p className={s.notice}>답안을 방금 보냈다면 다시 제출하기 전에 학생 포털에서 해당 수업의
        <strong> 실습 과제 → 공식 제출 이력</strong>을 열어 접수 시각과 버전을 확인하세요.</p>
      <a className={s.dashboard} href="/app" rel="noreferrer">교수자 제출·채점 현황</a>
    </section>
  </main>;
}
