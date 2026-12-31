// The seats are views of one local exercise, not authenticated school accounts.
// Every published note belongs to an exact, immutable submission number.
function createFeedbackWorkshop(lesson, initialCode, initialScore) {
  const ids = Object.freeze(["A", "B", "C"]);
  const encoder = new TextEncoder();
  const tests = lesson.tests.map(({output, weight}) => ({output, weight}));
  const seats = new Map();
  let pending = null;

  function validateCode(code) {
    if (typeof code !== "string" || code.includes("\0") || code.length > 24000 || encoder.encode(code).length > 32768) {
      throw new Error("코드는 24,000자와 UTF-8 기준 32KB 이내로 입력하세요. 널 문자는 사용할 수 없습니다.");
    }
  }

  function receipt(number, code, score) {
    validateCode(code);
    if (!code.trim()) throw new Error("제출할 코드를 입력하세요.");
    // Discard foreign fields. A partial run or an inconsistent total must
    // not replace the previous result, even when just one test is missing.
    const checked = rehearsalScore(tests, score?.results);
    if (score.points !== checked.points || score.maximum !== checked.maximum ||
        score.passed !== checked.passed || checked.results.some((r,i) => r.match !== score.results[i].match)) {
      throw new Error("채점 내역과 점수가 다릅니다. 다시 실행하세요.");
    }
    checked.results = Object.freeze(checked.results.map(r => Object.freeze(r)));
    return Object.freeze({...checked, number, code, note:null});
  }

  const seed = receipt(1, initialCode, initialScore);
  for (const id of ids) seats.set(id, {attempts:[seed], draft:initialCode});

  function seat(id) {
    if (!seats.has(id)) throw new Error("시연할 학생을 다시 선택하세요.");
    return seats.get(id);
  }

  function student(id) {
    const {attempts, draft} = seat(id);
    const note = attempts.findLast(item => item.note)?.note ?? null;
    return {id, draft, attempts:attempts.slice(), latest:attempts.at(-1),
      previousBest:rehearsalBest(attempts.slice(0,-1)), note};
  }

  function edit(id, code) {
    validateCode(code);
    seat(id).draft = code;
  }

  function submit(id, code, score) {
    const {attempts, draft} = seat(id);
    if (code !== draft) throw new Error("실행 중 코드가 변경됐습니다. 현재 코드를 다시 제출하세요.");
    if (attempts.length >= 30) throw new Error("모의 제출 30회에 도달했습니다. 시연을 초기화해 주세요.");
    const next = receipt(attempts.length + 1, code, score);
    attempts.push(next);
    return next;
  }

  function eligible(test) {
    if (!Number.isInteger(test) || test < 1 || test > tests.length) throw new Error("평가 항목을 다시 선택하세요.");
    return ids.filter(id => {
      const latest = seat(id).attempts.at(-1);
      return !latest.note && !latest.results[test - 1].match;
    });
  }

  function preview(test, selected, text) {
    pending = null;
    const allowed = eligible(test);
    if (!Array.isArray(selected) || !selected.length || selected.length > ids.length ||
        new Set(selected).size !== selected.length || Array.from(selected).some(id => !allowed.includes(id))) {
      throw new Error("현재 피드백을 받을 수 있는 학생을 한 명 이상 선택하세요.");
    }
    const message = typeof text === "string" ? text.replace(/\r\n?/g, "\n").trim() : "";
    if (!message || message.length > 2000 || Array.from(message).length > 1000 || /[\x00-\x08\x0b\x0c\x0e-\x1f]/.test(message)) {
      throw new Error("피드백은 공백을 제외하고 1자 이상, 전체 1,000자 이내로 입력하세요.");
    }
    const targets = ids.filter(id => selected.includes(id));
    const numbers = Object.fromEntries(targets.map(id => [id, seat(id).attempts.at(-1).number]));
    pending = Object.freeze({test, ids:Object.freeze(targets), message, numbers:Object.freeze(numbers)});
    return pending;
  }

  function publish(check) {
    if (!pending || check !== pending) throw new Error("대상과 내용을 다시 미리보기 한 후 공개하세요.");
    pending = null;
    const allowed = eligible(check.test);
    if (check.ids.some(id => !allowed.includes(id) || seat(id).attempts.at(-1).number !== check.numbers[id])) {
      throw new Error("제출 상태가 바뀌어 아무에게도 공개하지 않았습니다. 대상을 다시 확인하세요.");
    }
    for (const id of check.ids) {
      const {attempts} = seat(id);
      const {test, message} = check;
      const number = check.numbers[id];
      const note = Object.freeze({test, message, number, acknowledged:false});
      attempts[number - 1] = Object.freeze({...attempts[number - 1], note});
    }
    return check.ids.length;
  }

  function acknowledge(id, number = student(id).note?.number) {
    const {attempts} = seat(id);
    const original = Number.isInteger(number) && attempts[number - 1];
    if (!original?.note) throw new Error("해당 제출에 공개된 피드백이 없습니다.");
    if (!original.note.acknowledged) {
      const note = Object.freeze({...original.note, acknowledged:true});
      attempts[number - 1] = Object.freeze({...original, note});
    }
    return attempts[number - 1].note;
  }

  function followup(id) {
    const {note, attempts, latest, previousBest} = student(id);
    if (!note) return null;
    const baseline = attempts[note.number - 1];
    const retried = latest.number > note.number;
    const improved = [], regressed = [], repeated = [];
    if (retried) baseline.results.forEach((before, i) => {
      const after = latest.results[i];
      if (before.match !== after.match) (after.match ? improved : regressed).push(i + 1);
      else if (!after.match) repeated.push(i + 1);
    });
    return {id, note, baseline, latest, previousBest, retried, improved, regressed, repeated,
      delta:retried ? latest.points - baseline.points : null,
      diff:retried ? diff(baseline.code, latest.code) : {lines:[], truncated:false}};
  }

  // Limit line alignment and rendering even for a paste with 24,000 newlines.
  // For oversized inputs keep the first change and two preceding context lines.
  function diff(before, after) {
    const left = before.split(/\r\n?|\n/), right = after.split(/\r\n?|\n/);
    const limit = 160;
    const truncated = Math.max(left.length, right.length) > limit;
    let first = 0;
    if (truncated) {
      while (first < Math.min(left.length, right.length) && left[first] === right[first]) first++;
      first = first === left.length && first === right.length ? 0 : Math.max(0, first - 2);
    }
    const a = left.slice(first, first + limit), b = right.slice(first, first + limit);
    const lengths = Array.from({length:a.length + 1}, () => new Uint16Array(b.length + 1));
    for (let i = a.length - 1; i >= 0; i--) {
      for (let j = b.length - 1; j >= 0; j--) {
        lengths[i][j] = a[i] === b[j] ? 1 + lengths[i+1][j+1] : Math.max(lengths[i+1][j], lengths[i][j+1]);
      }
    }
    let i = 0, j = 0;
    const lines = [];
    while (i < a.length || j < b.length) {
      // A shifted line just beyond the displayed window is still unchanged.
      if ((i === a.length && left[first+i] === b[j]) || (j === b.length && right[first+j] === a[i])) break;
      const oldLine = first + i + 1, newLine = first + j + 1;
      if (a[i] === b[j]) {
        lines.push({kind:"same", text:a[i++], oldLine, newLine});
        j++;
      } else if (j === b.length || (i < a.length && lengths[i+1][j] >= lengths[i][j+1])) {
        lines.push({kind:"remove", text:a[i++], oldLine, newLine:null});
      } else {
        lines.push({kind:"add", text:b[j++], oldLine:null, newLine});
      }
    }
    return {lines, truncated};
  }

  return Object.freeze({ids, student, edit, submit, eligible, preview, publish, acknowledge, followup});
}
