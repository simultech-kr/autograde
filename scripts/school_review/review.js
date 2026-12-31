"use strict";
(async () => {
  const $ = id => document.getElementById(id);
  const value = (id, text) => { $(id).textContent = text; };
  const node = (parent, tag, text, cls) => {
    const el = document.createElement(tag);
    if (text !== null) el.textContent = text;
    if (cls) el.className = cls;
    parent.append(el);
    return el;
  };
  const kv = (parent, pairs) => {
    const dl = node(parent, "dl", null);
    for (const [label, content] of pairs) {
      node(dl, "dt", label);
      const dd = node(dl, "dd", null);
      if (typeof content === "string" && (/^[0-9a-f]{40,64}$/.test(content) || content.startsWith("https://"))) {
        node(dd, "code", content);
      } else dd.textContent = content;
    }
  };
  const fail = () => {
    if ($("viewer").open) $("viewer").close();
    $("ready").hidden = true;
    $("save").disabled = true;
    value("failure", "자료를 읽을 수 없습니다. 최신 Chrome에서 파일을 다시 열고, 계속되면 공급사에서 받은 파일의 지문을 확인하세요.");
    $("failure").hidden = false;
  };
  const hash = async bytes => Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)),
    x => x.toString(16).padStart(2, "0")).join("");
  const packet = JSON.parse($("data").textContent);
  const raw = Uint8Array.from(atob(packet.packet), c => c.charCodeAt(0));
  if (await hash(raw) !== packet.sha256) throw Error("archive");
  const decode = bytes => new TextDecoder("utf-8", {fatal:true}).decode(bytes);
  const read = async path => {
    const [offset, length, size, pin] = packet.entries[path];
    const chunk = new Blob([raw.subarray(offset, offset + length)]);
    const stream = chunk.stream().pipeThrough(new DecompressionStream("deflate-raw"));
    const data = new Uint8Array(await new Response(stream).arrayBuffer());
    if (size !== data.length || await hash(data) !== pin) throw Error("file");
    return data;
  };
  const r = JSON.parse(decode(await read("evidence.json")));
  if (r.schema !== "autograde.supplier-evidence.v1" || r.production_approved !== false) throw Error("report");
  const download = (data, filename, type="text/plain") => {
    const a = document.createElement("a");
    const url = URL.createObjectURL(new Blob([data], {type}));
    a.href = url;
    a.download = filename;
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
  };
  const choice = $("family"), filter = $("filter"), query = $("search");
  const options = [
    ["swc","웹 컴파일러","@next/swc"],
    ["markers","클라이언트·서버 경계","client-only"],
    ["images","이미지 처리","sharp-libvips"],
    ["env","환경 설정","@next/env"],
    ["saxes","개발용 XML 처리","saxes"]
  ];
  const controls = new Map();
  for (const [key, name, pkg] of options) {
    const item = node($("options"),"button",name);
    item.type = "button";
    node(item,"span",pkg);
    item.onclick = () => { const same = choice.value === key; choice.value = key; refresh(same); };
    controls.set(key,item);
    choice.add(new Option(name + " · " + pkg,key));
  }
  const candidate = r.candidate.source_commit.slice(0,12);
  value("release", r.release);
  $("save").onclick = () => download(raw, "Autograde-Supplier-" + r.release + "-" + candidate + ".zip","application/zip");
  $("request").onclick = async () => {
    const selected = choice.value;
    try {
      download(await read("requests/" + selected + ".txt"), "Autograde-" + r.release + "-" + selected + ".txt");
    } catch { fail(); }
  };
  $("close").onclick = () => $("viewer").close();
  let opening = false;
  const ref = (parent, title, source, pin) => {
    const div = node(parent,"div",null,"ref");
    const btn = node(div,"button",title);
    btn.type = "button";
    btn.onclick = async () => {
      if (opening) return;
      opening = true;
      try {
        const bytes = await read("texts/" + pin + ".txt");
        if (await hash(bytes) !== pin) throw Error("text");
        value("docTitle",title);
        value("text",decode(bytes));
        $("original").onclick = () => download(bytes,pin+".txt");
        $("viewer").showModal();
        $("text").scrollTop = 0;
      } catch { fail(); } finally { opening = false; }
    };
    node(div,"code",source);
    node(div,"code","SHA-256 " + pin);
  };
  let records = [], limit = 12;
  function matches(item, type, word) {
    return (!type || item.badge === type) && item.search.includes(word);
  }
  function renderResults(append = false) {
    const word = query.value.trim().toLowerCase();
    const filtered = records.filter(item => matches(item,filter.value,word));
    if (!append) {
      $("entries").replaceChildren();
      limit = 12;
    }
    const first = $("entries").childElementCount;
    for (const item of filtered.slice(first,limit)) {
      const row = node($("entries"),"details",null);
      const line = node(node(row,"summary",null),"span",null,"row");
      node(line,"span",item.name);
      node(line,"span",item.badge,item.warning?"badge warn":"badge");
      row.ontoggle = () => {
        if (row.open && row.childElementCount === 1) item.details(row);
      };
    }
    value("count", filtered.length ? (word || filter.value ? "전체 " + records.length + "개 중 " + filtered.length + "개 일치" :
      "전체 " + records.length + "개") + (filtered.length > limit ? " · " + limit + "개 표시" : "") :
      "일치하는 항목이 없습니다. 검색어나 근거 유형을 바꿔 보세요.");
    $("more").hidden = limit >= filtered.length;
  }
  $("more").onclick = () => {
    const first = $("entries").childElementCount;
    limit += 24;
    renderResults(true);
    $("entries").children[first]?.querySelector("summary").focus();
  };
  const add = (name, badge, warning, search, details) => {
    records.push({name, badge, warning, search:(name+" "+JSON.stringify(search)).toLowerCase(), details});
  };
  function showCrates(target) {
    const sw = r.swc.targets[target];
    const labels = {crate:"배포 소스 원문", git:"Git 소스 원문", repository:"저장소 참고", unresolved:"원문 미확인"};
    const rows = sw.ids.map(id => r.swc.crates[id]);
    const missing = rows.filter(c => c.status === "unresolved").length;
    guide("원문 미확인 " + missing + "개", "바이너리에서 Rust 패키지 " + rows.length +
      "개와 Git 소스 1개의 경로를 확인했습니다. 경로만으로 실제 링크 범위나 모든 의존성을 알 수는 없습니다.");
    kv($("proof"),[["바이너리 SHA-256",sw.binary_sha256],["Cargo.lock",r.swc.lock_url],["잠금 파일 지문",r.swc.lock_sha256]]);
    value("subheading","컴파일러에서 찾은 소스 경로");
    const weight = rec => rec.status === "unresolved" ? 0 : rec.status === "git" ? 1 :
      rec.source_kind === "workspace-version-differs" ? 2 : rec.status === "repository" ? 3 : 4;
    for (const c of [r.swc.git,...rows].sort((a,b) => weight(a)-weight(b))) {
      const differs = c.source_kind === "workspace-version-differs";
      add(c.name+" "+c.version, differs?"버전 차이 · 참고":labels[c.status], !c.notices || weight(c)===0 || differs, c, panel => {
        if (differs) node(panel,"p","저장소의 버전이 패키지와 다릅니다. 이 원문의 적용 여부를 검토하세요.");
        if (c.status === "unresolved") node(panel,"p","배포 소스에서 적용 원문을 확인하지 못했습니다. 문의 초안에 포함됩니다.");
        kv(panel,[["선언",c.declared],["배포 소스",c.url],["소스 SHA-256",c.sha256]]);
        if (c.commit) kv(panel,[["Git 커밋",c.commit],["파일 경로",c.files.join(", ")]]);
        for (const [origin,pin] of Object.entries(c.notices)) ref(panel,c.name+" · "+origin.split("/").pop(),origin,pin);
      });
    }
  }
  function guide(lead, text) {
    $("guide").replaceChildren();
    node($("guide"),"strong",lead);
    $("guide").append(text);
  }
  function library(panel, item) {
    kv(panel,[["선언",item.declaration],["범위",item.scope]]);
    for (const source of item.sources) {
      kv(panel,[["소스",source.url],["소스 지문",source.sha256]]);
      for (const doc of source.notices) {
        const label = doc.kind === "nested" ? "하위 자료" : doc.kind === "reference" ? "참고" : "원문";
        ref(panel, label+" · "+doc.path, item.name+" "+(item.version||""),doc.sha256);
      }
    }
  }
  function showImages(target) {
    const native = r.images.targets[target], stats = native.totals;
    guide("버전 표식 "+stats.tagged_versions+"개 · 함수 정의 "+stats.defined_symbols+"개 · 소스 문구 "+stats.source_markers+"개",
      "각 숫자는 해당 근거가 있는 구성 요소 수입니다. 한 구성 요소에 여러 근거가 있을 수 있습니다. 표식이 없다는 이유로 배포에서 제외됐다고 판단할 수 없습니다.");
    kv($("proof"),[["라이브러리",native.links.library],["바이너리 지문",native.native_sha256],
      ["연결 모듈 지문",native.binding_sha256]]);
    value("subheading","이미지 처리 라이브러리");
    for (const row of native.components) {
      const detail = r.vips.libraries.find(s => s.name === row.name);
      const badge = row.tagged_version ? "버전 표식" : row.defined_symbols.length ? "함수 정의" :
        row.source_markers ? "소스 문구" : "표식 미확인";
      add(row.name+" "+(row.version||"버전 미확인"),badge,badge==="표식 미확인",[row,detail],panel => {
        kv(panel,[["버전 표식",row.tagged_version?"있음":"미확인"],
          ["함수 정의",row.defined_symbols.join(", ")||"미확인"],["소스 문구",row.source_markers+"건"],
          ["제작 조건",row.recipe_selected===null?"추가 확인":row.recipe_selected?"선택":"선택 안 됨"]]);
        library(panel,detail);
      });
    }
  }
  function showOther(kind, pkg) {
    if (kind === "markers") {
      guide("세 사본의 적용 원문 확인 필요", "독립 패키지와 Next.js 안의 사본은 내용이 같아도 적용 범위를 따로 확인하세요.");
      value("subheading","배포된 사본");
      for (const c of r.markers.copies) {
        const title = (c.id.startsWith("embedded") ? "Next.js 내장" : "독립 패키지") + " · " + c.name;
        add(title,"원문 미확인",true,c,panel => {
          kv(panel,[["사본 ID",c.scope_sha256],["포함 패키지",c.package+" "+c.package_version],
            ["패키지 지문",c.package_sha256],["내부 경로",c.archive_path],["선언",c.declared],
            ["npm 원본",c.npm_url],...Object.entries(c.files)]);
        });
      }
    } else if (kind === "env") {
      guide("배포용 JavaScript 재현 일치", "환경 설정 파일 "+r.env.bytes.toLocaleString("ko-KR")+"바이트를 대조했습니다. 패키지 전체의 재현 여부는 확인하지 않았습니다.");
      value("subheading","파일 재현에 사용한 라이브러리");
      for (const item of r.env.libraries) add(item.name+" "+item.version,"배포 소스 원문",false,item,panel => library(panel,item));
    } else {
      guide("개발 의존성으로 설치 묶음에 포함", "패키지 안에 직접 고지 파일이 없습니다. 같은 버전의 발행 기록에 연결된 저장소 문서 두 건을 검토하세요.");
      value("subheading","개발 의존성의 구성 파일");
      add(pkg.name+" "+pkg.version,"저장소 참고",false,[r.saxes,pkg],panel => {
        kv(panel,Object.entries(r.saxes.members));
        for (const doc of pkg.references) ref(panel,doc.title,doc.url,doc.sha256);
      });
    }
  }
  function refresh(keepFilters = false) {
    const target = $("target").value, edition = $("edition").value;
    const current = r.profiles[edition+"-"+target], check = r.candidate.editions[edition];
    const kind = choice.value, pkg = r.packages[current.gaps[kind]];
    const changes = check.python_changes;
    value("compareText",candidate + " · 의존성 동일 · 서버 모듈 " + changes.length + "개 변경");
    value("scope","학교 설치본의 웹 파일과 의존성 목록, 실습 자료가 후보판과 같습니다. 후보판의 학교 발급·설치·운영 검증은 별도입니다.");
    $("hashes").replaceChildren();
    kv($("hashes"),[["학교 설치 ZIP",current.installer_sha256],["의존성 묶음",current.bundle_sha256],
      ["구성 명세",current.bom_sha256],["후보판 설치 ZIP",check.installer],["후보판 검증값",r.candidate.candidate_sha256]]);
    $("changes").replaceChildren();
    for (const entry of changes) node($("changes"),"p",(entry.after ? (entry.before?"수정":"추가") : "삭제")+" · "+entry.name);
    for (const [key,btn] of controls) btn.setAttribute("aria-pressed",String(key===kind));
    value("category",options.find(item=>item[0]===kind)[1]);
    value("package",pkg.name+" "+pkg.version);
    value("via", (pkg.dev?"개발 의존성":"포털") + " → "+pkg.path.join(" → "));
    $("packageInfo").open = false;
    $("proof").replaceChildren();
    kv($("proof"),[["npm 파일",pkg.member],["패키지 지문",pkg.sha256],["선언",pkg.declared],["배포 위치",pkg.url]]);
    if (kind !== "saxes") for (const doc of pkg.references) ref($("proof"),doc.title,doc.url,doc.sha256);
    records = [];
    if (kind === "swc") showCrates(target);
    else if (kind === "images") showImages(target);
    else showOther(kind,pkg);
    const previous = keepFilters ? filter.value : "";
    filter.replaceChildren(new Option("모든 유형",""));
    for (const badge of new Set(records.map(item => item.badge))) filter.add(new Option(badge,badge));
    $("by").hidden = filter.options.length < 3;
    if (Array.from(filter.options).some(x => x.value === previous)) filter.value = previous;
    if (!keepFilters) query.value = "";
    renderResults();
  }
  choice.onchange = () => refresh();
  for (const el of [$("target"),$("edition")]) el.onchange = () => refresh(true);
  query.oninput = filter.onchange = () => renderResults();
  $("reset").onclick = () => { query.value=""; filter.value=""; renderResults(); query.focus(); };
  refresh();
  $("failure").hidden = true;
  $("ready").hidden = false;
  $("save").disabled = false;
})().catch(() => {
  document.getElementById("failure").textContent = "검토 자료를 확인하지 못했습니다. 최신 Chrome에서 열고 파일 지문과 수령 경로를 확인하세요.";
});
