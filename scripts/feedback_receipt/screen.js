(() => {
  "use strict";
  const manifest = Uint8Array.from(atob("@@MANIFEST@@"), c => c.charCodeAt(0));
  const records = JSON.parse(new TextDecoder().decode(manifest)).artifacts;
  const role = {student:"학생", instructor:"교수자", institution:"전산 담당자"};
  const notices = {
    student:"학생에게는 자전거 대여료 연습 ZIP 한 개만 전달하세요.",
    instructor:"정답과 비공개 테스트가 포함된 자료입니다. 학생에게 보내지 마세요.",
    institution:"설치·점검 파일은 전산 담당자 전용입니다. 학생에게 보내지 마세요."
  };
  const purposes = new Map([
    ["@@WORKSHOP@@","수업 체험 · 힌트 전달과 재제출"],
    ["Autograde-Python-Demo-@@RELEASE@@-Instructor-Only.zip","교수자 시연 · 과제 제작과 모의 채점"],
    ["Autograde-Instructor-Bicycle.zip","과제 등록 · 캠퍼스 자전거 대여료"],
    ["Autograde-Instructor-Python.zip","과제 등록 · Decimal 정밀도와 나눗셈"],
    ["Autograde-Student-Bicycle.zip","학생 연습 · 캠퍼스 자전거 대여료"],
    ["Autograde-Python-Institution-@@RELEASE@@.zip","기관 서버 설치"],
    ["Autograde-Classroom-Check.pyz","모의 수업 점검"],
    ["Autograde-Ubuntu.pyz","Ubuntu 설치 환경 점검"],
    ["Feedback-Check.pyz","공통 피드백 점검"],
    ["Autograde-Field-@@RELEASE@@.zip","실습실 좌석과 교내망 점검"],
    ["Autograde-Python-@@RELEASE@@-review-v2.zip","기관 검토 자료 2판"]
  ]);
  const errors = {
    empty:["파일을 선택하세요","받은 파일 하나를 선택한 뒤 다시 확인하세요."],
    name:["목록에 없는 파일명입니다","다른 버전이거나 이름이 변경됐을 수 있습니다. 아래 목록에서 파일명을 확인하세요."],
    audience:["수령 대상이 다릅니다","전달을 멈추고 수령 대상과 원본 파일을 다시 확인하세요."],
    missing:["서명 파일을 선택하세요","배포 담당자에게 이 버전의 delivery.json.sig를 요청하세요."],
    fingerprint:["공개키 지문을 확인하세요","별도 경로로 확인한 배포자의 SHA256 공개키 지문을 정확히 입력하세요."],
    namespace:["서명 용도가 다릅니다","기관 평가용 배포 목록에 발급된 서명을 다시 받으세요."],
    signature:["배포 목록의 서명을 확인할 수 없습니다","파일을 열지 말고 배포 담당자에게 이 버전의 서명을 확인하세요."],
    unsupported:["이 브라우저에서는 확인할 수 없습니다","Chrome에서 원본 도구를 열거나 전산 담당자에게 터미널 검사를 요청하세요."],
    different:["파일 내용이 다릅니다","파일을 열거나 공유하지 마세요. 배포 담당자에게 원본을 다시 요청하세요."],
    read:["파일을 읽지 못했습니다","파일 위치와 읽기 권한을 확인한 뒤 다시 선택하세요."]
  };
  const $ = id => document.getElementById(id);
  const audience = $("audience"), artifact = $("artifact"), signed = $("signed");
  const signature = $("signature"), fingerprint = $("fingerprint");
  let revision = 0;

  function inventory() {
    $("hint").textContent = notices[audience.value];
    const rows = records.filter(r => r.audience === audience.value);
    $("inventory-label").textContent = role[audience.value] + "용 파일 목록 · " + rows.length + "개";
    $("inventory").replaceChildren(...rows.map(entry => {
      const item = document.createElement("li"), path = document.createElement("code");
      if (purposes.has(entry.name)) {
        const purpose = document.createElement("span");
        purpose.textContent = purposes.get(entry.name);
        item.append(purpose);
      }
      path.textContent = entry.name;
      item.append(path);
      return item;
    }));
  }
  function show(state, title, message) {
    $("result").dataset.state = state;
    $("headline").textContent = title;
    $("explain").textContent = message;
    $("verify").disabled = state === "working";
  }
  function mark(id,status) {
    $(id).dataset.status = status;
    $(id).textContent = {idle:"대기",off:"미확인",pass:"일치",fail:"확인 필요"}[status];
  }
  function invalidate() {
    revision++;
    $("receipt").hidden = true;
    $("checked").textContent = $("hash").textContent = "";
    $("proof").hidden = !signed.checked;
    $("verify").textContent = signed.checked ? "서명과 파일 확인" : "파일 확인";
    mark("who","idle");
    mark("trust", signed.checked ? "idle" : "off");
    mark("content","idle");
    show("idle", artifact.files.length ? "확인할 준비가 됐습니다" : "파일을 선택하세요",
      signed.checked ? "서명과 지문을 확인한 후 파일 내용을 대조합니다."
        : "배포 목록과 대조합니다. 배포자까지 확인하려면 서명 검사를 선택하세요.");
  }
  function reset() {
    audience.value = "instructor";
    signed.checked = false;
    artifact.value = signature.value = fingerprint.value = "";
    $("inventory").closest("details").open = false;
    inventory();
    invalidate();
  }
  function fail(code) { throw Object.assign(new Error(code),{code}); }
  async function digest(data) {
    const raw = await crypto.subtle.digest("SHA-256",data);
    return Array.from(new Uint8Array(raw),n => n.toString(16).padStart(2,"0")).join("");
  }
  async function verify() {
    invalidate();
    const token = revision, file = artifact.files[0], checkSigner = signed.checked;
    const proof = signature.files[0], fp = fingerprint.value.trim();
    let step = "who";
    show("working","검사 중입니다","파일명과 수령 대상을 확인하고 있습니다.");
    try {
      if (!file) fail("empty");
      const entry = records.find(r => r.name === file.name);
      if (!entry) fail("name");
      if (entry.audience !== audience.value) fail("audience");
      mark(step,"pass");
      if (checkSigner) {
        step = "trust";
        if (!proof) fail("missing");
        if (!proof.size || proof.size > 4096) fail("signature");
        if (!fp) fail("fingerprint");
        $("explain").textContent = "배포 목록의 서명과 지문을 확인하고 있습니다.";
        const raw = await proof.arrayBuffer();
        if (token !== revision) return;
        if (raw.byteLength !== proof.size) fail("signature");
        const armor = new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(raw);
        if (await verifyDeliverySignature(armor, manifest, fp, "autograde-evaluation-v1@simultech-kr") !== true) {
          fail("signature");
        }
        if (token !== revision) return;
        mark(step,"pass");
      }
      step = "content";
      if (entry.size !== file.size) fail("different");
      if (typeof globalThis.crypto?.subtle?.digest !== "function") fail("unsupported");
      const hashes = entry.chunks ?? [entry.sha256];
      const width = entry.chunks ? 8 * 1024 * 1024 : entry.size;
      if (hashes.length !== Math.ceil(file.size / width)) fail("different");
      for (const [index,hash] of hashes.entries()) {
        if (token !== revision) return;
        const start = index * width, end = Math.min(start + width, file.size);
        $("explain").textContent = "파일 내용 대조 중 · " + (index + 1) + " / " + hashes.length;
        const data = await file.slice(start,end).arrayBuffer();
        if (token !== revision) return;
        if (data.byteLength !== end - start || await digest(data) !== hash) fail("different");
      }
      if (token !== revision) return;
      mark(step,"pass");
      $("checked").textContent = entry.name;
      $("hash").textContent = entry.sha256;
      $("receipt").hidden = false;
      if (checkSigner) {
        show("success","파일과 배포자 서명이 일치합니다",
          "입력한 지문으로 배포 목록의 서명을 확인했습니다. " + notices[entry.audience]);
      } else {
        show("unsigned","파일 일치 · 배포자 미확인",
          "서명을 검사하지 않았습니다. " + notices[entry.audience]);
      }
    } catch (err) {
      if (token !== revision) return;
      mark(step,"fail");
      const code = Object.hasOwn(errors,err?.code) ? err.code : step === "trust" ? "signature" : "read";
      show("failure",...errors[code]);
    } finally {
      if (token === revision && matchMedia("(max-width:800px)").matches) {
        $("result").scrollIntoView({block:"nearest"});
      }
    }
  }
  for (const field of [audience,artifact,signed,signature,fingerprint]) {
    const changed = () => {
      if (field === audience) inventory();
      if (field === signed && !field.checked) signature.value = fingerprint.value = "";
      invalidate();
    };
    field.addEventListener("input",changed);
    field.addEventListener("change",changed);
  }
  $("reset").onclick = () => { reset(); audience.focus(); };
  $("verify").onclick = verify;
  window.addEventListener("pageshow",reset);
  window.addEventListener("pagehide",reset);
  reset();
})();
