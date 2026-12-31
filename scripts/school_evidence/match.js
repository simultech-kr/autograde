(() => {
  "use strict";
  const el = id => document.getElementById(id);
  const bytes = value => {
    if (Uint8Array.fromBase64) return Uint8Array.fromBase64(value);
    const binary = atob(value), output = new Uint8Array(binary.length);
    for (let i=0; i<binary.length; i++) output[i] = binary.charCodeAt(i);
    return output;
  };
  const data = JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(bytes(el("packet").textContent)));
  const profiles = Object.values(data.profiles);
  const names = new Set(profiles.flatMap(p => Object.keys(p.inputs)));
  const labels = ["포털 구성 안내", "Python 채점기", "채점기 고지"];
  const rows = Array.from(el("list").children);
  const role = name => name === "components.html" ? 0 : name === "grader-notices.txt" ? 2 : 1;
  const binary = el("binary").textContent;
  const selected = new Map();
  let operation = 0, download = null;
  const pin = async buffer => Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",buffer)),
    b => b.toString(16).padStart(2,"0")).join("");
  function display(title,message,state="") {
    el("panel").dataset.state = state;
    el("title").textContent = title;
    el("status").textContent = message;
  }
  function invalidate() {
    download = null;
    el("save").disabled = true;
    el("tip").textContent = "세 파일 모두 일치하면 자료를 받을 수 있습니다.";
    el("zipHash").textContent = "";
    el("summary").hidden = true;
    el("overview").hidden = false;
    el("summary").querySelector("details").open = false;
  }
  function lists() {
    el("count").textContent = selected.size + " / 3";
    el("binary").textContent = selected.get(1)?.name || binary;
    rows.forEach((li,i) => {
      li.className = selected.has(i) ? "ok" : "";
      li.lastElementChild.textContent = selected.has(i) ? "일치" : "대기";
    });
    el("pick").textContent = selected.size === 3 ? "다른 수령본 선택" : selected.size ? "파일 추가" : "파일 선택";
    el("pick").classList.toggle("light",selected.size === 3);
  }
  function clear() {
    ++operation;
    selected.clear();
    invalidate();
    lists();
    el("files").value = "";
    el("reset").disabled = true;
    el("pick").disabled = false;
    display("파일을 기다리고 있습니다","세 파일을 확인하면 설치판과 서버 기종을 자동으로 표시합니다.");
  }
  function reject(message, index) {
    display("파일을 다시 확인하세요",message,"error");
    if (index !== undefined) {
      selected.delete(index);
      lists();
      rows[index].className = "error";
      rows[index].lastElementChild.textContent = "다시 선택";
    }
  }
  async function inspect(files) {
    if (!files.length) return;
    const id = ++operation;
    invalidate();
    if (selected.size === 3) selected.clear();
    lists();
    el("pick").disabled = true;
    el("reset").disabled = false;
    try {
      const types = files.map(f => role(f.name));
      if (files.length > 3 || files.some(f => !names.has(f.name)) || new Set(types).size !== types.length) {
        return reject("목록에 표시된 세 종류만 선택하세요. 다른 폴더의 파일이 섞였다면 초기화한 뒤 다시 고르세요.");
      }
      display("파일 대조 중","선택한 파일의 크기와 SHA-256을 확인하고 있습니다.");
      for (const type of types) selected.delete(type);
      lists();
      const next = new Map(selected);
      for (const [i,file] of files.entries()) {
        const index = types[i];
        const candidates = profiles.filter(p => p.inputs[file.name]?.size === file.size);
        if (!candidates.length) return reject(labels[index] + " 파일의 크기가 다릅니다. 원본을 다시 선택하세요.",index);
        const hash = await pin(await file.arrayBuffer());
        if (id !== operation) return;
        if (!candidates.some(p => p.inputs[file.name].sha256 === hash)) {
          return reject(labels[index] + " 지문이 다릅니다. 이 파일을 열지 마세요. 수령 도구에서 확인한 원본으로 다시 시도하세요.",index);
        }
        next.set(index,{name:file.name,hash});
      }
      const matches = profiles.filter(p => Array.from(next.values()).every(f => p.inputs[f.name]?.sha256 === f.hash));
      if (!matches.length) {
        selected.clear();
        lists();
        return reject("서로 다른 기종의 파일이 섞였습니다. 같은 수령 폴더에서 세 파일을 다시 선택하세요.");
      }
      next.forEach((v,k) => selected.set(k,v));
      lists();
      if (next.size < 3) {
        return display("파일 " + next.size + "개 일치",labels.filter((_,i) => !next.has(i)).join(", ") + " 파일을 추가하세요.");
      }
      if (matches.length !== 1) throw new Error();
      const profile = matches[0];
      const zip = new Blob(profile.pieces.map(k => bytes(data.blocks[k])),{type:"application/zip"});
      const hash = await pin(await zip.arrayBuffer());
      if (id !== operation) return;
      if (zip.size !== profile.size || hash !== profile.sha256) throw new Error();
      el("summary").hidden = false;
      el("overview").hidden = true;
      el("portal").textContent = "Python " + profile.python + "개 · 웹 " + profile.npm + "개";
      el("grader").textContent = profile.grader + "개 · " + profile.cpu;
      el("supplement").textContent = data.totals.texts + "개";
      el("zipHash").textContent = hash;
      el("tip").textContent = "ZIP을 별도 폴더에 저장하세요.";
      display(profile.title,"세 파일이 일치합니다. 신청한 환경과 같은지 확인한 뒤 ZIP을 풀고 START.html을 여세요.","ok");
      download = {zip,name:profile.package};
      el("save").disabled = false;
    } catch {
      if (id !== operation) return;
      selected.clear();
      lists();
      return reject("파일을 읽거나 검토 ZIP을 확인하지 못했습니다. 원본에 접근할 수 있는지 확인하고 다시 시도하세요.");
    } finally {
      if (id === operation) el("pick").disabled = false;
    }
  }
  el("release").textContent = data.release;
  if (!globalThis.crypto?.subtle) {
    display("이 브라우저에서는 파일 대조를 할 수 없습니다.","파일을 로컬에 저장한 뒤 최신 Chrome 또는 Edge에서 여세요.","error");
    return;
  }
  el("pick").addEventListener("click",() => el("files").click());
  el("files").addEventListener("change", e => {
    const files = Array.from(e.target.files);
    e.target.value = "";
    inspect(files);
  });
  el("reset").addEventListener("click",() => { clear(); el("pick").focus(); });
  el("save").addEventListener("click",() => {
    if (!download) return;
    const link = document.createElement("a");
    link.download = download.name;
    link.href = URL.createObjectURL(download.zip);
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href),30000);
    el("tip").textContent = "다운로드 폴더에서 " + download.name + " 파일을 확인하세요.";
  });
  window.addEventListener("pageshow", e => { if (e.persisted) clear(); });
  clear();
})();
