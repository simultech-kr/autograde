// State belongs to this tab and this exercise. An example run never enters the grade history.
const get = name => document.getElementById(name);
const data = JSON.parse(get("runtime").textContent);
const editor = get("code"), sheet = get("sheet"), content = get("content");
const bike = data.lessons.find(item => item.key === "bicycle");
if (data.featured && location.hash !== "#standard") Object.assign(bike, data.featured);
const points = value => Number(value.toFixed(8)).toLocaleString("ko-KR",{maximumFractionDigits:8}) + "점";
const encoder = new TextEncoder();
const attempts = [];
const MAX_ATTEMPTS = 30;
let lesson, pending, revision = 0, selected = 0, basis = "latest";
let emptyCasesFor = null;
let baseline = "", edited = false;
function node(tag, text, style) {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text;
  if (style) el.className = style;
  return el;
}
function button(id, text, action, style) {
  const element = node("button",text,style);
  element.id = id;
  element.onclick = action;
  return element;
}
function pressed(id, state) {
  get(id).setAttribute("aria-pressed",String(state));
}
function announce(text) {
  if (get("live").textContent !== text) get("live").textContent = text;
}
function message(text, kind = "") {
  const line = get("status");
  line.className = "summary " + kind;
  line.textContent = text;
  announce(text);
}
function panel(title, ...items) {
  get("sheet-title").textContent = title;
  get("problem").textContent = "";
  content.replaceChildren(...items);
  sheet.scrollTop = 0;
  if (!sheet.open) sheet.showModal();
  get("close").focus();
}
function confirmAction(title, note, yes, action) {
  panel(title, node("p", note), button("accept", yes, () => {
    sheet.close();
    action();
  }, "primary"),button("cancel","취소",()=>sheet.close()));
  get("cancel").focus();
}
function tip(title, text, suggest = false) {
  get("tip-title").textContent = title;
  get("tip-body").textContent = text;
  get("revise").hidden = !suggest;
}
function instruction() {
  // @@BEGIN_GUIDE@@
  if (lesson === bike && editor.value === bike.initial) {
    if (!attempts.length) {
      tip("처음 코드로 시작 점수를 확인하세요", "예제만 실행하면 점수가 남지 않습니다. 코드를 고치기 전에 모의 제출을 눌러 보세요.");
    } else {
      tip("처음 코드가 열렸습니다", "다시 모의 제출을 누르면 이번 점수와 이전 최고점을 비교할 수 있습니다.");
    }
    return;
  }
  // @@END_GUIDE@@
  if (lesson === bike && editor.value === bike.initial) {
    tip("31분을 빌렸는데 왜 0원일까요?", "모의 제출을 눌러 보세요. 입력별 출력과 점수를 확인한 뒤 3행의 계산을 고쳐 봅니다.");
  } else {
    tip("공개 예제와 전체 채점", "예제만 실행하면 이력이 남지 않습니다. 모의 제출하면 모든 항목을 검사하고 현재 코드를 이 탭에 기록합니다.");
  }
}
function exampleTests() {
  return lesson.tests.filter(test => test.public && test.practice);
}
function changeLabel(current, prior) {
  if (!prior) return "첫 제출";
  const difference = Number((current.points - prior.points).toFixed(8));
  return difference ? (difference > 0 ? "+" : "−") + points(Math.abs(difference)) : "변동 없음";
}
function numberLines() {
  get("numbers").textContent = editor.value.split("\n").map((_, i) => i+1).join("\n");
  get("numbers").scrollTop = editor.scrollTop;
}
function sync() {
  const busy = !!pending;
  editor.readOnly = busy;
  for (const id of ["open","samples","tools","history","description","notices","clear","revise","edit-again"]) get(id).disabled = busy;
  const n = exampleTests().length;
  get("examples").hidden = !n || busy;
  get("examples").disabled = busy || !n;
  get("submit").disabled = busy || attempts.length >= MAX_ATTEMPTS;
  get("submit").hidden = busy;
  get("submit").textContent = attempts.length ? "다시 모의 제출" : "모의 제출";
  get("stop").hidden = !busy;
  get("count").textContent = attempts.length;
  get("compare-area").hidden = busy || !attempts.length;
  get("state").textContent = busy ? "Python 실행 중" :
    edited ? "코드 수정됨" : attempts.length && attempts.at(-1).code === editor.value ?
      attempts.length + "차 제출본" : "Python " + data.version;
  get("limits").textContent = (n ? "Ctrl 또는 ⌘ + Enter로 예제를 실행합니다. " : "") +
    "코드와 기록은 이 탭에서만 유지됩니다." +
    (attempts.length >= MAX_ATTEMPTS ? " 30회에 도달했습니다. 새로 시작하려면 초기화를 누르세요." : "");
}
function ioCell(label, value, reveal) {
  const block = node("div");
  const text = value.replace(/\r\n/g,"\n");
  const visible = reveal ? text.replaceAll(" ","·").replaceAll("\t","⇥").replaceAll("\n","↵\n") : text;
  block.append(node("small",label),node("pre",text === "" ? "(비어 있음)" : visible));
  return block;
}
function showTests(target, tests, results, expand = false) {
  // Do not rebuild dozens of disclosures on each keystroke.
  if (target === "cases") {
    if (!results && emptyCasesFor === lesson) return;
    emptyCasesFor = results ? null : lesson;
  }
  const list = get(target);
  list.replaceChildren();
  const first = results?.findIndex(r => !r.match);
  for (const [i, test] of tests.entries()) {
    const row = results?.[i];
    const box = node("details");
    const head = node("summary");
    // Projector-safe. No hidden title, raw output or exception is sent to the DOM.
    const label = test.public ? test.title : "비공개 테스트 " + (i+1);
    const state = row ? (row.match ? "통과" : row.error ? "실행 오류" : "수정 필요") : test.public ? "공개" : "비공개";
    head.append(node("b",label));
    if (tests === lesson.tests) head.append(node("small",points(test.weight)));
    head.append(node("span",state,"flag" + (row ? (row.match ? " ok" : " fail") : "")));
    const detail = node("div",undefined,"detail");
    if (test.evaluation) detail.append(node("p",test.evaluation));
    if (test.public) {
      const columns = node("div",undefined,"io");
      const whitespace = row && !row.match && !row.error &&
        row.stdout.replace(/\s+/g,"") === test.output.replace(/\s+/g,"");
      columns.append(ioCell("입력",test.input,false),ioCell("기대 출력",test.output,whitespace));
      if (row) columns.append(ioCell("내 출력",row.stdout,whitespace));
      detail.append(columns);
      if (row?.error) detail.append(node("pre",(row.line ? row.line+"행 · " : "") + row.error,"fail"));
      if (whitespace) detail.append(node("p","공백 또는 줄바꿈을 확인하세요. · 공백, ↵ 줄바꿈, ⇥ 탭입니다.","small"));
    } else {
      detail.append(node("p","비공개 항목의 입력과 출력은 표시하지 않습니다.","small"));
    }
    if (row && !row.match && test.hint) detail.append(node("p","힌트 · " + test.hint,"fail"));
    box.append(head,detail);
    box.open = expand && i === first;
    list.append(box);
  }
}
function resetResult() {
  get("mode").textContent = "채점 결과";
  get("scope").textContent = "전체 " + lesson.tests.length + "개 항목";
  get("current-label").textContent = "이번 점수";
  get("current").textContent = "—";
  get("previous-label").textContent = "이전 최고";
  get("previous").textContent = attempts.length ? points(rehearsalBest(attempts).points) : "—";
  get("passed").textContent = "—";
  showTests("cases",lesson.tests);
  message(edited || attempts.length ? "현재 코드의 결과는 다시 실행하면 표시됩니다." : "항목을 펼쳐 평가 기준을 확인하세요.");
}
function newCode(source, custom = false) {
  if (pending) return;
  editor.value = source;
  baseline = custom ? null : editor.value;
  editor.scrollTop = 0;
  editor.scrollLeft = 0;
  onEdit();
}
function onEdit() {
  edited = editor.value !== baseline;
  numberLines();
  if (pending) return;
  resetResult();
  instruction();
  sync();
}
function showWork() {
  get("workspace").hidden = false;
  get("timeline").hidden = true;
  pressed("work",true);
  pressed("history",false);
}
function loadLesson(next) {
  revision++;
  lesson = next;
  attempts.length = 0;
  selected = 0;
  basis = "latest";
  emptyCasesFor = null;
  get("title").textContent = lesson.title;
  if (data.featured) {
    const total = lesson.tests.reduce((sum, test) => sum + test.weight, 0);
    const count = exampleTests().length;
    get("rubric").textContent = "연습 " + count + "개 · 전체 " + lesson.tests.length + "개 · " + points(total) + " 만점";
  }
  get("intro").textContent = lesson === bike ?
    "처음 30분은 무료입니다. 이후 10분마다 500원을 받고 남은 1분도 한 구간으로 계산합니다. 최대 요금은 3,000원입니다." :
    "";
  if (lesson !== bike) {
    const intro = lesson.description.split("\n").find(line=>line.trim() && !line.startsWith("#"));
    inline(get("intro"), intro ? intro.slice(0,160)+(intro.length>160?"…":"") :
      "문제 전문을 열어 입력과 출력 조건을 확인하세요.");
  }
  for (const id of ["list","changes","diff","breakdown","version","graded"]) get(id).replaceChildren();
  showWork();
  newCode(lesson.initial || lesson.starter);
}
function showResult(attempt, tests, example) {
  const {points:earned, maximum, passed, results} = attempt;
  const good = passed === tests.length;
  const previous = rehearsalBest(example ? attempts : attempts.slice(0,-1));
  get("mode").textContent = example ? "공개 예제 결과" : attempts.length + "차 모의 제출";
  get("scope").textContent = example ? "점수 기록 안 함" : "총 " + points(maximum);
  get("current-label").textContent = example ? "예제 실행" : "이번 점수";
  get("current").textContent = example ? (good ? "통과" : "확인") : points(earned);
  get("previous").textContent = previous ? points(previous.points) : "—";
  get("passed").textContent = passed + " / " + tests.length;
  showTests("cases",tests,results,true);
  const first = results.findIndex(result => !result.match);
  const result = good ? (example ? "공개 예제를 모두 통과했습니다. 모의 제출로 전체를 확인하세요." :
    "모든 채점 항목을 통과했습니다.") : (first + 1) + "번 항목부터 확인하세요.";
  const prefix = !example && attempts.length > 1 ? "직전 대비 " + changeLabel(attempt, attempts.at(-2)) + " · " : "";
  message(prefix + result,good ? "ok" : "fail");
  // @@BEGIN_GUIDE@@
  if (lesson === bike) {
    // Example runs never create a grade. Do not encourage replacing the
    // starting code until its result can actually be compared in history.
    const initial = editor.value === bike.initial;
    if (example && initial && !attempts.length) {
      tip("아직 점수가 기록되지 않았습니다", "31분 요금이 왜 0원인지 살펴보세요. 이대로 모의 제출을 누르면 첫 점수와 수정 힌트를 볼 수 있습니다.");
      return;
    }
    if (example && initial && attempts.at(-1)?.code !== editor.value) {
      tip("처음 코드의 예제 결과입니다", "점수는 그대로입니다. 다시 모의 제출을 눌러 이전 최고점과 비교하세요.");
      return;
    }
    if (!example && good && !previous) {
      tip("첫 제출에서 모든 항목을 통과했습니다", "코드 불러오기 → 처음 코드를 선택하고 다시 모의 제출해 보세요. 이번 점수와 이전 최고점을 비교할 수 있습니다.");
      return;
    }
    if (!example && initial && previous && previous.points > earned) {
      tip("최신 제출과 최고점을 비교하세요", "점수와 코드 비교하기를 누르고 최신 제출과 최고점을 번갈아 선택하세요. 어떤 코드가 성적에 반영되는지 확인할 수 있습니다.",true);
      return;
    }
  }
  // @@END_GUIDE@@
  if (lesson === bike && editor.value === bike.initial && !good) {
    tip("3행에서 나머지를 반영해 보세요", "31분의 유료 시간은 1분입니다. 1 // 10은 0이므로 9를 더해 올림한 다음 다시 모의 제출해 보세요.",true);
  } else if (example) {
    tip("예제 실행은 제출 이력에 남지 않습니다", "모의 제출로 채점 전용 항목까지 확인할 수 있습니다.");
  } else if (good && lesson === bike) {
    tip("더 낮은 점수로 다시 제출하면 어떻게 될까요?", "코드 불러오기에서 처음 코드를 선택한 뒤 다시 모의 제출하세요. 제출 이력에서 최신 제출과 최고점을 비교할 수 있습니다.");
  } else if (good) {
    tip("통과한 코드를 다시 확인하세요", "제출 이력에서 점수와 코드를 확인하거나 다른 버전부터 실습을 이어갈 수 있습니다.");
  } else {
    tip("수정한 코드로 다시 도전하세요", "수정 필요 또는 실행 오류가 표시된 항목을 펼쳐 평가 기준과 힌트를 확인하세요.");
  }
}
async function execute(example) {
  if (pending || sheet.open || get("workspace").hidden || (!example && attempts.length >= MAX_ATTEMPTS)) return;
  const code = editor.value;
  const tests = example ? exampleTests() : lesson.tests;
  if (!tests.length) return;
  resetResult();
  if (!code.trim() || code.includes("\0") || code.length > 24000 || encoder.encode(code).length > 32768) {
    message("실행할 코드를 확인하세요. 최대 24,000자, UTF-8 32 KiB입니다.","fail");
    editor.focus();
    return;
  }
  const job = new AbortController();
  pending = job;
  sync();
  tip("입력별로 코드를 실행하고 있습니다", "중지하면 채점 중인 결과는 기록하지 않습니다.");
  message("Python 실행 준비 중…");
  get("stop").focus({preventScroll:true});
  try {
    const rows = await simulate(code,tests,job.signal,(done,total)=>{
      if (pending === job) message("Python 실행 중 · "+done+" / "+total);
    });
    if (pending !== job || job.signal.aborted || editor.value !== code) return;
    const score = rehearsalScore(tests,rows);
    const attempt = {...score,code,number:attempts.length+1,time:new Date().toLocaleTimeString("ko-KR",{hour12:false})};
    if (!example) {
      attempts.push(attempt);
      baseline = code;
      edited = false;
    }
    showResult(attempt,tests,example);
  } catch (error) {
    if (pending === job) {
      instruction();
      message((job.signal.aborted ? "실행을 중지했습니다." : error.message) + " 제출 이력은 바뀌지 않았습니다.","fail");
    }
  } finally {
    if (pending === job) {
      pending = null;
      sync();
      if (matchMedia("(max-width:900px)").matches) {
        get("results").focus({preventScroll:true});
        get("results").scrollIntoView({block:"start"});
      } else get(example ? "examples":"submit").focus({preventScroll:true});
    }
  }
}

