// The probe uses a fixed program in the same disposable worker as the lesson.
// Never read the lecturer's code or update practice history during a check.
const check = $("probe-run");
function resetCheck() {
  const report = $("check-result");
  report.hidden = true;
  delete report.dataset.state;
  report.textContent = "";
}
function checkPython() {
  if (active || modal.open) return;
  const report = $("check-result");
  report.hidden = false;
  report.dataset.state = "waiting";
  report.textContent = "Python에서 6 × 7을 계산하고 있습니다. 최대 12초가 걸립니다.";
  executeOne(["6 7\n"], (results, error) => {
    if (error?.startsWith("실행을 중지")) {
      report.dataset.state = "stopped";
      report.textContent = "점검을 중지했습니다. ‘Python 실행 점검’을 누르면 다시 확인합니다.";
      return;
    }
    const ok = results && passes(results[0], {output:"42\n"});
    report.dataset.state = ok ? "ready" : "failed";
    report.textContent = ok
      ? "실행 준비 완료 · 6 × 7 = 42를 확인했습니다. 이제 아래에서 ‘예제 실행’을 누르세요."
      : "실행을 확인할 수 없습니다. ZIP을 모두 풀고 데스크톱 Chrome에서 다시 열어 보세요. " +
        "위의 ‘수업 사진 보기’로 계속할 수 있습니다.";
  }, true);
}
check.addEventListener("click", checkPython);
check.disabled = false;
if (location.hash === "#check") checkPython();
