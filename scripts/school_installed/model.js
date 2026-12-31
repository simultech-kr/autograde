// Canonical identities come from the six reviewed installers, never from a submitted report.
const stringify = JSON.stringify;
const equal = (a,b) => stringify(a) === stringify(b);
const issue = {
  other:"이전 판 또는 다른 제품의 결과입니다. 현재 학교 서버에서 새로 점검하세요.",
  format:"검사 도구가 만든 원본 JSON인지 확인하세요. 편집했거나 중간에 끊긴 파일은 열 수 없습니다.",
  input:"설치 전 명세입니다. 서버 점검으로 만든 installed.cdx.json을 선택하세요.",
  summary:"이 파일은 서버 연결까지 확인하는 report.json입니다. 같은 폴더의 review.json을 선택하세요.",
  pair:"두 파일이 서로 다른 설치판·기종이거나 패키지 내역이 다릅니다. 같은 점검 폴더에서 다시 선택하세요.",
  gap:"설치 차이가 있는 결과에는 설치 명세가 생성되지 않습니다. review.json만 선택하세요.",
  repeated:"같은 종류의 파일을 두 번 선택했습니다. review.json과 installed.cdx.json을 한 개씩 선택하세요.",
  inventory:"설치 명세의 패키지·지문·기종이 배포 기준과 다릅니다. 해당 서버에서 새로 대조하세요.",
  read:"JSON 파일을 한 번에 1~2개 선택하세요. 파일마다 최대 512 KiB까지 확인할 수 있습니다."
};
const check = (valid,key="format") => { if (!valid) throw new Error(key); };
const labels = {
  present:"일치", mismatch:"내용 불일치", missing:"필수 항목 누락", unexpected:"목록 외 항목",
  foreign:"다른 기종용 설치", optional_absent:"미설치 허용", tool:"설치 도구"
};
const advice = {
  missing:"설치 기록에서 해당 패키지 설치가 끝났는지 확인하세요.",
  mismatch:"이름과 버전이 같아도 파일이 다를 수 있습니다. 공급사의 배포 원본과 설치 이력을 확인하세요.",
  unexpected:"목록에 없는 패키지가 추가된 경위를 확인하세요. 결과에 원래 이름은 기록되지 않습니다.",
  foreign:"설치한 의존성 파일의 CPU 종류가 서버와 일치하는지 확인하세요."
};
const differs = item => Object.hasOwn(advice,item.status);
const numeric = v => typeof v === "string" && /^\d+(?:\.\d+){1,3}$/.test(v) && v.length <= 64;
const packageKey = (kind,name,version) => kind + " " + name + "@" + version;
function baseline(profile) {
  check(Object.hasOwn(data.expected,profile),"other");
  const catalog = data.catalogue.profiles[profile], all = new Map();
  function add(ecosystem,name,version,direct_notice,foreign=false) {
    const optional = foreign || (ecosystem === "npm" && ["@emnapi/runtime","@img/sharp-wasm32"].includes(name));
    const key = packageKey(ecosystem,name,version);
    check(!all.has(key));
    all.set(key,{ecosystem,name,version,direct_notice,foreign,optional});
  }
  for (const [name,[version,direct]] of Object.entries(catalog.python)) add("python",name,version,direct);
  for (const spec of data.catalogue.foreign) {
    const i = spec.lastIndexOf("@"), pair = catalog.npm[spec];
    add("npm",spec.slice(0,i),spec.slice(i+1),pair ? pair[1] : null,!pair);
  }
  return all;
}

function review(doc) {
  check(doc.release === data.release,"other");
  check(equal(Object.keys(doc),["checked_at","code","components","edition","production_approved","release","schema","target"]));
  check(doc.production_approved === false && typeof doc.edition === "string" && typeof doc.target === "string");
  const profile = doc.edition + "-" + doc.target;
  check(typeof doc.checked_at === "string" && /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/.test(doc.checked_at)
        && new Date(doc.checked_at).toISOString() === doc.checked_at.slice(0,-1) + ".000Z");
  const left = baseline(profile), extras = {python:0,npm:0};
  let tool = false;
  check(Array.isArray(doc.components));
  for (const c of doc.components) {
    check(equal(Object.keys(c),["direct_notice","ecosystem","name","status","version"]));
    const {ecosystem:kind,name,version,status,direct_notice:direct} = c;
    check(typeof status === "string" && typeof name === "string" && typeof version === "string" &&
      (kind === "npm" || kind === "python") && Object.hasOwn(labels,status));
    if (status === "tool") {
      check(!tool && kind === "python" && name === "pip" && numeric(version) && direct === null);
      tool = true;
    } else if (status === "unexpected") {
      check(name === "unexpected-" + kind + "-" + (++extras[kind]) && !version && direct === null);
    } else {
      const key = packageKey(kind,name,version), item = left.get(key);
      check(item && item.name === name && item.version === version && item.direct_notice === direct);
      if (item.foreign) check(["foreign","optional_absent"].includes(status));
      else if (status === "optional_absent") check(item.optional);
      else check(["present","missing","mismatch"].includes(status));
      left.delete(key);
    }
  }
  check(!left.size && doc.code === (doc.components.some(differs) ? "difference" : "ok"));
  return {profile, rows:doc.components, date:doc.checked_at, type:"review"};
}

