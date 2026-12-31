"use strict";
(() => {
  const $ = id => document.getElementById(id);
  const file = $("file"), result = $("result"), body = $("rows");
  const table = body.closest("table"), nav = result.querySelector("nav");
  const filter = $("filter"), search = $("search");
  const catalogue = @CATALOGUE@;
  const targets = {"macos-arm64":"macOS · Apple Silicon", "ubuntu-amd64":"Ubuntu · AMD64", "ubuntu-arm64":"Ubuntu · ARM64"};
  const editions = {standard:"표준판", google:"Google 연동판"};
  const labels = {
    present:"일치", tool:"설치 도구", missing:"필요 항목 누락", mismatch:"정보 불일치",
    unexpected:"목록 외 항목", optional_absent:"미설치 허용", foreign:"다른 기종용 설치"
  };
  const instructions = {
    missing:"설치 기록에서 누락된 패키지와 설치 실패 원인을 확인하세요.",
    mismatch:"서버에 설치한 패키지와 설치판에 지정된 버전·파일을 대조하세요.",
    unexpected:"목록에 없는 항목의 설치 경위를 확인하세요.",
    foreign:"서버 기종과 사용한 의존성 묶음이 일치하는지 확인하세요."
  };
  const differs = item => Object.hasOwn(instructions, item.status);
  const require = valid => { if (!valid) throw Error(); };
  const limit = 128 * 1024, perPage = 10;

  function shape(obj, keys) {
    require(obj !== null && typeof obj === "object" && !Array.isArray(obj));
    const names = Object.keys(obj);
    require(names.length === keys.length && names.every((name, index) => name === keys[index]));
  }

  function parse(raw) {
    // The command emits compact, sorted JSON. Reject partial records, extra fields,
    // ambiguous keys and inconsistent totals before rendering any package.
    const line = raw.replace(/\r?\n$/, "");
    require(/^[\x20-\x7e]+$/.test(line));
    const row = JSON.parse(line);
    shape(row, ["checked_at","code","components","edition","production_approved","release","schema","target"]);
    require(JSON.stringify(row) === line && row.schema === "autograde.installed-pack.v1");
    require(row.release === "3405e7cc80d5" && row.production_approved === false);
    require(typeof row.edition === "string" && Object.hasOwn(editions, row.edition));
    require(typeof row.target === "string" && Object.hasOwn(targets, row.target));
    require(typeof row.checked_at === "string" && /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/.test(row.checked_at));
    require(new Date(row.checked_at).toISOString() === row.checked_at.replace("Z", ".000Z"));
    const items = row.components;
    require(Array.isArray(items));
    const profile = catalogue.profiles[row.edition + "-" + row.target];
    const expected = new Map();
    for (const [name, pair] of Object.entries(profile.python)) {
      expected.set("python " + name, pair);
    }
    const foreign = new Set();
    for (const key of catalogue.foreign) {
      if (Object.hasOwn(profile.npm, key)) expected.set("npm " + key, profile.npm[key]);
      else {
        expected.set("npm " + key, [key.slice(key.lastIndexOf("@") + 1), null]);
        foreign.add(key);
      }
    }
    const extras = {python:0, npm:0};
    let hasPip = false;
    for (const item of items) {
      shape(item, ["direct_notice","ecosystem","name","status","version"]);
      const {ecosystem, name, status, version, direct_notice:notice} = item;
      require(ecosystem === "npm" || ecosystem === "python");
      require(typeof status === "string" && Object.hasOwn(labels, status));
      require(typeof name === "string" && typeof version === "string");
      if (status === "unexpected") {
        require(name === "unexpected-" + ecosystem + "-" + (++extras[ecosystem]));
        require(version === "" && notice === null);
        continue;
      }
      if (status === "tool") {
        require(!hasPip && ecosystem === "python" && name === "pip" && notice === null);
        require(/^\d+(?:\.\d+){1,3}$/.test(version) && version.length <= 64);
        hasPip = true;
        continue;
      }
      // The lock includes two versions of undici-types. Keep both identities.
      const identifier = ecosystem === "npm" ? name + "@" + version : name;
      const key = ecosystem + " " + identifier;
      const pair = expected.get(key);
      require(pair && pair[0] === version && pair[1] === notice);
      expected.delete(key);
      if (ecosystem === "npm" && foreign.has(identifier)) {
        require(status === "foreign" || status === "optional_absent");
      } else if (status === "optional_absent") {
        require(ecosystem === "npm" && ["@img/sharp-wasm32", "@emnapi/runtime"].includes(name));
      } else {
        require(["present","missing","mismatch"].includes(status));
      }
    }
    require(expected.size === 0);
    require(row.code === (items.some(differs) ? "difference" : "ok"));
    return row;
  }

  let revision = 0, rows = [], page = 0;
  const modes = {
    all:() => true, difference:differs, notice:i => i.direct_notice === false,
    python:i => i.ecosystem === "python", npm:i => i.ecosystem === "npm"
  };
  function add(parent, tag, text, cls) {
    const element = document.createElement(tag);
    if (cls) element.className = cls;
    element.textContent = text;
    parent.append(element);
    return element;
  }

  function appendRow(item) {
    const row = body.insertRow();
    row.setAttribute("role", "row");
    row.dataset.status = differs(item) ? "fail" : item.status;
    const heading = add(row, "th", item.status === "unexpected" ? "목록 외 항목" : item.name);
    heading.scope = "row";
    heading.setAttribute("role", "rowheader");
    add(heading, "span", item.ecosystem === "npm" ? "웹 · npm" : "Python", "kind");
    function cell(title, value, tag = "bdi") {
      const td = row.insertCell();
      td.setAttribute("role", "cell");
      add(td, "span", title).setAttribute("aria-hidden", "true");
      add(td, tag, value);
    }
    cell("버전", item.version || "미표시");
    cell("대조 결과", labels[item.status], "strong");
    cell("직접 고지", item.direct_notice === null ? "대상 외" : item.direct_notice ? "확인" : "미확인");
  }

  function render(print = false) {
    const term = search.value.trim().toLowerCase();
    const found = rows.filter(item => modes[filter.value](item) &&
      (item.version.toLowerCase().includes(term) || (item.status !== "unexpected" && item.name.includes(term))));
    const count = found.length, pages = Math.ceil(count / perPage);
    const start = print ? 0 : page * perPage;
    const end = print ? count : Math.min(start + perPage, count);
    body.replaceChildren();
    found.slice(start, end).forEach(appendRow);
    table.hidden = count === 0;
    $("count").textContent = count ? count + "개 중 " + (start + 1) + "–" + end + "번째" :
      "해당 항목이 없습니다. 검색어를 바꾸거나 전체 보기를 선택하세요.";
    nav.hidden = print || pages < 2;
    $("page").textContent = (page + 1) + " / " + pages;
    $("prev").disabled = page === 0;
    $("next").disabled = page + 1 >= pages;
  }

  function display(data) {
    const problems = data.components.filter(differs);
    rows = [...problems, ...data.components.filter(i => !differs(i))];
    const total = status => rows.filter(item => item.status === status).length;
    $("verdict").textContent = problems.length ? "설치 차이 " + problems.length + "개를 확인하세요" :
      "설치 목록과 일치합니다";
    $("metadata").textContent = editions[data.edition] + " · " + targets[data.target];
    add($("metadata"), "span", data.checked_at.slice(0, -1).replace("T", " ") + " UTC", "stamp");
    $("present").textContent = total("present");
    $("absent").textContent = total("optional_absent");
    $("tools").textContent = total("tool");
    $("different").textContent = problems.length;
    const summary = Object.keys(instructions).filter(key => total(key)).map(key =>
      labels[key] + " " + total(key) + "개");
    $("advice").textContent = problems.length ? summary.join(" · ") :
      "선택 항목에는 이 서버에서 사용하지 않는 다른 기종용 패키지도 포함됩니다.";
    $("follow").textContent = problems.length ?
      [...new Set(problems.map(i => instructions[i.status]))].join(" ") + " 조치 후 다시 점검하세요." :
      "직접 고지 미확인 항목은 공급사와 검토하세요. 수업 전에는 실제 좌석에서 로그인과 제출을 확인하세요.";
    const missing = rows.filter(modes.notice).length;
    $("notice").textContent = "공급사 패키지에서 고지문을 직접 찾지 못한 항목은 " + missing +
      "개입니다. 설치 차이와 별도로 검토하세요. 누락·불일치 항목의 버전은 설치판 기준입니다.";
    filter.value = problems.length ? "difference" : "all";
    result.dataset.code = data.code;
    result.hidden = false;
    render();
    $("verdict").focus();
  }

  function clear() {
    revision++;
    rows = [];
    page = 0;
    file.value = "";
    search.value = "";
    filter.value = "all";
    result.hidden = true;
    delete result.dataset.code;
    for (const key of ["rows","metadata","verdict","advice","status","error","copied","follow",
                       "count","page","present","tools","absent","different","notice"]) {
      $(key).replaceChildren();
    }
    return revision;
  }
  function reject(message) {
    clear();
    $("error").textContent = message;
    $("open").focus();
  }
  function openFile() {
    clear();
    $("open").focus();
    file.click();
  }
  $("clear").addEventListener("click", () => { clear(); $("open").focus(); });
  $("open").addEventListener("click", openFile);
  $("again").addEventListener("click", openFile);
  file.addEventListener("change", async () => {
    const picked = file.files[0];
    const ticket = clear();
    if (!picked || !/\.json$/i.test(picked.name) || !picked.size || picked.size > limit) {
      reject("점검 명령으로 만든 128KB 이하의 JSON 파일을 선택하세요.");
      return;
    }
    $("status").textContent = "파일을 확인하고 있습니다.";
    try {
      const raw = await picked.text();
      if (ticket !== revision) return;
      $("status").textContent = "";
      display(parse(raw));
    } catch {
      if (ticket === revision) {
        reject("점검 결과를 읽을 수 없습니다. 현재 설치판의 점검 명령으로 새 review.json을 만들어 열어 주세요.");
      }
    }
  });
  filter.addEventListener("change", () => { page = 0; render(); });
  search.addEventListener("input", () => { page = 0; render(); });
  $("reset").addEventListener("click", () => {
    filter.value = "all";
    search.value = "";
    page = 0;
    render();
    filter.focus();
  });
  function turn(delta) {
    page += delta;
    render();
    $("packages").focus();
  }
  $("next").addEventListener("click", () => turn(1));
  $("prev").addEventListener("click", () => turn(-1));
  $("copy").addEventListener("click", async () => {
    const ticket = revision;
    const command = $("command");
    try {
      await navigator.clipboard.writeText(command.textContent);
      if (ticket === revision) $("copied").textContent = "명령을 복사했습니다.";
    } catch {
      if (ticket !== revision) return;
      command.focus();
      const range = document.createRange();
      range.selectNodeContents(command);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      $("copied").textContent = "선택한 명령을 Ctrl+C 또는 ⌘C로 복사하세요.";
    }
  });
  window.addEventListener("beforeprint", () => { if (!result.hidden) render(true); });
  window.addEventListener("afterprint", () => { if (!result.hidden) render(); });
  window.addEventListener("pagehide", clear);
})();
