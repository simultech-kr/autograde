// Projector and public practice share a single in-memory editor.
// Neither the prediction nor the exploratory run counts as an example pass.
const quizSets = {
  split: [71,72,69,70,70,75],
  equal: [71,72,70,70,70,75],
  early: [80,82,94,53,75,88],
  none: [69,51,65,0,62,57]
};
const scorePattern = /^(?:0|[1-9]\d?|100)$/;
const scoreBoxes = quizSets.split.map((_,i) => {
  const label = element("label", (i+1)+"회차");
  const box = element("input");
  box.inputMode = "numeric";
  box.autocomplete = "off";
  box.setAttribute("aria-describedby","hint-scores");
  box.addEventListener("input", changed);
  box.addEventListener("focus", () => box.select());
  label.append(box);
  $("score-list").append(label);
  return box;
});
const guesses = Array.from({length:7},(_,n) => {
  const label = element("label");
  const option = element("input");
  option.type = "radio";
  option.name = "prediction";
  option.value = n;
  option.autocomplete = "off";
  option.onchange = () => { $("begin").disabled = !readScores(); };
  label.append(option,element("span",n+"회"));
  $("predictions").append(label);
  return option;
});
let position = 0;
function readScores() {
  if (scoreBoxes.some(box => !scorePattern.test(box.value))) return null;
  return scoreBoxes.map(box => Number(box.value));
}
function changed() {
  const invalid = [];
  for (const [i,box] of scoreBoxes.entries()) {
    const bad = !scorePattern.test(box.value);
    box.setAttribute("aria-invalid", String(bad));
    if (bad) invalid.push(i+1);
  }
  const values = readScores();
  $("scenario").value = Object.keys(quizSets).find(k => String(quizSets[k]) === String(values)) || "edit";
  $("invalid-score").hidden = invalid.length === 0;
  $("invalid-score").textContent = invalid.length ?
    invalid.join(", ")+"회차 점수를 확인하세요. 0부터 100까지 숫자 하나를 입력하세요." : "";
  $("skip").disabled = $("practice").disabled = invalid.length > 0;
  $("sequence-feedback").textContent = "";
  beginAgain();
}
function pick(key) {
  for (const [i,box] of scoreBoxes.entries()) box.value = quizSets[key][i];
  changed();
}
function beginAgain() {
  for (const option of guesses) option.checked = false;
  $("begin").disabled = true;
  displayStep(0);
}
function stats(values) {
  let count = 0, now = 0, best = 0;
  return values.map((value,i) => {
    const pass = value >= 70;
    if (pass) count++;
    const earlier = best;
    now = pass ? now + 1 : 0;
    best = Math.max(best,now);
    return {i, value, pass, count, now, best, earlier};
  });
}
function displayStep(step) {
  const scores = readScores();
  if (step > 0 && !scores) return;
  position = step;
  const rows = stats(scores ? scores.slice(0,step) : []);
  const current = rows.at(-1);
  const guessed = guesses.find(radio => radio.checked);
  $("steps").replaceChildren();
  for (const [i,box] of scoreBoxes.entries()) {
    const label = box.parentElement;
    const row = element("tr"), info = rows[i];
    const first = element("th",i+1);
    first.scope = "row";
    row.append(first);
    for (const v of [scores ? scores[i] : (box.getAttribute("aria-invalid")==="true" ? "—" : box.value),
      info ? (info.pass ? "통과" : "미통과") : "—", info?.now ?? "—", info?.best ?? "—"]) row.append(element("td",v));
    for (const tag of [row,label]) {
      if (info) tag.dataset.pass = info.pass ? "yes" : "no";
      else delete tag.dataset.pass;
      if (i === step-1) tag.setAttribute("aria-current","step");
      else tag.removeAttribute("aria-current");
    }
    $("steps").append(row);
  }
  $("progress").textContent = step+" / 6";
  $("now").textContent = current?.now ?? 0;
  $("best").textContent = current?.best ?? 0;
  $("guessing").hidden = step > 0;
  $("stepping").hidden = step === 0;
  $("reason").replaceChildren();
  $("step").textContent = $("my-guess").textContent = "";
  if (!current) return;
  $("my-guess").textContent = guessed ? "내 예상 "+guessed.value+"회" : "예상 건너뜀";
  $("step").textContent = step+" / 6  ·  "+current.value+"점  "+(current.pass ? "통과" : "미통과");
  const reason = !current.pass ? "70점 미만이라 현재 기록은 0회로 돌아갑니다. 최장 기록은 "+current.best+"회로 유지됩니다."
    : (current.value === 70 ? "70점도 통과입니다. " : "")+"현재 "+current.now+"회로 늘었습니다. "+
    (current.best > current.earlier ? "최장 기록도 "+current.best+"회로 바뀝니다." : "최장 기록은 "+current.best+"회로 유지됩니다.");
  $("reason").append(element("p",reason));
  if (step === scores.length) {
    let outcome = guessed ? (Number(guessed.value)===current.best ? "예상과 일치합니다. " : "예상과 다릅니다. ") : "";
    outcome += "총 "+current.count+"회 통과했고, 최장 연속 기록은 "+current.best+"회입니다.";
    if (current.count!==current.best && Number(guessed?.value)===current.count)
      outcome += " 끊긴 구간들의 길이를 서로 더하지 마세요.";
    $("reason").append(element("p",outcome));
  }
  $("forward").textContent = step === 6 ? "Python으로 풀기 →" : "다음 점수 →";
}
function viewEditor(show, focus=true) {
  if (active || (show && !readScores())) return;
  $("experiment").hidden = show;
  $("editor").hidden = !show;
  $(show?"walk":"practice").removeAttribute("aria-current");
  $(show?"practice":"walk").setAttribute("aria-current","step");
  document.title = show ? "70점 이상 최장 연속 통과 · Python 실습실" : "연속 통과 예측 · Autograde";
  if (show) {
    $("sequence-text").textContent = readScores().join(" ");
    $("task").tabIndex = $("task").scrollHeight > $("task").clientHeight ? 0 : -1;
  }
  if (focus) {
    $(show ? "title" : "question").focus({preventScroll:true});
    window.scrollTo(0,0);
  }
}
function advance() {
  if (position === 6) return viewEditor(true);
  displayStep(position+1);
  $("forward").focus({preventScroll:true});
}
$("scenario").onchange = () => pick($("scenario").value);
$("start-over").onclick = () => pick("split");
$("begin").onclick = advance;
$("skip").onclick = () => { for (const radio of guesses) radio.checked = false; advance(); };
$("forward").onclick = advance;
$("backward").onclick = () => {
  displayStep(position-1);
  if (!position) (guesses.find(radio=>radio.checked) || guesses[0]).focus();
};
$("again").onclick = () => { beginAgain(); guesses[0].focus(); };
$("walk").onclick = () => viewEditor(false);
$("practice").onclick = () => viewEditor(true);
$("trial").onclick = () => {
  const scores = readScores();
  if (active || !scores) return;
  const expected = String(stats(scores).at(-1).best);
  const note = $("sequence-feedback");
  tone(note,"","Python 실행 중…");
  execute([scores.join(" ")+"\n"], (items,error) => {
    const result = items?.[0];
    if (!result || result.error) {
      tone(note,"warn",error || result?.error || "실행을 중단했습니다.");
      return;
    }
    const answer = {output:expected+"\n",input:scores.join(" ")};
    const ok = passes(result,answer);
    const out = display(result.stdout);
    const brief = out.length > 55 ? out.slice(0,55)+"…" : out || "(출력 없음)";
    tone(note,ok?"ok":"warn","기대 "+expected+" · 내 출력 "+brief+" · "+
      (ok ? "일치합니다." : difference(answer,result)));
  });
};
function streakHint(item, actual) {
  if (!/^-?\d+\n$/.test(actual)) return "";
  if (actual === "-1\n") return "시작 코드의 return -1이 남아 있는지 확인하세요. 지금까지 가장 길었던 통과 횟수를 반환해야 합니다.";
  if (!item.input) return "";
  const {best,now,count} = stats(item.input.trim().split(/\s+/).map(Number)).at(-1);
  if (count !== best && Number(actual)===count)
    return item.input.trim()==="71 72 69 70 70 75" ?
      "통과한 점수는 모두 5개이지만 중간에 69점이 있습니다. 69점 앞의 2회와 뒤의 3회를 더하지 말고 더 긴 구간을 찾으세요." :
      "통과한 점수를 모두 세었는지 확인하세요. 70점 미만의 점수에서 구간을 나눠 가장 긴 구간을 찾으세요.";
  if (now !== best && Number(actual)===now)
    return "마지막 연속 횟수만 돌려주었는지 확인하세요. 통과하지 못한 점수를 만나도 앞 구간의 최장 기록은 기억해야 합니다.";
  return "70점도 통과에 포함했는지, 70점 미만일 때 현재 연속 횟수만 0으로 바꿨는지 확인하세요.";
}
function clearLesson() {
  $("journey").hidden = false;
  pick("split");
  viewEditor(false,false);
}
source.addEventListener("input", () => { $("sequence-feedback").textContent = ""; });
