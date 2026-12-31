"use strict";
const $ = id => document.getElementById(id);
const bytes = text => Uint8Array.from(atob(text), c => c.charCodeAt(0));
const decode = data => new TextDecoder("utf-8", {fatal:true}).decode(data);
const raw = item => bytes(item.data);
const json = JSON.stringify;
const same = (left,right) => json(left) === json(right);
const row = (parent,tag,text) => {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text;
  parent.append(el);
  return el;
};

async function digest(data) {
  const result = new Uint8Array(await crypto.subtle.digest("SHA-256",data));
  return Array.from(result,n=>n.toString(16).padStart(2,"0")).join("");
}
function status(state, title, body) {
  const result = $("result");
  result.replaceChildren();
  row(result,"strong",title);
  row(result,"span",body);
  result.dataset.state = state;
}

function pipTool(c) {
  // Installed-Pack reports the machine's pip separately. Its version is not a supplier pin.
  const v = c.version;
  if (typeof v !== "string" || !/^\d+(?:\.\d+){1,3}$/.test(v) ||
      c.type !== "application" || c.name !== "pip" || c.purl !== "pkg:pypi/pip@"+v ||
      !same(Object.keys(c),["bom-ref","name","properties","purl","type","version"]) ||
      ![3,4].includes(c.properties.length)) return false;
  const [meta,path,role,license] = c.properties;
  return meta.name==="autograde:manifest-sha256" && /^[0-9a-f]{64}$/.test(meta.value)
    && same(path,{name:"autograde:installation-path",value:"lib/python3.12/site-packages/pip-"+v+".dist-info"})
    && same(role,{name:"autograde:role",value:"installer"})
    && (!license || (license.name==="autograde:declared-license" && license.value==="MIT"));
}
function compare(doc, ref) {
  const fail = detail => ["different","이 설치 자료와 일치하지 않습니다.",detail];
  if (!doc || doc.bomFormat!=="CycloneDX" || doc.specVersion!=="1.6" ||
      !Array.isArray(doc.components) || !doc.metadata?.component)
    throw new Error("format");
  if (!Array.isArray(doc.metadata.properties))
    return fail("설치 전 구성 명세를 선택했습니다. 아래 ‘설치 명세를 만드는 방법’을 열고 서버에서 만든 installed.cdx.json을 선택하세요.");
  const read = (data, name) => data.metadata.properties.find(p=>p.name==="autograde:"+name)?.value;
  if (!read(doc,"input-bom-sha256"))
    return fail("설치 전 명세는 비교할 수 없습니다. Installed-Pack으로 만든 설치 후 명세를 선택하세요.");
  for (const [key,label] of [["release","버전"],["edition","설치판"],["target","서버 기종"],
                             ["kit-sha256","설치 ZIP"],["input-bom-sha256","설치 전 명세"]])
    if (read(doc,key)!==read(ref,key)) return fail(label+" 정보가 다릅니다. 해당 서버의 새 명세를 확인하세요.");
  if (!same({...doc,components:[]},{...ref,components:[]}))
    return fail("서버 프로그램 또는 명세의 기본 정보가 다릅니다. 설치 원본을 확인하세요.");
  const entries = new Map(ref.components.map(c=>[c.purl,c]));
  const ids = new Set();
  let pip = false;
  for (const item of doc.components) {
    const id = item["bom-ref"];
    if (!/^component-[1-9]\d*$/.test(id) || ids.has(id)) return fail("중복되거나 잘못된 항목이 있습니다.");
    ids.add(id);
    if (pipTool(item) && !pip) {
      pip=true;
      continue;
    }
    const expected = entries.get(item.purl);
    if (!expected) return fail("추가되거나 중복된 패키지 또는 다른 버전이 있습니다. 설치 점검을 다시 실행하세요.");
    // Order and numeric IDs can change when optional paths are absent.
    if (!same(item,{...expected, "bom-ref":id}))
      return fail(expected.name+" 패키지의 설치 경로 또는 메타데이터가 다릅니다. 원본과 대조하세요.");
    entries.delete(item.purl);
  }
  for (const c of entries.values()) {
    if (!((c.group==="@img" && c.name==="sharp-wasm32") || (c.group==="@emnapi" && c.name==="runtime")))
      return fail("필수 패키지 "+c.name+" 누락. 점검 도구의 기본 검사로 설치 상태를 확인하세요.");
  }
  const count = doc.components.length + 1 - Number(pip);
  return ["matched","설치 명세가 일치합니다.",
    "서버 프로그램 포함 "+count+"개 항목을 대조했습니다." +
    (pip?" 설치 도구 pip는 별도입니다.":"") + (entries.size?" 선택 패키지 "+entries.size+"개는 설치되지 않았습니다.":"")];
}

