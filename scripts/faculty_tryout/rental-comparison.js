// Instructor rehearsal only. Each input runs in its own disposable worker.
const compareFees = button("40분·41분 비교 실행", () => {
  if (active) return;
  const examples = [{minutes:40, expected:"500"}, {minutes:41, expected:"1000"}];
  const grid = element("table");
  grid.id = "fee-comparison";
  const headers = grid.createTHead().insertRow();
  for (const heading of ["입력", "기대 출력", "내 출력", "판정"]) {
    const th = element("th", heading);
    th.scope = "col";
    headers.append(th);
  }
  const body = grid.createTBody();
  const rows = examples.map(({minutes, expected}) => {
    const row = body.insertRow();
    const key = element("th", minutes + "분");
    key.scope = "row";
    row.append(key, element("td", expected));
    const value = element("td", "대기"), verdict = element("td", "—");
    row.append(value, verdict);
    return {value, verdict};
  });
  const status = paragraph("현재 main.py를 두 입력으로 실행합니다. 점수나 실행 기록은 바뀌지 않습니다.");
  status.setAttribute("role", "status");
  const finish = button("코드로 돌아가기", () => {modal.close(); source.focus();});
  show("1분 차이로 달라지는 요금", [status, grid], [finish]);
  const corrections = [];
  const run = (index, correct) => {
    const {minutes, expected} = examples[index];
    const {value, verdict} = rows[index];
    value.textContent = "실행 중…";
    executeOne([minutes + "\n"], (results, error) => {
      if (!modal.open || !grid.isConnected) return;
      const answer = results?.[0];
      const problem = error || answer?.error;
      if (problem) {
        const line = answer?.line ? "main.py " + answer.line + "행 · " : "";
        status.textContent = minutes + "분 · " + line + problem +
          (answer?.error ? " " + errorHint(answer.error) : "");
        value.textContent = "—";
        verdict.textContent = "중단";
        for (const pending of rows.slice(index + 1)) {
          pending.value.textContent = "—";
          pending.verdict.textContent = "실행 안 함";
        }
        return;
      }
      value.textContent = display(answer.stdout) || "(출력 없음)";
      const item = {input:minutes + "\n", output:expected + "\n"};
      const match = passes(answer, item);
      verdict.textContent = match ? "일치" : "다름";
      // Display strips a trailing newline. Explain visually identical values
      // with the same formatting diagnostics used by the public examples.
      if (!match && (!answer.stdout || normalized(answer.stdout).replace(/[ \t\n]/g, "") === expected)) {
        corrections.push(minutes + "분 · " + difference(item, answer));
      }
      if (index === 0) {
        run(1, match);
        return;
      }
      status.textContent = correct && match
        ? "두 입력 모두 맞았습니다. 40분은 유료 10분, 41분은 11분이므로 두 번째 구간이 시작됩니다."
        : corrections.join(" ") || "무료 30분을 뺀 뒤 10분으로 나눠 보세요. 남은 시간이 있을 때만 구간 수를 하나 늘립니다.";
    });
  };
  run(0, true);
});
compareFees.id = "compare-fees";
inlineHint.after(compareFees);
