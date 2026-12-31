// Direct Python exercises. Never turn a partial or malformed run into a grade.
function rehearsalScore(tests, rows) {
  if (!Array.isArray(tests) || !Array.isArray(rows) || tests.length < 1 ||
      tests.length > 50 || rows.length !== tests.length) {
    throw new Error("평가 항목과 실행 결과의 개수를 확인하세요.");
  }
  // The grader only normalizes Windows line endings. Keep all other whitespace.
  const normalize = text => text.replace(/\r\n/g, "\n");
  const results = [];
  let passed = 0;
  for (let i = 0; i < tests.length; i++) {
    const test = tests[i], row = rows[i];
    if (typeof test?.output !== "string" || !Number.isFinite(test.weight) ||
        test.weight <= 0 || test.weight > 10000) {
      throw new Error((i + 1) + "번 항목의 예상 출력과 배점을 확인하세요.");
    }
    if (typeof row?.stdout !== "string" || typeof row.error !== "string" ||
        !(row.line === null || (Number.isSafeInteger(row.line) && row.line > 0))) {
      throw new Error((i + 1) + "번 실행 결과를 확인할 수 없습니다. 다시 실행하세요.");
    }
    const {stdout, error, line} = row;
    const match = !error && normalize(stdout) === normalize(test.output);
    if (match) passed++;
    results.push({match, stdout, error, line});
  }
  // As in the Python 3.12 grader's sum(), compensate for loss of low bits
  // when combining small fractional weights and larger ones. Round only in UI.
  function sumWeights(earnedOnly) {
    let sum = 0, correction = 0;
    for (const [i, test] of tests.entries()) {
      if (earnedOnly && !results[i].match) continue;
      const w = test.weight, next = sum + w;
      correction += sum >= w ? (sum - next) + w : (w - next) + sum;
      sum = next;
    }
    return sum + correction;
  }
  return {points: sumWeights(true), maximum: sumWeights(false), passed, results};
}

// One exercise and rubric, oldest receipt first. The latest wins a tie.
// For the previous best, pass the history before appending this submission.
function rehearsalBest(attempts) {
  let best = null, maximum;
  for (const item of attempts) {
    if (!Number.isFinite(item?.points) || item.points < 0) continue;
    if (item.maximum !== undefined) {
      if (!Number.isFinite(item.maximum) || item.maximum <= 0 || item.points > item.maximum) continue;
      if (maximum !== undefined && maximum !== item.maximum) return null;
      maximum = item.maximum;
    }
    if (!best || item.points >= best.points) best = item;
  }
  return best;
}