function attachComparison(ref) {
  const input = $("installed");
  let sequence = 0;
  input.addEventListener("change",async () => {
    const number = ++sequence;
    const file = input.files[0];
    input.value = "";
    status("working","대조 중입니다.","설치판과 패키지 정보를 확인하고 있습니다.");
    try {
      if (!file || !file.size || file.size>512*1024) throw new Error("size");
      const text = decode(await file.arrayBuffer());
      if (sequence!==number) return;
      const data = JSON.parse(text);
      // The original CLI emits one deterministic layout. Reject edited and duplicate-key documents.
      if (json(data,null,2)+"\n"!==text) throw new Error("layout");
      status(...compare(data,ref));
    } catch {
      if (sequence===number)
        status("invalid","명세를 읽을 수 없습니다.","Installed-Pack에서 새로 만든 원본 JSON을 선택하세요. 최대 512 KiB입니다.");
    }
  });
}

function showLibraries(vips) {
  $("native").textContent = vips.package + " " + vips.version;
  const filter = $("filter");
  function show() {
    const query = filter.value.trim().toLowerCase();
    const found = vips.components.filter(c=>c.name.toLowerCase().includes(query));
    $("found").textContent = "전체 "+vips.components.length+"개 중 "+found.length+"개";
    $("libraries").replaceChildren();
    for (const c of found) {
      const tr = row($("libraries"),"tr");
      row(tr,"td",c.name);
      row(tr,"td",c.version || "미확인");
      row(tr,"td",c.declaration.replace(/\[([^\]]+)\]\([^)]+\)/g,"$1"));
    }
  }
  filter.addEventListener("input",show);
  show();
}

async function start() {
  const packet = $("packet");
  const data = JSON.parse(decode(bytes(packet.content.textContent)));
  packet.remove();
  for (const [key,file] of Object.entries(data.files)) {
    const content = raw(file);
    if ((await digest(content))!==file.sha256) throw new Error("file");
    $(key).addEventListener("click",()=>{
      const link=document.createElement("a");
      const type=key==="notices" ? "text/plain;charset=utf-8" : "application/json";
      link.href=URL.createObjectURL(new Blob([content],{type}));
      link.download=file.name;
      link.click();
      setTimeout(()=>URL.revokeObjectURL(link.href),30000);
      $("exportStatus").textContent="저장을 요청했습니다. 브라우저의 다운로드 목록을 확인하세요.";
    });
  }
  const info=JSON.parse(decode(raw(data.files.details)));
  if (info.bom_sha256!==data.files.bom.sha256 || info.notices_sha256!==data.files.notices.sha256)
    throw new Error("profile");
  $("release").textContent=info.release;
  $("profile").textContent=data.label;
  $("counts").textContent="설치 전 입력 기준으로 Python "+info.python+"개, 웹 "+info.npm+"개와 원문 "+
    info.original_text_count+"개를 수록했습니다.";
  for (const c of info.missing_direct_notice) {
    const group=row($("gaps"),"details");
    const summary=row(group,"summary");
    const name=row(summary,"span",c.name+" ");
    row(name,"small",c.version);
    row(summary,"b",c.label);
    row(group,"p",c.explanation);
    row(group,"p","패키지의 선언 · "+c.declared);
    for (const source of c.sources) row(group,"p",source.title+" · "+source.url);
  }
  for (const [name,pin] of [["설치 ZIP",info.installer_sha256],[info.kit,info.kit_sha256],
       [info.guide,info.guide_sha256],...Object.values(data.files).map(f=>[f.name,f.sha256])]) {
    row($("hashes"),"dt",name);
    row($("hashes"),"dd",pin);
  }
  showLibraries(info.vips);
  attachComparison(data.reference);
  $("load").hidden=true;
  $("ready").hidden=false;
}
start().catch(()=>{
  $("load").textContent="검토 자료를 확인할 수 없습니다. 원본 HTML 지문을 확인하고 최신 Chrome에서 다시 여세요.";
});