function displayDiff(previous, item) {
  // Compare the changed range in linear space, even for a 24k-line paste.
  const old = previous ? previous.code.split("\n") : [];
  const now = item.code.split("\n");
  let begin = 0, end = 0;
  while (begin < old.length && old[begin] === now[begin]) begin++;
  while (end < Math.min(old.length, now.length) - begin && old.at(-1-end) === now.at(-1-end)) end++;
  const before = old.slice(begin,old.length-end);
  const after = now.slice(begin,now.length-end);
  const box = get("diff");
  box.replaceChildren();
  const lines = (values,mark,style) => {
    if (values.length) {
      const group = node("div", values.map(line=>mark+"  "+line).join("\n"),style);
      box.append(group);
    }
  };
  lines(now.slice(0,begin)," ","");
  lines(before,"−","minus");
  lines(after,previous ? "+" : " ",previous ? "plus" : "");
  if (end) lines(now.slice(-end)," ","");
  get("changes").textContent = !previous ? "첫 제출 코드" : previous.code === item.code ?
    "직전 제출과 코드가 같습니다." :
    previous.number+"차 대비 " + (begin+1) + "행부터 변경된 구간 · − 이전 코드 / + 선택한 코드";
  box.scrollTop = Math.max(0,(begin - 2) * 25);
}
function renderHistory(index) {
  const latest = attempts.at(-1);
  const best = rehearsalBest(attempts);
  const choice = basis === "best" ? best : latest;
  const item = attempts[index] || choice;
  const prior = attempts[item.number-2];
  selected = item.number-1;
  pressed("latest",basis === "latest");
  pressed("best",basis === "best");
  get("graded").textContent = choice.number+"차 · "+points(choice.points);
  const list = get("list");
  list.replaceChildren();
  for (const entry of attempts.slice().reverse()) {
    const option = button("attempt-"+entry.number,"",()=>{
      renderHistory(entry.number-1);
      get("attempt-"+entry.number).focus({preventScroll:true});
      announce(get("version").textContent);
    });
    const labels = [entry.number+"차"];
    if (entry === latest) labels.push("최신");
    if (entry === best) labels.push("최고");
    option.append(node("span",labels.join(" · ")),node("strong",points(entry.points)),
      node("small",entry.time),node("small",changeLabel(entry,attempts[entry.number-2])));
    option.setAttribute("aria-pressed",String(entry === item));
    list.append(option);
  }
  get("version").textContent = item.number+"차 코드 · "+points(item.points);
  displayDiff(prior,item);
  showTests("breakdown",lesson.tests,item.results);
  get("breakdown-label").textContent = item.passed + " / " + lesson.tests.length + "개 통과";
}
function showHistory() {
  if (pending) return;
  get("workspace").hidden = true;
  get("timeline").hidden = false;
  pressed("work",false);
  pressed("history",true);
  get("empty").hidden = !!attempts.length;
  get("records").hidden = !attempts.length;
  if (attempts.length) {
    basis = "latest";
    renderHistory();
  }
  get("history").focus();
}
function focusCode() {
  editor.focus();
  editor.scrollIntoView({block:"nearest"});
}
function replaceCode(source, fromHistory = false) {
  const apply = () => {
    sheet.close();
    showWork();
    newCode(source,fromHistory);
    focusCode();
    if (fromHistory) {
      tip("이전 제출본을 편집기에 불러왔습니다", "다시 모의 제출하기 전까지 점수와 이전 이력은 그대로 유지됩니다.");
    }
  };
  if (edited && source !== editor.value) {
    confirmAction("편집 중인 코드를 바꿀까요?", "제출하지 않은 수정 내용은 사라집니다. 이전 제출 이력은 유지됩니다.","코드 바꾸기", apply);
  } else apply();
}
function offerLesson(next) {
  const apply = () => {
    sheet.close();
    loadLesson(next);
    get("title").focus();
  };
  if (attempts.length || edited || !lesson.key) {
    confirmAction("과제를 바꿀까요?", next.title + " 과제를 엽니다. 현재 코드와 모의 제출 이력 " +
      attempts.length + "건이 이 탭에서 사라집니다.","과제 바꾸기",apply);
  } else apply();
}
function chooseLesson() {
  const catalog = node("select");
  catalog.id = "catalog";
  for (const item of data.lessons) catalog.add(new Option(item.topic+" · "+item.title,item.key));
  catalog.value = lesson.key || "bicycle";
  const selectLabel = node("label","기본 과제 12개");
  selectLabel.append(catalog);
  const pick = node("input");
  pick.type = "file";
  pick.id = "file";
  pick.accept = ".zip,application/zip";
  pick.autocomplete = "off";
  const fileLabel = node("label","직접 만든 교수자용 과제 ZIP");
  fileLabel.append(pick);
  const decimal = button("decimal",data.featured ? "120점 과제 · 학생용 시작 코드로 열기" : "소수 정밀도 예제 열기",()=>importFile(
    new Blob([Uint8Array.from(atob(data.decimal),ch=>ch.charCodeAt(0))])));
  const choose = button("choose","선택한 과제 열기",()=>{
    const chosen = data.lessons.find(item=>item.key === catalog.value);
    if (chosen) offerLesson(chosen);
  },"primary");
  async function importFile(file) {
    const token = ++revision;
    pick.disabled = decimal.disabled = choose.disabled = true;
    get("problem").textContent = "과제 구성을 확인하고 있습니다.";
    try {
      const next = await readLesson(file);
      if (revision !== token || !sheet.open || !pick.isConnected) return;
      offerLesson(next);
    } catch (error) {
      if (revision === token && sheet.open && pick.isConnected) {
        get("problem").textContent = error.message || "교수자용 Python ZIP 파일을 확인해 주세요.";
        pick.disabled = decimal.disabled = choose.disabled = false;
        pick.focus();
      }
    }
  }
  pick.onchange = ()=>{
    const [file] = pick.files;
    pick.value = "";
    if (file) importFile(file);
  };
  panel("과제 바꾸기",selectLabel,choose,decimal,fileLabel,
    node("p","교수자 편집기에서 저장한 단일 Python 과제 또는 포털의 ‘등록 자료 전체’ ZIP을 선택하세요. 파일을 읽어도 코드는 자동 실행되지 않습니다. 신뢰하는 과제만 사용하세요.","small"));
}
function samples() {
  const options = [node("p","선택하면 지금 편집 중인 코드를 바꿉니다. 모의 제출 이력은 유지됩니다.")];
  if (lesson.initial) options.push(button("initial","처음 코드 · 31분 계산 오류",()=>replaceCode(lesson.initial)));
  options.push(button("starter","학생용 시작 코드",()=>replaceCode(lesson.starter)),
    button("negative","교수자 예시 오답",()=>replaceCode(lesson.negative)),
    button("solution","교수자 정답 불러오기",()=>{
      confirmAction("정답을 화면에 표시할까요?","이 화면을 학생들과 공유하고 있다면 먼저 공유를 중지하세요.","정답 표시",()=>replaceCode(lesson.solution));
    }));
  panel("코드 불러오기",...options);
}
function tools() {
  function link(title,href) {
    const a = node("a",title+" ↗");
    a.rel = "noopener noreferrer"; a.target = "_blank"; a.href = href;
    return a;
  }
  panel("교수자 도구",
    node("h3","직접 만든 과제로 리허설하기"),
    node("p","편집기에서 문제와 배점을 수정하고 교수자 ZIP을 저장하세요. 이 탭에서 과제 바꾸기로 ZIP을 열면 실제 출력과 이력을 비교할 수 있습니다."),
    link("교수자 편집기 열기","MAKE-LESSON.html"),
    node("h3","서버에서 진행하는 수업 살펴보기"),
    node("p","기존 시연에는 미리 채점한 모의 학생의 화면과 점수 기록이 담겨 있습니다. 이 탭의 실습 결과와는 별도입니다."),
    link("기존 수업 예시 열기",data.featured ? "scores.html" : "examples.html"),
    node("p","현재 리허설은 교수자 PC에서만 실행됩니다. 실제 수업은 포털에서 채점 검증을 마친 후 과제를 공개하세요. 이 폴더 전체나 정답이 든 과제 ZIP을 학생에게 전달하지 마세요.","small"));
}
function credits() {
  const entries = data.notices.map(record=>{
    const group = node("details");
    group.append(node("summary",record.title),node("pre",record.url+"\n"+record.text));
    return group;
  });
  panel("Python 실행 환경과 고지",
    node("p","Python "+data.version+" · Pyodide "+data.pyodide+" · 실습용 브라우저 실행 환경"),
    node("p","각 입력은 별도의 환경에서 실행합니다. 패키지, 실행 시간, 시스템 기능은 실제 채점기와 다를 수 있습니다. 시험이나 공식 성적에는 포털을 사용하세요."),
    ...entries);
}
function clearTab() {
  pending?.abort();
  pending = null;
  sheet.close();
  content.replaceChildren();
  get("problem").textContent = "";
  get("sheet-title").textContent = "";
  loadLesson(bike);
}
get("work").onclick = showWork;
get("edit-again").onclick = ()=>{
  editor.focus({preventScroll:true});
  get("workspace").scrollIntoView({block:"start"});
};
get("history").onclick = get("compare").onclick = showHistory;
get("back").onclick = showWork;
get("latest").onclick = get("best").onclick = event=>{
  basis = event.currentTarget.id;
  renderHistory();
  announce("반영할 점수 " + get("graded").textContent);
};
get("resume").onclick = ()=>replaceCode(attempts[selected].code,true);
get("submit").onclick = ()=>execute(false);
get("examples").onclick = ()=>execute(true);
get("stop").onclick = ()=>pending?.abort();
get("samples").onclick = samples;
get("revise").onclick = ()=>{
  if (pending || lesson !== bike || editor.value !== bike.initial) return;
  newCode(bike.revision,true);
  focusCode();
  const start = editor.value.indexOf("(extra_minutes + 9)");
  editor.setSelectionRange(start,start+"(extra_minutes + 9) // 10".length);
  tip("3행을 수정했습니다", "다시 모의 제출하고 점수 변화를 확인하세요.");
};
get("tools").onclick = tools;
get("notices").onclick = credits;
get("open").onclick = chooseLesson;
get("description").onclick = ()=>panel(lesson.title,description(lesson));
get("close").onclick = ()=>sheet.close();
sheet.onclose = ()=>{
  if (!sheet.open) {
    revision++;
    get("problem").textContent = "";
    content.replaceChildren();
    get("sheet-title").textContent = "";
  }
};
get("clear").onclick = ()=>confirmAction("실습을 초기화할까요?",
  "불러온 과제, 작성한 코드와 모의 제출 이력을 지우고 첫 예시로 돌아갑니다. PC의 파일은 유지됩니다.","모두 초기화",clearTab);
