;(async () => {
  "use strict";
  const by = id => document.getElementById(id);
  const target = by("target"), edition = by("edition"), zip = by("zip");
  const signature = by("signature"), fingerprint = by("fingerprint");
  const button = by("verify"), progress = by("progress");
  const chunk = 8 * 1024 * 1024;
  let revision = 0, needsSignature = false, selected;
  const manifest = new Map();

  function show(state, title, text) {
    by("result").dataset.state = state;
    by("status").textContent = title;
    by("message").textContent = text;
    by("next").hidden = state !== "signed" && state !== "unsigned";
    progress.hidden = state !== "checking";
    button.disabled = !selected || zip.files.length !== 1 || state === "checking";
  }

  async function digest(bytes) {
    const data = await crypto.subtle.digest("SHA-256", bytes);
    return [...new Uint8Array(data)].map(b=>b.toString(16).padStart(2,"0")).join("");
  }

  function invalidate() {
    revision++;
    const file = zip.files[0];
    by("chosen").textContent = file?.name || "선택한 파일 없음";
    needsSignature ||= !!signature.files.length || !!fingerprint.value.length;
    by("selected").textContent = signature.files[0]?.name || "선택 안 함";
    by("match").textContent = needsSignature ? "· 두 항목 모두 필요" : "· 서명을 받은 경우";
    button.textContent = needsSignature ? "파일과 서명 확인" : "설치 파일 확인";
    if (!selected) show("idle", "서버를 선택하세요", "서버 장비와 로그인 방식을 선택하면 ZIP을 확인할 수 있습니다.");
    else if (!file) show("ready", "설치 파일을 선택하세요", "표시된 파일 이름과 장비를 대조하세요.");
    else show("ready", "확인 전", "위의 확인 버튼을 누르세요. 서명 없이 확인하면 발행자를 확인할 수 없습니다.");
  }

  function choose() {
    const name = "Autograde-Classroom-R10.49.62-" + edition.value + "-" + target.value + ".zip";
    selected = manifest.get(name);
    zip.value = "";
    zip.disabled = !selected;
    by("expected").hidden = !selected;
    by("prompt").hidden = !!selected;
    if (selected) {
      by("name").textContent = name;
      by("pin").textContent = selected.sha256;
      by("size").textContent = (selected.size/1048576).toFixed(1) + " MiB · Python 3.12 채점기 포함";
      by("kind").textContent = edition.value === "google" ?
        "Google 로그인을 사용하려면 별도 설정이 필요합니다. Classroom 명단 연동은 선택 사항입니다." :
        "학번과 비밀번호로 수업을 진행합니다. Google 계정이 필요하지 않습니다.";
    }
    invalidate();
  }

  function reset() {
    target.value = edition.value = signature.value = fingerprint.value = "";
    needsSignature = false;
    by("signature-info").open = false;
    choose();
  }

  function failed(why) {
    show("failed", "확인 중단", why);
  }

  async function check(bytes) {
    const item = selected, file = zip.files[0], proof = signature.files[0];
    const pin = fingerprint.value.trim(), signed = needsSignature, token = ++revision;
    if (!item || !file || file.name !== item.name) return failed("선택한 장비와 판에 해당하는 원본 ZIP을 확인하세요. 파일명을 바꾸지 마세요.");
    if (file.size !== item.size) return failed("파일 크기가 다릅니다. 다운로드 완료 여부를 확인하세요.");
    if (signed && (!pin || !proof || proof.name !== "delivery.json.sig" || !proof.size || proof.size > 4096)) {
      by("signature-info").open = true;
      return failed("원본 delivery.json.sig와 별도 경로로 받은 발행자 지문을 모두 입력하세요.");
    }
    progress.max = item.chunks.length;
    progress.value = 0;
    show("checking", "설치 파일 확인 중", "다른 파일을 선택하면 기존 검사가 취소됩니다.");
    if (signed) {
      try {
        const armor = new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(await proof.arrayBuffer());
        if (token !== revision) return;
        if (await verifyDeliverySignature(armor, bytes, pin, "__NAMESPACE__") !== true) throw new Error();
      } catch (err) {
        if (token !== revision) return;
        return failed(err?.code === "unsupported" ? "이 브라우저에서는 서명을 확인할 수 없습니다." :
          "이 설치 목록의 서명과 발행자 지문을 확인할 수 없습니다. 파일을 열지 마세요.");
      }
    }
    // Bind every range to the ordered, pinned digest list. At most 8 MiB per read.
    try {
      for (let i = 0; i < item.chunks.length; i++) {
        if (token !== revision) return;
        const part = await file.slice(i*chunk,(i+1)*chunk).arrayBuffer();
        const actual = await digest(part);
        if (token !== revision) return;
        if (actual !== item.chunks[i]) return failed("ZIP의 내용이 다릅니다. 원본을 다시 받아 확인하세요.");
        progress.value = i+1;
      }
    } catch {
      if (token === revision) failed("설치 파일을 읽지 못했습니다. 원본을 다시 선택하세요.");
      return;
    }
    if (token !== revision) return;
    if (signed) show("signed", "파일·서명 일치", "설치 ZIP과 발행자의 목록 서명을 확인했습니다. 내부 모의 수업 전용입니다.");
    else show("unsigned", "파일 일치 · 발행자 미확인", "서명을 확인하지 않았습니다. 별도 신뢰 경로로 기준 지문을 확인한 내부 시험용 파일만 사용하세요.");
  }

  try {
    const bytes = Uint8Array.from(atob(by("manifest").textContent.trim()), c => c.charCodeAt(0));
    if (await digest(bytes) !== "__PIN__") throw new Error();
    const data = JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(bytes));
    if (data.production_approved !== false || data.schema !== "autograde.delivery.v1" || data.artifacts.length !== 6)
      throw new Error();
    for (const row of data.artifacts) {
      if (row.audience !== "institution" || row.release !== "R10.49.62" || row.size <= 0 ||
          row.chunks.length !== Math.ceil(row.size / chunk) || manifest.has(row.name)) throw new Error();
      manifest.set(row.name, row);
    }
    for (const node of [edition,target]) node.addEventListener("change",choose);
    for (const node of [zip,signature,fingerprint]) {
      node.addEventListener("input",invalidate);
      node.addEventListener("change",invalidate);
    }
    reset();
    by("reset").disabled = false;
    by("reset").addEventListener("click",reset);
    button.addEventListener("click",()=>check(bytes));
    window.addEventListener("pagehide",reset);
    window.addEventListener("pageshow",e=>{ if(e.persisted) reset(); });
  } catch {
    show("unavailable","검증기를 사용할 수 없습니다","신뢰할 수 있는 원본 화면과 Web Crypto를 지원하는 브라우저를 사용하세요.");
  }
})();
