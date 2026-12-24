const labels = {
  ok: "통과", pending: "대기", running: "진행 중", skipped: "미실시",
  timeout: "시간 초과", unsupported: "지원 확인", runtime: "실행 오류", mismatch: "결과 불일치"
};
const tips = {
  unsupported: "현재 브라우저에서 실행 기능을 사용할 수 없습니다. 최신 Chrome에서 열고, 계속되면 실습실 담당자에게 문의하세요.",
  timeout: "한 단계가 12초를 넘겼습니다. 사용하지 않는 탭을 닫고 다시 점검하세요.",
  runtime: "Python 실행이 중단됐습니다. 원본 파일을 Chrome으로 다시 열고, 계속되면 실습실 담당자에게 문의하세요.",
  mismatch: "예상과 다른 결과가 나왔습니다. 교수자에게 같은 회차의 새 파일을 받아 다시 점검하세요."
};
const get = id => document.getElementById(id);
const seat = get("seat");
const run = get("run");
const save = get("save");
let room, active, report;

function readRoom() {
  try {
    const value = JSON.parse(get("room").textContent);
    if (value && value.schema === "autograde.room.v1" &&
        Object.keys(value).length === 4 && typeof value.id === "string" &&
        /^[0-9a-f]{16}$/.test(value.id) &&
        Number.isInteger(value.count) && value.count >= 1 && value.count <= 120 &&
        Number.isSafeInteger(value.created) && value.created > 0) return value;
  } catch {
    // An incomplete file must not create an anonymous report.
  }
  return null;
}

function announce(state, text) {
  get("outcome").dataset.state = state;
  get("outcome").textContent = text;
}

function showStep(name, code) {
  const target = get(name);
  target.textContent = labels[code];
  target.dataset.state = code;
}

function controls(busy) {
  seat.disabled = busy;
  run.hidden = busy;
  run.disabled = busy;
  get("stop").hidden = !busy;
  get("actions").hidden = !report;
  save.disabled = !report;
}

function clear() {
  active?.abort();
  active = report = null;
  seat.removeAttribute("aria-invalid");
  get("seat-error").textContent = "";
  get("saved").textContent = "";
  run.textContent = "점검 시작";
  showStep("examples", "pending");
  showStep("isolation", "pending");
  controls(false);
  announce("ready", "좌석 번호를 입력하고 점검을 시작하세요. 두 단계에 최대 24초가 걸립니다.");
}

function usable(now) {
  if (room && now >= room.created - 120000 && now < room.created + 8 * 3600000) return true;
  clear();
  run.disabled = seat.disabled = true;
  announce("issue", !room ? "점검 회차를 읽을 수 없습니다. 교수자에게 새 파일을 받으세요." :
    "점검 회차가 만료됐거나 PC 시각이 맞지 않습니다. 교수자 PC와 시각 차이가 2분 이내인지 확인한 뒤 다시 여세요. 발급 후 8시간이 지났다면 새 파일을 받으세요.");
  return false;
}

get("check").addEventListener("submit", async event => {
  event.preventDefault();
  if (active || !usable(Date.now())) return;
  clear();
  const number = Number(seat.value);
  if (!/^[0-9]{1,3}$/.test(seat.value) || number < 1 || number > room.count) {
    seat.setAttribute("aria-invalid", "true");
    get("seat-error").textContent = "1부터 " + room.count + " 사이의 좌석 번호를 숫자로 입력하세요.";
    seat.focus();
    return;
  }

  const job = window.AbortController ? new AbortController() : {abort() {}};
  active = job;
  const start = performance.now();
  controls(true);
  get("stop").focus();
  const {examples, isolation} = await pythonProbes(data)(job.signal, phase => {
    if (active !== job) return;
    if (phase === "isolation") showStep("examples", "ok");
    showStep(phase, "running");
    announce("running", number + "번 좌석 · " + (phase === "examples" ?
      "Python으로 예제 세 개를 실행하고 있습니다." : "새 Python 환경에서 한글과 줄바꿈을 확인하고 있습니다."));
  });
  if (active !== job) return;
  showStep("examples", examples);
  active = null;
  const checked = Date.now();
  if (!usable(checked)) return;
  const elapsed = Math.round(performance.now() - start);
  if (elapsed < 0 || elapsed > 120000) {
    clear();
    announce("issue", "점검 화면이 오래 중단됐습니다. 이 탭을 열어 둔 채 다시 점검하세요.");
    return;
  }
  showStep("isolation", isolation);
  report = {schema: "autograde.desk.v1", room: room.id, seat: number, checked, elapsed, examples, isolation};
  const result = examples === "ok" ? isolation : examples;
  const detail = result === "ok" ? "두 항목 통과 · " + (elapsed / 1000).toFixed(1) + "초" : tips[result];
  announce(result === "ok" ? "ok" : "issue",
    number + "번 좌석 · " + detail + " 결과 파일을 저장해 교수자에게 전달하세요.");
  run.textContent = "다시 점검";
  controls(false);
  save.focus();
});

seat.addEventListener("input", clear);
get("stop").addEventListener("click", () => {
  clear();
  announce("ready", "점검을 중지했습니다. 같은 좌석에서 다시 시작할 수 있습니다.");
  run.focus();
});
get("reset").addEventListener("click", () => {
  clear();
  seat.value = "";
  seat.focus();
});
window.addEventListener("pagehide", () => {
  clear();
  seat.value = "";
});
window.addEventListener("pageshow", () => usable(Date.now()));

save.addEventListener("click", () => {
  const now = Date.now();
  if (!report || !usable(now)) return;
  if (report.seat !== Number(seat.value) || report.checked > now + 120000) {
    clear();
    announce("issue", "좌석 번호나 PC 시각이 바뀌었습니다. 다시 점검하세요.");
    return;
  }
  const link = document.createElement("a");
  const file = new Blob([JSON.stringify(report) + "\n"], {type: "application/json"});
  link.href = URL.createObjectURL(file);
  link.download = "autograde-" + room.id + "-seat-" + String(report.seat).padStart(3, "0") + ".json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 30000);
  get("saved").textContent = "다운로드 목록에서 " + link.download + " 파일을 확인하세요. 공용 PC라면 전달 후 남은 사본을 지우세요.";
});

const notices = get("notices");
notices.addEventListener("toggle", () => {
  if (!notices.open || notices.children.length > 1) return;
  for (const notice of data.notices) {
    const details = document.createElement("details");
    const title = document.createElement("summary");
    const text = document.createElement("pre");
    title.textContent = notice.title;
    text.textContent = notice.url + "\n\n" + notice.text;
    text.tabIndex = 0;
    details.append(title, text);
    notices.append(details);
  }
});

room = readRoom();
if (usable(Date.now())) {
  get("batch").textContent = "회차 " + room.id;
  seat.placeholder = "1 ~ " + room.count;
  clear();
}