editor.oninput = onEdit;
editor.onscroll = ()=>get("numbers").scrollTop = editor.scrollTop;
editor.onkeydown = event=>{
  if ((event.ctrlKey || event.metaKey) && event.key === "Enter" && !event.isComposing) {
    event.preventDefault();
    if (!event.repeat) execute(true);
  }
};
editor.onpaste = event=>{
  if (!event.clipboardData) return;
  const text = event.clipboardData.getData("text/plain").replace(/\r\n?/g,"\n");
  const combined = editor.value.slice(0,editor.selectionStart)+text+editor.value.slice(editor.selectionEnd);
  if (combined.length>24000 || encoder.encode(combined).length>32768 || combined.includes("\0")) {
    event.preventDefault();
    message("붙여넣을 코드를 줄여 주세요. 기존 코드는 유지했습니다.","fail");
  }
};
window.addEventListener("beforeunload",event=>{
  if (edited || pending) {
    event.preventDefault();
    event.returnValue = true;
  }
});
window.addEventListener("pagehide",clearTab);
window.addEventListener("pageshow",event=>{if (event.persisted) clearTab();});
if (data.featured) {
  const home = node("a","시연 안내 ↗","home-link");
  home.href = "START.html";
  home.target = "_blank";
  home.rel = "noopener noreferrer";
  const rubric = node("span", "", "tag");
  rubric.id = "rubric";
  document.querySelector(".context").append(rubric,home);
}
loadLesson(bike);

