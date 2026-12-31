(() => {
  "use strict";
  const $ = id => document.getElementById(id);
  const {rows, generated_at} = JSON.parse($("data").content.textContent);
  $("data").remove();
  rows.sort((a, b) => b.updated_at.localeCompare(a.updated_at));
  const byOrder = new Map(rows.map(row => [row.order_id, row]));
  const state = {all: "전체", draft: "초안", active: "유효", replaced: "교체됨", cancelled: "취소됨"};
  const event = {draft: "초안 등록", activate: "발급 확정", cancel: "발급 취소", replace: "발급 교체", release: "전달 직전 대조"};
  const reason = {mistake: "발급 오류", withdrawn: "신청 철회", lost: "자료 분실", changed: "신청 내용 변경", other: "기타"};
  const target = {"macos-arm64": "Mac · Apple Silicon", "ubuntu-arm64": "Ubuntu 24.04 · ARM64", "ubuntu-amd64": "Ubuntu 24.04 · AMD64"};
  const edition = {standard: "표준판", google: "Google 연동판"};
  const advice = {
    draft: "아직 전달할 수 없습니다. 발급 명세와 서명을 확인하세요.",
    active: "이 파일을 만든 시점에 유효했습니다. 전달 직전에 최신 상태를 대조하세요.",
    replaced: "이 번호로 전달하지 마세요. 교체된 새 발급 번호를 확인하세요.",
    cancelled: "취소된 번호입니다. 이 자료를 전달하지 마세요."
  };
  const latest = row => row.history.at(-1);
  const stamp = s => new Date(Date.parse(s) + 9 * 3600000).toISOString().slice(0, 19).replace("T", " ");
  const label = (dict, key) => Object.hasOwn(dict, key) ? dict[key] : "확인 필요";
  function el(tag, text, cls) {
    const item = document.createElement(tag);
    if (text !== undefined) item.textContent = text;
    if (cls) item.className = cls;
    return item;
  }
  function badge(key) {
    const node = el("span", label(state, key), "badge");
    node.dataset.state = key;
    return node;
  }
  function button(title, callback) {
    const node = el("button", title);
    node.type = "button";
    node.onclick = callback;
    return node;
  }
  function pair(first, second) {
    const box = el("span");
    box.append(el("b", first), el("small", second));
    return box;
  }
  function fact(title, value) {
    $("facts").append(el("dt", title), el("dd", value));
  }
  function detail(row) {
    const dialog = $("detail");
    $("identity").replaceChildren(badge(row.state), el("b", row.order_id));
    $("advice").textContent = label(advice, row.state);
    $("facts").replaceChildren();
    fact("기관 코드", row.institution);
    fact("설치판", label(edition, row.edition));
    fact("서버 기종", label(target, row.target));
    fact("서버 버전", row.release);
    fact("등록 시각", stamp(row.created_at) + " KST");
    fact("명세 SHA-256", row.dispatch_sha256 || "미등록");
    const chain = $("chain");
    chain.replaceChildren();
    for (const [title, code] of [["이전 번호", row.replaces], ["새 번호", row.replaced_by]]) {
      if (!code) continue;
      const other = byOrder.get(code);
      if (other && other.institution === row.institution && other !== row) {
        const jump = button(undefined, () => detail(other));
        jump.append(el("span", title), el("b", code), badge(other.state));
        chain.append(jump);
      } else chain.append(el("p", title + " · " + code + " (이 목록에 없음)"));
    }
    $("links").hidden = !chain.childElementCount;
    const history = $("history");
    history.replaceChildren();
    for (const step of [...row.history].reverse()) {
      const li = el("li");
      const notes = step.reason ? " · " + label(reason, step.reason) : "";
      li.append(el("b", label(event, step.event) + notes), el("small", stamp(step.at) + " · " + step.actor));
      history.append(li);
    }
    if (!dialog.open) dialog.showModal();
    dialog.scrollTop = 0;
    $("close").focus({preventScroll: true});
  }
  $("close").onclick = () => $("detail").close();

  let selected = "all", index = 0;
  const pageSize = 20;
  function show() {
    const search = $("query").value.trim().toUpperCase();
    const matches = rows.filter(row => (selected === "all" || selected === row.state) &&
      (!search || row.institution.includes(search) || row.order_id.includes(search)));
    const total = matches.length;
    const pages = Math.ceil(total / pageSize);
    const first = index * pageSize;
    $("count").textContent = label(state, selected) + " · " + total.toLocaleString("ko-KR") + "건";
    $("reset").disabled = selected === "all" && !$("query").value && !index;
    for (const item of $("filters").children) item.setAttribute("aria-pressed", String(item.dataset.key === selected));
    const list = $("results");
    list.replaceChildren();
    for (const row of matches.slice(first, first + pageSize)) {
      const li = el("li"), open = button(undefined, () => detail(row));
      open.className = "columns";
      open.append(badge(row.state), pair(row.institution, row.order_id),
                  pair(label(edition, row.edition), label(target, row.target)),
                  pair(label(event, latest(row)?.event), stamp(row.updated_at)));
      li.append(open);
      list.append(li);
    }
    $("empty").hidden = !!total;
    $("pager").hidden = pages <= 1;
    $("page").textContent = (index + 1) + " / " + pages;
    $("prev").disabled = index === 0;
    $("next").disabled = index + 1 >= pages;
  }
  function filter(key) {
    selected = key;
    index = 0;
    show();
  }
  for (const [key, title] of Object.entries(state)) {
    const value = key === "all" ? rows.length : rows.filter(row => row.state === key).length;
    const node = button(undefined, () => filter(key));
    node.dataset.key = key;
    node.append(el("span", title), el("strong", value.toLocaleString("ko-KR")));
    $("filters").append(node);
  }
  $("prev").onclick = () => { index--; show(); $("results").querySelector("button").focus(); };
  $("next").onclick = () => { index++; show(); $("results").querySelector("button").focus(); };
  $("query").oninput = () => filter(selected);
  $("reset").onclick = () => { $("query").value = ""; filter("all"); $("query").focus(); };
  $("generated").textContent = stamp(generated_at);
  if (!rows.length) {
    $("empty").replaceChildren(el("b", "등록된 발급 기록이 없습니다"), el("p", "대장에 발급 건을 등록한 후 다시 내보내세요."));
  }
  show();
  $("registry").hidden = false;
})();