function validatePip(item) {
  const v = item.version, props = item.properties;
  check(numeric(v) && Array.isArray(props) && [3,4].includes(props.length));
  const hash = props[0].value;
  check(typeof hash === "string" && /^[a-f0-9]{64}$/.test(hash));
  const expected = [
    {name:"autograde:manifest-sha256",value:hash},
    {name:"autograde:installation-path",value:"lib/python3.12/site-packages/pip-"+v+".dist-info"},
    {name:"autograde:role",value:"installer"}
  ];
  if (props.length === 4) expected.push({name:"autograde:declared-license",value:"MIT"});
  check(equal(item,{"bom-ref":item["bom-ref"],name:"pip",properties:expected,purl:"pkg:pypi/pip@"+v,
                    type:"application",version:v}),"inventory");
  return {ecosystem:"python",name:"pip",version:v,status:"tool",direct_notice:null};
}

function inventory(doc) {
  const props = doc.metadata?.properties;
  check(Array.isArray(props) && props.some(p=>p.name === "autograde:input-bom-sha256"),"input");
  const value = key => props.find(p => p.name === "autograde:" + key)?.value;
  check(value("release") === data.release,"other");
  const profile = value("edition") + "-" + value("target");
  const left = baseline(profile), ref = data.expected[profile];
  check(Array.isArray(doc.components) && equal({...doc,components:[]},{...ref,components:[]}),"inventory");
  const known = new Map(ref.components.map(c=>[c.purl,c]));
  const ids = new Set(), rows = [];
  function mark(kind,name,version) {
    const key = packageKey(kind,name,version), item = left.get(key);
    check(item && !item.foreign,"inventory");
    rows.push({...item,status:"present"});
    left.delete(key);
  }
  mark("python",ref.metadata.component.name,ref.metadata.component.version);
  let pip = false;
  for (const item of doc.components) {
    const id = item["bom-ref"];
    check(typeof id === "string" && /^component-[1-9]\d{0,2}$/.test(id) && !ids.has(id),"inventory");
    ids.add(id);
    if (item.type === "application") {
      check(!pip,"inventory");
      rows.push(validatePip(item));
      pip = true;
      continue;
    }
    const locked = known.get(item.purl);
    check(locked && equal(item,{...locked,"bom-ref":id}),"inventory");
    known.delete(item.purl);
    const name = item.group ? item.group + "/" + item.name : item.name;
    mark(item.purl.startsWith("pkg:npm/") ? "npm" : "python",name,item.version);
  }
  for (const item of left.values()) {
    check(item.optional,"inventory");
    rows.push({...item,status:"optional_absent"});
  }
  return {profile,rows,type:"cdx",date:null};
}

async function parse(file) {
  check(/\.json$/i.test(file.name) && file.size && file.size <= 512*1024,"read");
  const raw = new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(await file.arrayBuffer());
  const doc = JSON.parse(raw);
  if (doc?.schema === "autograde.inspection.v1") throw new Error("summary");
  if (doc?.schema === "autograde.installed-pack.v1") {
    check(file.size <= 128*1024 && raw === stringify(doc) + "\n");
    return review(doc);
  }
  check(doc?.bomFormat === "CycloneDX" && raw === JSON.stringify(doc,null,2) + "\n");
  return inventory(doc);
}

function combine(inputs) {
  if (inputs.length === 1) return inputs[0];
  const summary = inputs.find(x=>x.type === "review"), manifest = inputs.find(x=>x.type === "cdx");
  check(summary && manifest,"repeated");
  check(!summary.rows.some(differs),"gap");
  const stamp = rows => rows.map(c=>[c.ecosystem,c.name,c.version,c.status,c.direct_notice]).map(x=>stringify(x)).sort();
  check(summary.profile === manifest.profile && equal(stamp(summary.rows),stamp(manifest.rows)),"pair");
  return {...summary,type:"both"};
}
