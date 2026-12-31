"use strict";
const get = id => document.getElementById(id);
const el = (tag, value) => {
  const node = document.createElement(tag);
  node.textContent = value;
  return node;
};
const {profiles, lines, recipes} = JSON.parse(get("data").textContent);
get("data").remove();

function download(id, name) {
  const anchor = get(id);
  if (anchor.download === name) return;
  if (anchor.href.startsWith("blob:")) URL.revokeObjectURL(anchor.href);
  const raw = recipes[name].map(index => lines[index]).join("\n");
  anchor.href = URL.createObjectURL(new Blob([raw], {type:"application/json"}));
  anchor.download = name;
}
const areas = {npm:"웹 포털 · npm", python:"서버 · Python", debian:"채점기 · Debian", other:"내장 코드 및 기타 파일"};
const targets = {"ubuntu-amd64":"Ubuntu · AMD64", "ubuntu-arm64":"Ubuntu · ARM64", "macos-arm64":"Mac · Apple Silicon"};
const query = get("query"), group = get("group"), profile = get("profile");
const previous = [];
let items, parents, ordered, selected;

function related(ref) {
  const button = el("button", items[ref].name);
  button.dataset.ref = ref;
  button.title = [items[ref].version, ref].filter(Boolean).join(" · ");
  button.onclick = () => choose(ref);
  return button;
}

function showLinks(id, count, refs) {
  get(count).textContent = refs.length;
  const group = get(id);
  group.replaceChildren(...refs.slice(0,10).map(related));
  if (!refs.length) group.append(el("p", "이 범위에서 확인된 항목이 없습니다."));
  if (refs.length > 10) {
    const more = document.createElement("details");
    more.append(el("summary", "나머지 " + (refs.length - 10) + "개 보기"), ...refs.slice(10).map(related));
    group.append(more);
  }
}

function pathToRoot(ref) {
  const root = {npm:"classroom:web", python:"component-0261"}[items[ref].group];
  if (!root || ref === root) return [];
  const queue = [[ref]], seen = new Set([ref]);
  for (const path of queue) {
    for (const parent of parents.get(path[0])) {
      if (parent === root) return [parent, ...path];
      if (!seen.has(parent)) {
        seen.add(parent);
        queue.push([parent, ...path]);
      }
    }
  }
  return [];
}

function detail() {
  const row = items[selected];
  get("back").disabled = !previous.length;
  get("category").textContent = row ? areas[row.group] + (row.dev ? " · 개발 전용" : "") : "구성 요소";
  get("name").textContent = row ? row.name : "일치하는 항목이 없습니다";
  get("version").textContent = row?.version ? row.version + (row.prior ? " · 이전 자료 기준" : "") : "";
  for (const id of ["question","relationships","route","sources"]) get(id).hidden = true;
  get("uses").replaceChildren();
  get("usedBy").replaceChildren();
  get("notices").replaceChildren();
  if (!row) {
    get("note").textContent = "검색어를 줄이거나 전체 항목에서 찾아보세요.";
    return;
  }
  if (row.question) {
    get("question").hidden = false;
    get("question").replaceChildren(el("strong","검토 필요 · "),document.createTextNode(row.question));
  }
  if (row.uses) {
    get("relationships").hidden = false;
    showLinks("uses", "outCount", row.uses);
    showLinks("usedBy", "inCount", parents.get(selected));
    get("note").textContent = "직접 연결된 항목입니다. 이름을 선택하면 해당 구성 요소로 이동합니다.";
  } else {
    get("note").textContent = "설치 자료에 포함된 항목입니다. 이 항목의 개별 의존 관계는 조사 범위에 포함되지 않습니다.";
  }
  const path = pathToRoot(selected);
  if (path.length) {
    get("route").hidden = false;
    get("crumbs").replaceChildren();
    for (const ref of path) {
      if (ref === selected) get("crumbs").append(el("strong",row.name));
      else get("crumbs").append(related(ref), " → ");
    }
  }
  get("sources").hidden = false;
  const list = get("evidence");
  list.replaceChildren();
  const field = (key, value) => {
    const dd = document.createElement("dd");
    dd.append(value);
    list.append(el("dt",key), dd);
  };
  field("참조 번호", selected);
  if (row.parent) field("포함 위치", items[row.parent].name);
  if (row.sha) field("SHA-256", el("code", row.sha));
  for (const [i,[kind,pin]] of (row.texts || []).entries()) {
    const link = el("a", kind + " 원문" + (row.texts.length > 1 ? " " + (i + 1) : "") + " ↗");
    link.href = "notices/" + pin + ".txt";
    link.target = "_blank";
    link.rel = "noopener";
    get("notices").append(link);
  }
}

