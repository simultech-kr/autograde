// Public practice examples. These have no submission number or grade.
function workshopTrials() {
  function pair(minute, fees, prompt, explanation) {
    return {prompt, explanation, tests:fees.map((fee,i) => ({
      input:(minute + i) + "\n", output:fee + "\n", weight:1
    }))};
  }
  return [
    pair(40, [500,1000], "40분과 41분은 유료 구간 수가 같을까요?",
      "무료 30분을 빼면 10분과 11분입니다. 11분에는 온전한 한 구간에 1분이 남아서 두 번째 구간 요금을 냅니다."),
    pair(30, [0,500], "무료 시간이 끝나면 언제부터 요금이 발생할까요?",
      "30분까지는 무료입니다. 31분에는 1분만 초과해도 첫 구간 요금을 냅니다."),
    pair(90, [3000,3000], "구간이 하나 늘어나도 요금이 같을 수 있을까요?",
      "90분에는 유료 여섯 구간으로 이미 상한에 도달했습니다. 91분은 일곱 구간이지만 최대 요금은 3,000원입니다.")
  ];
}
