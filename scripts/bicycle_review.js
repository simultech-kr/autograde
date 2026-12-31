(() => {
  "use strict";
  const $ = id => document.getElementById(id);
  const node = (tag, text, cls = "") => {
    const el = document.createElement(tag);
    el.textContent = text;
    if (cls) el.className = cls;
    return el;
  };
  const groups = {
    "mac-web-nested": "Mac · 웹 내장 코드", "mac-web": "Mac · 웹 패키지",
    "mac-grader": "Mac · 채점기", "mac-python": "Mac · Python 환경",
    "mac-browser": "Mac · 브라우저 실습", "mac-native": "Mac · 실행 도구",
    "npm-nested": "서버 · 웹 내장 코드", npm: "서버 · 웹 패키지", python: "서버 · Python 환경",
    server: "서버 · Autograde", browser: "서버 · 브라우저 실습"
  };
  const {components, labels, file_counts: counts, artifacts} = inventory;
  const full = item => item.targets.map(key => labels[key]).join(" / ");
  function summary(item) {
    const envs = item.targets, unique = new Set(envs.map(t => t.split("/")[0]));
    if (envs.length === 1) return full(item);
    if (envs.length === 4) return "표준판 · Google 연동판";
    if (unique.size === 1) return unique.has("google") ? "Google 연동판" : "표준판";
    return full(item);
  }
  const normal = s => s.normalize("NFKC").toLowerCase().trim();
  const reasons = {notice: "고지 원문 없음", version: "버전 미확인", review: "추가 검토"};
  const names = {"mac-app": "Mac 시연 앱", standard: "표준판", google: "Google 연동판"};
  for (const [key, label] of Object.entries(labels)) $("target").add(new Option(label, key));
  const pair = (key, value) => [node("dt", key), node("dd", value)];
  for (const [key, sha] of Object.entries(artifacts)) {
    $("archives").append(...pair(names[key] + " · 파일 " + counts[key].toLocaleString("ko") + "개", sha));
  }
  $("totals").textContent = "배포 파일의 SHA-256 지문입니다. 같은 내용의 고지는 한 번만 담아 원문 " +
    inventory.notice_count + "개를 연결했습니다.";
  function detail(item) {
    $("ref").textContent = item.id + " · " + groups[item.group];
    $("component").textContent = item.name;
    $("note").textContent = item.note;
    $("metadata").replaceChildren(
      ...pair("확인할 내용", item.issues.join(" ") || "자동 대조에서 추가 사유가 발견되지 않았습니다. 배포 조건은 별도 확인하세요."),
      ...pair("적용 환경", full(item)), ...pair("확인된 버전", item.version || "미확인"),
      ...pair("라이선스 표기", item.declared || "미확인"), ...pair("출처", item.origin),
      ...pair("근거 SHA-256", item.evidence)
    );
    $("notices").replaceChildren();
    if (!item.notices.length) $("notices").append(node("p", "연결된 고지 원문이 없습니다."));
    item.notices.forEach((path, n) => {
      const link = node("a", "고지 원문 " + (n+1) + " 열기 · 새 창");
      link.href = path;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      $("notices").append(link);
    });
    $("detail").showModal();
    $("detail").scrollTop = 0;
  }
  $("close").onclick = () => $("detail").close();
  const indexed = components.map(item => normal([item.name, item.id, item.version, item.group, groups[item.group],
    full(item), item.origin, item.note, item.declared, item.evidence, ...item.issues, ...item.notices].join(" ")));
  const tiles = [...document.querySelectorAll("[data-filter]")];
  let selected = "all", exact = "", page = 0, filtered = [];
  const limit = 15;
  function draw() {
    const start = page * limit, end = Math.min(filtered.length, start + limit);
    $("rows").replaceChildren();
    for (const item of filtered.slice(start, end)) {
      const row = document.createElement("tr");
      const button = node("button", item.name, "name");
      button.onclick = () => detail(item);
      const title = node("td", "");
      title.append(button, node("small", groups[item.group]));
      const version = node("td", item.version || "미확인");
      version.dataset.label = "버전";
      const target = node("td", summary(item));
      target.dataset.label = "적용 환경";
      const status = node("td", "");
      for (const flag of item.flags) status.append(node("span", reasons[flag], "tag attn"));
      if (!item.flags.length) status.append(node("span", "고지 연결", "tag"));
      row.append(title, version, target, status);
      $("rows").append(row);
    }
    const empty = !filtered.length;
    $("status").textContent = (exact ? exact + " · " : "") + (empty ? "검색 결과 0건" : filtered.length + "건 중 " + (start+1) + "–" + end + "번째");
    $("page").textContent = empty ? "0건" : (page+1) + " / " + Math.ceil(filtered.length / limit);
    $("prev").disabled = !page;
    $("next").disabled = end === filtered.length;
    $("download").disabled = empty;
    $("empty").hidden = !empty;
    $("rows").closest("table").hidden = empty;
  }
  function groupMissing() {
    const missing = selected === "notice" && filtered.length;
    $("missing").hidden = !missing;
    if (!missing) return;
    const grouped = new Map();
    for (const item of filtered) grouped.set(item.name, (grouped.get(item.name) || 0) + 1);
    $("pending").textContent = "원문 확인 대상 " + grouped.size + "종 · 배포 위치별 " + filtered.length + "건";
    $("groups").replaceChildren();
    const rows = filtered;
    for (const [name, count] of grouped) {
      const title = name === "school-autograde" ? "자체 서버" : name;
      const button = node("button", title + " · " + count);
      button.setAttribute("aria-pressed", "false");
      button.onclick = () => {
        exact = exact === name ? "" : name;
        for (const child of $("groups").children) child.setAttribute("aria-pressed", String(child === button && !!exact));
        filtered = exact ? rows.filter(row => row.name === name) : rows;
        page = 0;
        draw();
      };
      $("groups").append(button);
    }
  }
  function search() {
    exact = "";
    const q = normal($("query").value), target = $("target").value;
    const all = components.filter((item, i) => (!target || item.targets.includes(target)) && indexed[i].includes(q));
    for (const tile of tiles) {
      const key = tile.dataset.filter;
      const set = key === "all" ? all : all.filter(item => item.flags.includes(key));
      tile.querySelector("b").textContent = set.length;
      tile.setAttribute("aria-pressed", String(selected === key));
      if (selected === key) filtered = set;
    }
    groupMissing();
    page = 0;
    draw();
  }
  function step(n) {
    page += n;
    draw();
    $("resultTitle").focus({preventScroll: true});
    $("catalog").scrollIntoView({block: "start"});
  }
  $("prev").onclick = () => step(-1);
  $("next").onclick = () => step(1);
  $("target").onchange = $("query").oninput = search;
  for (const tile of tiles) tile.onclick = () => { selected = tile.dataset.filter; search(); };
  $("clear").onclick = $("again").onclick = () => {
    $("target").value = $("query").value = "";
    selected = "all";
    search();
    $("query").focus();
  };
  function quote(s) {
    if (/^\s*[=+\-@]/u.test(s)) s = "'" + s;
    return '"' + s.replaceAll('"', '""') + '"';
  }
  $("download").onclick = () => {
    const records = [["검토 번호","구분","구성품","버전","적용 환경","표기","확인할 내용","출처","근거 SHA-256","고지 원문","비고"]];
    for (const item of filtered) records.push([item.id, item.group, item.name, item.version || "미확인",
      full(item), item.declared, item.issues.join(" / "), item.origin, item.evidence, item.notices.join(" / "), item.note]);
    const csv = records.map(fields => fields.map(quote).join(",") + "\r\n").join("");
    const link = node("a", "");
    link.href = URL.createObjectURL(new Blob(["\uFEFF",csv], {type:"text/csv;charset=utf-8"}));
    link.download = "Autograde-review-" + selected + ".csv";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 15000);
  };
  search();
})();
