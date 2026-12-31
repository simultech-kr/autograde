"use strict";
(() => {
  const $ = id => document.getElementById(id);
  const version = "@VERSION@";
  const names = {standard: "표준판", google: "Google 연동판"};
  const checks = {
    api: ["채점 API", "채점 API 프로세스와 포털에서 사용하는 API 주소를 확인하세요."],
    api_route: ["IDE 경로", "Nginx가 /v1/ 경로를 유지하는지, IDE API가 /v1/healthz에 응답하는지 확인하세요."],
    instructor_login: ["교수자 로그인", "교수자 로그인 화면과 로그인 쿠키 설정, HTTPS 주소를 확인하세요."],
    instructor_portal: ["교수자 포털", "교수자 /app 화면과 정적 파일을 확인하세요. 새로 빌드한 화면과 서버 버전을 대조하세요."],
    next: ["Next.js", "Next.js 프로세스와 /app/healthz 응답을 확인하세요."],
    student_bootstrap: ["학생 로그인 준비", "학생 API의 로그인 준비 응답과 Nginx의 /student/api/ 연결을 확인하세요."],
    student_portal: ["학생 포털", "학생 /app/student 화면과 스크립트, 스타일 파일이 함께 열리는지 확인하세요."],
    web: ["웹 서비스", "설치 프로필과 웹 서비스의 실행 상태를 확인하세요."]
  };
  const fixes = {
    path: ["설치 경로 확인", "설치 소유자 계정과 서버 루트의 절대 경로를 확인하세요. 설치 ZIP을 푼 준비 폴더와 구분하세요."],
    state: ["설치 상태 확인", "진행 중인 갱신이나 복구 작업이 있는지 확인하세요. 설치 기록을 직접 편집하지 마세요."],
    release: ["서버 버전 확인", "이 점검 도구는 " + version + " 전용입니다. 다른 버전은 해당 버전의 도구로 확인하세요."],
    edition: ["설치판 확인", "처음 설치한 판과 선택한 판을 대조하세요. 활성화된 Google 기능만으로 판을 결정하지 마세요."],
    source: ["설치 소스 확인", "설치 원본과 해당 판의 배포 지문을 확인하세요. 원인이 확인될 때까지 수업을 열지 마세요."],
    python: ["Python 환경 확인", "설치된 Python 패키지와 서버 버전을 대조하세요. 실행 중인 환경에 패키지를 덧씌우지 마세요."],
    web: ["웹 빌드 확인", "현재 판의 웹 빌드와 정적 파일을 확인하세요. 다른 판의 웹 폴더를 사용하지 마세요."],
    changed: ["점검 중 변경 감지", "설치나 갱신이 끝난 뒤 점검을 처음부터 다시 실행하세요."]
  };
  const routine = [
    ["발행자와 배포 자료", "별도로 확인한 발행자 지문으로 서명과 신청한 설치판을 대조했습니다."],
    ["교수자와 학생 접속", "교내망에서 교수자 다중 인증과 학생 로그인을 각각 확인했습니다."],
    ["실습실 두 좌석", "다른 학생이 같은 좌석을 이어서 사용해도 이전 코드와 로그인 정보가 보이지 않습니다."],
    ["과제 수령과 채점", "두 학생이 IDE에서 과제를 받아 실행하고 제출해 각자의 결과를 확인했습니다."],
    ["재제출과 보고서", "최신 점수와 이전 최고점이 구분되고 보고서에 연결한 코드가 유지됩니다."],
    ["성적표 복원", "복원 초안은 학생에게 보이지 않고, 재공개한 뒤에도 본인 값과 선택한 열만 보입니다."],
    ["백업과 복구", "별도 시험 경로에서 백업 복원 연습을 마치고 제출물과 성적표를 대조했습니다."]
  ];
  let edition = "standard", scope = "local", result = null;
  const field = name => document.querySelector("input[name=" + name + "]:checked").value;
  const set = (id, text, tone = "") => {
    $(id).textContent = text;
    $(id).dataset.tone = tone;
  };
  const make = (tag, value) => {
    const element = document.createElement(tag);
    if (value) element.textContent = value;
    return element;
  };

  function configure() {
    const live = scope === "live";
    const tool = 'python3.12 -ISB ./check_gradebook_site.py --root "$root" --expect ' + edition;
    const lines = ["(", "  set -o pipefail", "  IFS= read -r -p '설치 폴더 전체 경로: ' root || exit 1",
      '  [[ "$root" == /* ]] || exit 1'];
    if (live) {
      lines.push('  if local_result=$(' + tool + '); then',
        '    python3.12 -B "$root/source/scripts/deploy/deploy.py" check --profile "$root/deployment.json" |',
        '      ' + tool + ' --routes-stdin',
        '  else', '    printf \'%s\\n\' "$local_result"', '    exit 1', '  fi');
    } else lines.push('  ' + tool);
    lines.push(")");
    set("command", lines.join("\n"));
    set("copied","");
    set("scopeHint", live ?
      "실행 중인 서버에서만 사용하세요. 파일이 일치할 때 설치된 점검 명령이 내부 주소와 설정된 HTTPS 주소에 접속합니다." :
      "네트워크 연결 없이 설치 파일만 대조합니다. 전산 담당자가 확인한 설치 경로에서 실행하세요.");
    set("selected", names[edition] + " · " + (live ? "파일과 접속" : "파일만"));
    const rows = [...routine];
    if (edition === "google") rows.splice(2, 0, ["Google 연동 설정",
      "기관에서 사용할 Google 로그인과 Classroom 조회를 각각 확인했습니다. 사용하지 않는 기능은 꺼 두었습니다."]);
    $("tasks").replaceChildren();
    for (const [title, detail] of rows) {
      const label = make("label"), box = make("input"), span = make("span");
      box.type = "checkbox";
      box.autocomplete = "off";
      span.append(make("b", title), make("small", detail));
      label.append(box, span);
      $("tasks").append(label);
    }
    resetInput();
  }

  function parse(raw) {
    const row = JSON.parse(raw);
    // Accept only the exact canonical output of this site's compact CLI, never a log.
    if (!row || typeof row !== "object" || raw !== JSON.stringify(row) ||
        Object.keys(row).join(",") !== "edition,https,installation,internal,ok,production_approved,release,routes" ||
        row.production_approved !== false || row.release !== version || !Object.hasOwn(names, row.edition) ||
        typeof row.edition !== "string" || typeof row.installation !== "string" ||
        !(row.installation === "verified" || Object.hasOwn(fixes, row.installation)) ||
        !["not_checked","passed","failed","invalid"].includes(row.routes)) throw Error();
    const verified = row.installation === "verified";
    if ((!verified && row.routes !== "not_checked") ||
        row.ok !== (verified && ["passed","not_checked"].includes(row.routes))) throw Error();
    if (["passed","failed"].includes(row.routes)) {
      for (const list of [row.internal, row.https]) {
        if (!Array.isArray(list) || list.some(x => typeof x !== "string" || !Object.hasOwn(checks,x)) ||
            list.join() !== [...new Set(list)].sort().join()) throw Error();
      }
      if ((row.internal.length + row.https.length === 0) !== (row.routes === "passed")) throw Error();
    } else if (row.internal !== null || row.https !== null) throw Error();
    return row;
  }

  function progress() {
    const total = $("tasks").childElementCount;
    const done = $("tasks").querySelectorAll(":checked").length;
    set("count", done + " / " + total + "건", done === total ? "good" : "");
    set("remaining", done === total ? "현장 확인 완료" : "남은 항목 " + (total - done) + "건");
    if (!result || !result.ok || result.routes !== "passed") {
      set("verdict", "설치 파일과 접속 경로를 모두 통과해야 현장 점검을 마칠 수 있습니다.");
    } else if (done < total) {
      set("verdict", "서버 점검 통과 · 실습실에서 남은 " + (total - done) + "건을 확인하세요.");
    } else {
      set("verdict", names[edition] + " · 현장 점검 항목을 모두 확인했습니다. 결과를 저장해 담당자에게 전달하세요.", "good");
    }
  }

  function show(title, advice, tone) {
    set("status", title);
    set("advice", advice);
    $("status").parentElement.dataset.tone = tone || "";
    progress();
  }

  function resetInput() {
    result = null;
    $("input").value = "";
    $("problems").replaceChildren();
    $("grid").replaceChildren();
    $("checks").hidden = true;
    $("checks").open = false;
    set("error", "");
    set("fileStatus", "확인 전");
    set("internalStatus", "미점검");
    set("httpsStatus", "미점검");
    show("아직 입력한 결과가 없습니다.", "서버 점검 명령을 실행하고 결과를 확인하세요.");
  }

  function inspect() {
    const raw = $("input").value.trim();
    resetInput();
    const reject = text => {set("error", text); $("input").focus();};
    let row;
    try { row = parse(raw); }
    catch { return reject("이 버전의 점검 도구가 출력한 JSON 한 줄만 그대로 붙여넣으세요."); }
    if (row.edition !== edition) return reject("다른 설치판의 결과입니다. 선택한 판과 명령을 확인하세요.");
    if (row.installation === "verified" && ((scope === "live") === (row.routes === "not_checked"))) {
      return reject("점검 범위가 다릅니다. 선택한 범위에 맞는 명령의 결과를 붙여넣으세요.");
    }
    result = row;
    if (row.installation !== "verified") {
      set("fileStatus","확인 필요","issue");
      show(...fixes[row.installation],"issue");
    } else {
      set("fileStatus","일치","good");
      if (row.routes === "not_checked") {
        show("설치 파일이 일치합니다.", "서버가 실행 중이면 ‘파일과 접속’을 선택하고 새 명령을 실행하세요.");
      } else if (row.routes === "invalid") {
        show("접속 결과를 읽지 못했습니다.", "서버가 실행 중인지 확인하고 명령 전체를 다시 실행하세요.", "issue");
      } else {
        renderRoutes(row);
      }
    }
    $("result").focus();
  }

  function renderRoutes(row) {
    const grid = $("grid");
    function line(values, header) {
      const cell = make("div");
      cell.className = "row";
      cell.setAttribute("role","row");
      for (const value of values) {
        const text = make("span", value);
        text.setAttribute("role", header ? "columnheader" : "cell");
        if (value === "실패") text.dataset.tone = "issue";
        cell.append(text);
      }
      grid.append(cell);
    }
    grid.setAttribute("role","table");
    grid.setAttribute("aria-label","경로별 점검 결과");
    line(["항목","내부","HTTPS"],true);
    for (const side of ["internal","https"]) {
      const n = row[side].length;
      set(side + "Status", n ? n + "건 실패" : "8건 통과", n ? "issue" : "good");
    }
    for (const [key, [label, help]] of Object.entries(checks)) {
      const internal = row.internal.includes(key), external = row.https.includes(key);
      line([label, internal ? "실패" : "통과", external ? "실패" : "통과"]);
      if (!internal && !external) continue;
      const box = make("div");
      box.className = "issue";
      const side = internal && external ? "내부·HTTPS" : internal ? "내부" : "HTTPS";
      box.append(make("b", label + " · " + side), make("p", help));
      $("problems").append(box);
    }
    $("checks").hidden = false;
    $("checks").open = !row.ok;
    if (row.ok) show("서버 점검을 통과했습니다.", "이제 실습실 좌석에서 로그인과 제출을 직접 확인하세요.", "good");
    else show("접속 경로를 확인하세요.", row.internal.length ?
      "내부 서비스부터 점검하세요. 수정한 뒤 같은 범위로 다시 확인합니다." :
      "내부 서비스는 정상입니다. 공개 주소의 인증서와 Nginx 전달 경로를 먼저 확인하세요.", "issue");
  }

  function ask(action, cancel) {
    const dialog = $("confirm");
    if (!result && !$("input").value && !$("tasks").querySelector(":checked")) return action();
    dialog.onclose = () => dialog.returnValue === "yes" ? action() : cancel();
    dialog.returnValue = "";
    dialog.showModal();
  }
  $("cancel").onclick = () => $("confirm").close("no");
  $("agree").onclick = () => $("confirm").close("yes");
  function select(name,value) {
    document.querySelector("input[name=" + name + "][value=" + value + "]").checked = true;
  }
  document.querySelectorAll('input[type="radio"]').forEach(radio => {
    radio.autocomplete = "off";
    radio.addEventListener("change", () => {
      if (radio.name === "edition") {
        ask(() => {edition = field("edition"); configure();}, () => select("edition",edition));
      } else {
        scope = field("scope");
        const prior = [...$("tasks").querySelectorAll("input")].map(x => x.checked);
        configure();
        $("tasks").querySelectorAll("input").forEach((x,i) => {x.checked = prior[i];});
        progress();
      }
    });
  });
  $("tasks").onchange = progress;
  $("input").oninput = () => {
    if (!result) return;
    const raw = $("input").value;
    const start = $("input").selectionStart;
    resetInput();
    $("input").value = raw;
    $("input").setSelectionRange(start,start);
  };
  $("inspect").onclick = inspect;
  $("select").onclick = async () => {
    const text = $("command").textContent;
    try {
      await navigator.clipboard.writeText(text);
      if (text === $("command").textContent) set("copied","명령을 복사했습니다.","good");
      return;
    } catch {
      if (text !== $("command").textContent) return;
      set("copied","명령을 선택했습니다. 복사 단축키를 사용하세요.");
    }
    const range = document.createRange();
    range.selectNodeContents($("command"));
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
  };
  $("print").onclick = () => window.print();
  function clear() {
    edition = "standard"; scope = "local";
    select("edition",edition); select("scope",scope);
    configure();
  }
  $("reset").onclick = () => ask(clear, () => {});
  const links = [...document.querySelectorAll("nav a")];
  function current() {
    const pos = links.filter(x => document.querySelector(x.hash).getBoundingClientRect().top <= 110);
    const bottom = window.scrollY + innerHeight >= document.documentElement.scrollHeight - 2;
    const selected = bottom ? links.at(-1) : pos.at(-1) || links[0];
    for (const link of links) {
      if (link === selected) link.setAttribute("aria-current","location");
      else link.removeAttribute("aria-current");
    }
  }
  window.addEventListener("scroll",current,{passive:true});
  window.addEventListener("resize",current);
  window.addEventListener("pageshow",() => {clear(); current();});
  clear();
  current();
})();
