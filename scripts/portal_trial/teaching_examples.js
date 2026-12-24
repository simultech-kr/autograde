// Public teaching examples only. Simulate the stated rules, without evaluating code.
function simulate(topic, raw) {
  if (typeof raw !== "string" || raw.length > 256) {
    throw new Error("연습 입력을 256자 이내의 텍스트로 작성하세요.");
  }
  const text = raw.replace(/^[ \r\n]+|[ \r\n]+$/g, "");
  const steps = [];
  function step(active, headline, detail, values) {
    steps.push({active, headline, detail, values});
  }

  if (topic === "bike") {
    if (!/^[0-9]{1,4}$/.test(text) || Number(text) < 1 || Number(text) > 1440) {
      throw new Error("이용 시간을 1부터 1440까지의 정수 한 개로 입력하세요. 분 단위 숫자만 씁니다.");
    }
    const minutes = Number(text);
    const extra = Math.max(0, minutes - 30);
    const full = Math.floor(extra / 10);
    const rest = extra % 10;
    const blocks = full + (rest > 0 ? 1 : 0);
    const price = blocks * 500;
    const fee = Math.min(price, 3000);
    const won = value => value.toLocaleString("ko-KR") + "원";
    step(0, "처음 30분을 제외합니다",
      minutes <= 30 ? `${minutes}분은 무료 시간 안에 있습니다. 유료 시간은 0분부터 시작합니다.` :
        `이용 시간에서 무료 시간을 빼면 ${minutes} − 30 = ${extra}분이 남습니다.`,
      [["이용 시간", minutes + "분"], ["유료 시간", extra + "분"]]);
    step(0, "10분씩 나눠 봅니다",
      `${extra} // 10의 몫은 ${full}입니다. 남은 시간은 ${extra} % 10으로 구합니다.`,
      [["유료 시간", extra + "분"], ["몫", full + "구간"], ["나머지", rest + "분"]]);
    step(0, rest ? "남은 시간도 한 구간으로 셉니다" : "추가 구간이 없습니다",
      rest ? `남은 ${rest}분에 한 구간을 더합니다. ${full} + 1 = ${blocks}구간입니다.` :
        "나머지가 0분이므로 몫만큼만 계산합니다.",
      [["온전한 구간", String(full)], ["추가 구간", rest ? "1" : "0"], ["전체 구간", String(blocks)]]);
    step(0, "최대 요금을 확인합니다",
      `${blocks} × 500 = ${won(price)}입니다. ` +
        (price > 3000 ? "3,000원을 넘어서 상한을 적용합니다." : "3,000원 이하여서 그대로 냅니다."),
      [["계산한 금액", won(price)], ["상한", won(3000)], ["최종 요금", won(fee)]]);
    const feedback = price > 3000 ? `${won(price)}이 나왔다면 마지막에 최대 요금 3,000원을 적용했는지 확인하세요.` :
      minutes <= 30 ? "30분까지는 무료입니다. 이용 시간 전체에 요금을 매기면 무료 구간에도 요금이 붙습니다." :
      rest ? `몫만 쓰면 마지막 ${rest}분이 빠집니다. 나머지가 0보다 클 때 한 구간을 더하세요.` :
      `유료 시간 ${extra}분은 10분으로 나누어떨어집니다. 항상 한 구간을 더하면 요금이 높아집니다.`;
    const check = guess => {
      if (rest && guess === String(full * 500))
        return "몫만 곱하면 이 예측값이 나옵니다. 두 번째 단계의 나머지 " + rest + "분을 어디에 포함할까요?";
      if (guess === String(Math.ceil(minutes / 10) * 500))
        return "이용 시간 전체를 10분씩 올림한 값입니다. 처음 30분을 먼저 빼고 비교하세요.";
      if (guess === String((full + 1) * 500) && !rest)
        return "한 구간을 더한 값입니다. 두 번째 단계에서 나머지가 0일 때도 더해야 할까요?";
      return feedback;
    };
    return {answer:String(fee), steps, feedback, check};
  }

  if (topic === "signal") {
    const parts = text.split(/ *, *| +/);
    if (parts.length > 12 || parts.some(x => !/^[0-9]{1,3}$/.test(x) || Number(x) > 100)) {
      throw new Error("0부터 100까지의 정수를 1~12개 입력하세요. 공백이나 쉼표로 구분하고 빈 항목은 지우세요.");
    }
    let run = 0, best = 0, successes = 0;
    for (const [i, value] of parts.map(Number).entries()) {
      const prior = run;
      const success = value >= 70;
      run = success ? prior + 1 : 0;
      if (success) successes++;
      const record = run > best;
      best = Math.max(best, run);
      const detail = success ?
        `${value} >= 70이므로 ${prior} + 1 = ${run}초입니다. ` +
          (record ? "최고 기록도 갱신합니다." : "최고 기록은 유지합니다.") :
        `${value} < 70이므로 현재 기록을 0초로 둡니다. 최고 기록 ${best}초는 유지합니다.`;
      step(i, `${i + 1}초째 · 수신 ${success ? "성공" : "실패"}`, detail,
        [["신호 세기", String(value)], ["현재 연속", run + "초"], ["최고 기록", best + "초"]]);
    }
    const feedback = successes > best ?
      `성공한 시간의 합은 ${successes}초입니다. 중간에 신호가 끊길 때마다 구간을 나누면 가장 긴 구간은 ${best}초입니다.` :
      run < best ? `마지막 연속 기록은 ${run}초입니다. 앞에서 기록한 ${best}초를 별도 변수에 보관하세요.` :
      !best ? "모든 신호가 70 미만입니다. 성공이 한 번도 없을 때 최고 기록의 초깃값을 확인하세요." :
      parts.some(x => Number(x) === 70) ? "신호 세기 70도 성공입니다. 경계값을 포함하려면 >= 기호를 사용하세요." :
      "마지막 신호까지 성공했습니다. 실패할 때만 최고 기록을 갱신하면 마지막 구간을 놓칩니다.";
    const check = guess => {
      if (guess === String(run))
        return "마지막 연속 시간과 같은 값입니다. 신호가 끊기기 전의 최고 기록을 다시 확인하세요.";
      if (guess === String(successes))
        return "성공한 초를 모두 더한 값입니다. 세기가 70 미만인 지점에서 구간을 나누세요.";
      let strict = 0, maximum = 0;
      for (const value of parts) {
        strict = Number(value) > 70 ? strict + 1 : 0;
        maximum = Math.max(maximum, strict);
      }
      if (guess === String(maximum))
        return "70을 제외하면 이 예측값이 나옵니다. >와 >=의 차이가 드러나는 지점을 찾으세요.";
      return feedback;
    };
    return {answer:String(best), steps, feedback, check};
  }

  if (topic === "votes") {
    const pairs = text.split(/ *(?:,|\r?\n) */);
    if (pairs.length > 10) throw new Error("연습할 투표를 1~10개로 줄여 주세요.");
    const scores = new Map();
    for (const [i, pair] of pairs.entries()) {
      const match = /^([A-Z]) +([0-9]{1,2})$/.exec(pair);
      if (!match || Number(match[2]) < 1 || Number(match[2]) > 10) {
        throw new Error("각 표를 ‘A 5’처럼 영어 대문자 한 글자와 1~10점으로 입력하세요. 쉼표나 줄바꿈으로 구분합니다.");
      }
      const code = match[1], points = Number(match[2]);
      const prior = scores.get(code) || 0;
      const total = prior + points;
      scores.set(code, total);
      step(i, `${i + 1}번째 표 · 작품 ${code}`,
        `scores.get('${code}', 0)으로 ` + (prior ? `기존 ${prior}점을 읽습니다.` : "첫 표의 시작값 0을 얻습니다.") +
          ` ${prior} + ${points} = ${total}점입니다.`,
        [["기존 합계", prior + "점"], ["이번 표", points + "점"], [code + " 합계", total + "점"]]);
    }
    const high = Math.max(...scores.values());
    const tied = [...scores.keys()].filter(code => scores.get(code) === high).sort();
    const winner = tied[0];
    step(-1, "합계가 가장 높은 작품을 고릅니다",
      tied.length > 1 ? `${tied.join(", ")} 공동 1위입니다. 알파벳 순서가 가장 앞선 작품은 ${winner}입니다.` :
        `작품 ${winner}의 합계 ${high}점이 가장 높습니다.`,
      [["작품 수", String(scores.size)], ["최고 총점", high + "점"], ["당선 작품", winner]]);
    const feedback = tied.length > 1 ? "동점이면 입력 순서와 관계없이 알파벳 순서가 가장 앞선 작품을 선택하세요." :
      scores.size < pairs.length ? "같은 작품의 표가 다시 나오면 이전 합계에 새 점수를 더하세요. 새 점수만 저장하면 앞선 표가 사라집니다." :
      "같은 작품에 한 표를 더 넣어 보세요. 표 하나의 점수와 작품별 합계가 어떻게 달라질까요?";
    const check = guess => {
      const [code, predicted] = guess.split(" ");
      if (tied.includes(code) && Number(predicted) === high && code !== winner)
        return "총점이 맞습니다. 동점인 " + tied.join(", ") + " 중 알파벳 순서가 가장 앞선 작품을 찾으세요.";
      if (scores.has(code) && String(scores.get(code)) !== predicted)
        return "작품 " + code + "의 표를 차례대로 찾아 합계를 다시 계산하세요. 앞선 점수에 새 점수를 더합니다.";
      return feedback;
    };
    return {answer:`${winner} ${high}`, steps, feedback, check};
  }
  throw new Error("자전거 요금, 연속 수신, 투표 집계 중 한 가지 예제를 선택하세요.");
}