// Text-only Markdown subset for the portal's lesson prompts. Imported text can
// never create links, images, attributes, scripts or other executable markup.
function inline(parent, text) {
  for (const part of text.split(/(\x60[^\x60\n]+\x60|\*\*[^*\n]+\*\*)/)) {
    if (/^\x60.+\x60$/.test(part)) parent.append(node("code",part.slice(1,-1)));
    else if (/^\*\*.+\*\*$/.test(part)) parent.append(node("strong",part.slice(2,-2)));
    else parent.append(part);
  }
}
function description(item) {
  const area = node("article",undefined,"prompt");
  const lines = item.description.split("\n");
  const cells = line=>line.trim().slice(1,-1).split("|").map(v=>v.trim());
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (!line.trim() || (i === 0 && line.trim() === "# "+item.title)) continue;
    if (/^\x60{3}/.test(line)) {
      const code = [];
      while (++i < lines.length && !/^\x60{3}/.test(lines[i])) code.push(lines[i]);
      area.append(node("pre",code.join("\n")));
      continue;
    }
    if (/^\|.*\|\s*$/.test(line) && /^\|[- :|]+\|\s*$/.test(lines[i+1] || "")) {
      const table = node("table");
      const heading = table.createTHead().insertRow();
      for (const field of cells(line)) {
        const cell = node("th");
        cell.scope = "col";
        inline(cell,field);
        heading.append(cell);
      }
      const body = table.createTBody();
      i++;
      while (/^\|.*\|\s*$/.test(lines[i+1] || "")) {
        const row = body.insertRow();
        for (const field of cells(lines[++i])) inline(row.insertCell(),field);
      }
      area.append(table);
      continue;
    }
    const block = node(/^#{1,4} /.test(line)?"h3":"p");
    inline(block,line.replace(/^#{1,4} /,"").replace(/^- /,"• "));
    area.append(block);
  }
  return area;
}
