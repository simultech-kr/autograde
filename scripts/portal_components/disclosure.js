(() => {
  const data = @INVENTORY@;
  const downloads = @DOWNLOADS@;
  const el = (id) => document.getElementById(id);
  const node = (tag, text, css) => {
    const n = document.createElement(tag);
    if (text !== undefined) n.textContent = text;
    if (css) n.className = css;
    return n;
  };
  const buttons = [...document.querySelectorAll("[data-kind]")];
  const direct = (row) => row.notices.filter(n => n.kind === "direct");
  const labels = {all:"전체",missing:"직접 고지 없음",pypi:"Python",npm:"웹"};
  const kinds = {direct:"고지", nested:"내장 고지", supplement:"참고 파일"};
  const link = (pin, label) => {
    const a = node("a", label + " ↗", "more");
    a.href = "notices/" + pin + ".txt";
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    return a;
  };
  let kind = "all", rows = [];
  const entry = (row) => {
    const item = node("details", undefined, "entry");
    const head = node("summary");
    const count = direct(row).length;
    head.append(node("span",row.name),node("span",row.version),node("span",row.declared || "미표기"),
      count ? node("span","직접 고지 " + count + "건") : node("span","원문 확인 필요","warn"));
    item.append(head);
    item.addEventListener("toggle", () => {
      if (!item.open || item.childElementCount !== 1) return;
      const body = node("div");
      body.append(node("p",[row.ecosystem === "npm" ? "웹" : "Python", row.dev ? "개발용" : "",
        row.optional ? "환경 선택 항목" : "", row.member].filter(Boolean).join(" · ")),
        node("code","SHA-256 " + row.sha256));
      if (!count) body.append(node("p","패키지에서 직접 고지 파일을 찾지 못했습니다. 동일 버전의 배포 원문과 별도로 대조하세요."));
      if (row.name === "next") body.append(node("p","원본 Next.js의 내장 파일입니다. 교체한 semver의 원문은 아래에 따로 있습니다."));
      for (const k of ["direct","nested","supplement"]) {
        const notices = row.notices.filter(n => n.kind === k);
        if (!notices.length) continue;
        const group = node(k === "nested" ? "details" : "section");
        if (k === "nested") group.append(node("summary","내장 고지 " + notices.length + "건"));
        for (const n of notices) group.append(link(n.sha256, kinds[k] + " · " + n.path));
        body.append(group);
      }
      item.append(body);
    });
    return item;
  };
  function filter() {
    const query = el("query").value.toLowerCase().trim();
    const match = rows.filter(row => (kind === "all" || kind === row.ecosystem || (kind === "missing" && !direct(row).length))
      && [row.name,row.version,row.declared,...row.notices.map(n => n.path)].join(" ").toLowerCase().includes(query));
    for (const button of buttons) button.setAttribute("aria-pressed",String(button.dataset.kind === kind));
    el("rows").replaceChildren(...match.map(entry));
    el("status").textContent = match.length ?
      match.length + "개 표시 · 항목을 펼치면 출처와 원문을 볼 수 있습니다." : "조건에 맞는 항목이 없습니다. 검색이나 필터를 초기화하세요.";
  }
  function reset() {
    kind = "all";
    el("query").value = "";
    filter();
  }
  function change() {
    const key = el("edition").value + "-" + el("target").value;
    const selected = data.profiles[key];
    el("result").hidden = el("bom").hidden = !selected;
    el("tip").hidden = Boolean(selected);
    el("bom").removeAttribute("href");
    el("pins").open = el("lab").parentElement.open = false;
    el("sources").replaceChildren();
    rows = [];
    reset();
    if (!selected) return;
    el("title").textContent = data.editions[selected.edition] + " · " + data.targets[selected.target];
    el("bom").href = selected.bom;
    rows = selected.dependencies.map(id => data.packages[id]);
    const counts = {...selected, all:rows.length, missing:selected.missing_direct_notice.length, pypi:selected.python};
    for (const button of buttons) {
      const k = button.dataset.kind;
      button.textContent = labels[k] + " " + counts[k];
    }
    for (const [name, sha] of [["설치 ZIP",selected.installer_sha256],["참조한 의존성 ZIP",selected.bundle_sha256],
      ["CycloneDX 1.6",selected.bom_sha256],["Python 요구사항",selected.requirements_sha256],
      ["웹 잠금 파일",selected.lock_sha256]]) el("sources").append(node("dt",name),node("dd",sha));
    el("scope").textContent = "이 환경에서 사용하지 않는 웹 선택 항목 " + selected.optional_not_in_bundle.length +
      "개와 시험 전용 Python 패키지 5개는 제외했습니다. 같은 버전의 다른 장비용 원문은 대신 사용하지 않습니다.";
    filter();
  }
  // A blob download also works in a local file tab and keeps the chosen
  // profile visible. The raw file links remain usable without JavaScript.
  for (const id of ["bom","inventory"]) el(id).addEventListener("click",event => {
    if (event.button || event.ctrlKey || event.shiftKey || event.metaKey || event.altKey) return;
    const path = event.currentTarget.getAttribute("href");
    if (!path) return;
    const content = id === "inventory" ? JSON.stringify(data, null, 2) + "\n" :
      downloads.documents[path].map(i=>downloads.lines[i]).join("\n");
    const url = URL.createObjectURL(new Blob([content], {type:"application/json"}));
    const copy = node("a");
    copy.href = url;
    copy.download = path.split("/").pop();
    event.preventDefault();
    copy.click();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
  });
  for (const id of ["target","edition"]) {
    const list = id === "target" ? data.targets : data.editions;
    for (const [value, text] of Object.entries(list)) el(id).add(new Option(text, value));
    el(id).addEventListener("change",change);
  }
  const v = data.vendor;
  el("vendor").append(link(v.files_sha256.LICENSE,v.upstream + " · " + v.original + " → " + v.replacement));
  el("labLabel").textContent = "실습 HTML과 서버 wheel의 고지 " + data.lab.notices.length + "건";
  for (const item of data.lab.notices) el("lab").append(link(item.text_sha256,
    (item.source.endsWith("#data") ? "실습 HTML" : "서버 wheel") + " · " + item.title));
  el("query").addEventListener("input",filter);
  el("clear").addEventListener("click",reset);
  for (const button of buttons) button.addEventListener("click",() => { kind = button.dataset.kind; filter(); });
  change();
})();
