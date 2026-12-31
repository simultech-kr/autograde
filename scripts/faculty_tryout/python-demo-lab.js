// Only the instructor's disposable rehearsal copy includes this worked example.
function rentalHint(item, actual) {
  if (!/^-?\d+\n?$/.test(actual)) return "";
  switch (item.input.trim()) {
    case "30": return "30분까지는 무료입니다. 무료 시간을 뺀 뒤 유료 시간이 0분인지 확인하세요.";
    case "31": return "무료 30분을 빼면 1분이 남습니다. 10분을 채우지 못한 시간도 한 구간으로 계산했나요?";
    case "50": return "유료 시간 20분은 정확히 두 구간입니다. 나머지가 0일 때 구간을 추가하지 않는지 확인하세요.";
    default: return "";
  }
}
function demoFailure(last) {
  return state.code === lesson.starter && last?.count === 2 && !last.results[2].error &&
    normalized(last.results[2].stdout) === "0\n";
}
const correctedDemo = @@solution@@;
const inlineHint = button("힌트와 수정 예시 보기", ()=>$("tip").click(), "solid");
inlineHint.id = "inline-hint";
$("feedback").after(inlineHint);
function demoHint() {
  const last = latest(), starter = state.code === lesson.starter;
  const done = last?.count === lesson.cases.length;
  inlineHint.hidden = !demoFailure(last);
  const step = done ? "공개 예제를 모두 통과했습니다. ‘제출 기록’에서 모의 수업의 점수를 비교하세요."
    : starter && !last ? "먼저 예제를 실행해 31분 요금을 확인하세요."
    : demoFailure(last) ? "31분일 때 500원이 필요한데 0원이 나옵니다. 힌트를 확인하세요."
    : last ? "통과하지 못한 예제의 입력과 출력을 비교하세요."
    : "다시 실행해서 수정한 코드의 결과를 확인하세요.";
  if ($("step").textContent !== step) $("step").textContent = step;
  $("tip").textContent = done ? "다음 실습 질문" : "힌트 보기";
}
$("tip").onclick = () => {
  const last = latest(), done = last?.count === lesson.cases.length;
  if (done) {
    show("경계값을 더 확인하려면",[
      paragraph("‘직접 입력’에서 40분과 41분을 각각 실행해 보세요. 500원에서 1,000원으로 바뀌나요?"),
      paragraph("화면의 결과는 이 브라우저의 연습 기록입니다. 공식 제출이나 점수 입력은 일어나지 않습니다."),
    ]);
    return;
  }
  const notes = [
    paragraph("무료 30분을 빼면 31분은 유료 시간 1분입니다. 10으로 나눈 몫은 0이고 나머지는 1입니다."),
    paragraph("나머지가 있으면 구간 수를 하나 늘리세요. 10분을 정확히 채운 경우에는 늘리지 않습니다."),
  ];
  const actions = [button("직접 수정",()=>{modal.close(); source.focus();})];
  if (demoFailure(last)) {
    notes.push(element("h3","구간 수를 계산한 줄 아래에 추가"));
    notes.push(element("pre","    if extra_minutes % 10 != 0:\n        blocks += 1"));
    actions.push(button("수정 예시로 다시 실행",()=>{
      if (active || state.code !== lesson.starter || source.value !== state.code) return;
      modal.close();
      changeCode(correctedDemo);
      $("run").click();
    },"solid"));
  }
  show("10분에 못 미치는 시간도 한 구간입니다", notes, actions);
};