function match(ref) {
  const row = items[ref], filter = group.value;
  const scope = filter === "all" || filter === row.group || (filter === "pending" && row.question);
  return scope && [ref, row.name, row.version || ""].some(v => v.toLowerCase().includes(query.value.trim().toLowerCase()));
}

function draw({reveal=false, focus=false}={}) {
  const refs = ordered.filter(match);
  if (!refs.includes(selected)) selected = refs[0];
  get("count").textContent = refs.length + "개";
  const list = get("results"), oldScroll = list.scrollTop;
  const entries = refs.map(ref => {
    const row = items[ref], button = related(ref);
    button.replaceChildren(el("span", row.name), el("small", row.version || (row.question ? "검토 필요" : "")));
    if (ref === selected) button.setAttribute("aria-current","true");
    return button;
  });
  list.replaceChildren(...(entries.length ? entries : [Object.assign(el("p","검색 결과가 없습니다."),{className:"empty"})]));
  const active = list.querySelector("[aria-current]");
  list.scrollTop = oldScroll;
  if (active && reveal) {
    const delta = active.getBoundingClientRect().top - list.getBoundingClientRect().top;
    if (delta < 0 || delta + active.offsetHeight > list.clientHeight)
      list.scrollTop += delta - list.clientHeight / 3;
  }
  for (const link of document.querySelectorAll("nav a")) {
    if (link.id === (group.value === "pending" ? "reviews" : "browse")) link.setAttribute("aria-current","location");
    else link.removeAttribute("aria-current");
  }
  detail();
  if (focus) {
    const box = get("details");
    box.focus({preventScroll:true});
    if (matchMedia("(max-width:720px)").matches || box.getBoundingClientRect().top < 0)
      box.scrollIntoView({block:"start"});
  }
}

function choose(ref) {
  if (ref !== selected) {
    previous.push({ref:selected, filter:group.value, text:query.value});
    if (previous.length > 100) previous.shift();
    selected = ref;
  }
  if (!match(ref)) {
    group.value = items[ref].group;
    query.value = "";
  }
  draw({focus:true,reveal:true});
}

function load() {
  const data = profiles[profile.value];
  items = data.items;
  parents = new Map(Object.keys(items).map(ref => [ref,[]]));
  for (const [ref,row] of Object.entries(items)) {
    for (const dep of row.uses || []) parents.get(dep).push(ref);
  }
  ordered = Object.keys(items).sort((a,b) =>
    Number(!items[a].uses)-Number(!items[b].uses) || items[a].name.localeCompare(items[b].name,"en"));
  selected = "component-0056";
  previous.length = 0;
  get("total").textContent = data.components;
  get("connections").textContent = data.connections;
  get("pending").textContent = data.pending;
  get("bundle").textContent = data.name;
  get("archive").textContent = data.zip_sha256;
  get("limits").textContent = "전체 " + data.components + "개 중 " + data.inspected +
    "개 항목의 의존 선언을 검사했습니다. 웹 패키지 " + data.counts.npm.packages + "개 중 " +
    data.counts.npm.dev_only + "개는 개발 의존 경로에서만 참조합니다.";
  download("bom", data.stem + ".cdx.json");
  download("excluded", data.stem + ".excluded.json");
  draw({reveal:true});
}

get("back").onclick = () => {
  const last = previous.pop();
  if (!last) return;
  selected = last.ref;
  group.value = last.filter;
  query.value = last.text;
  draw({focus:true,reveal:true});
};
query.oninput = group.onchange = () => {
  get("results").scrollTop = 0;
  draw({reveal:true});
};
for (const id of ["browse","reviews"]) get(id).onclick = () => {
  group.value = id === "reviews" ? "pending" : "all";
  query.value = "";
  group.onchange();
};
for (const edition of ["standard","google"]) {
  for (const [host,label] of Object.entries(targets)) {
    const name = edition === "standard" ? "표준판" : "Google 연동판";
    profile.add(new Option(name + " · " + label, edition + "/" + host));
  }
}
profile.onchange = load;
download("summary", "summary.json");
load();
