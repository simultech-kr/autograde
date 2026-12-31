;(async () => {
  "use strict";
  const get = id => document.getElementById(id);
  const mode = get("mode"), edition = get("edition"), target = get("target");
  const signature = get("signature"), fingerprint = get("fingerprint");
  const button = get("verify"), reset = get("reset"), result = get("result");
  const roles = {
    update: ["서버 갱신", "Autograde-Portal-Update-R10.49.63.zip"],
    replacement: ["장비 교체", "Autograde-Replacement-R10.49.63.zip"],
    continuity: ["최종 백업 도구", "Autograde-Continuity-R10.49.63.zip"]
  };
  const tasks = {update: ["update"], replacement: ["update", "replacement", "previous"],
    continuity: ["update", "replacement", "continuity", "previous"]};
  const labels = {pending: "대기", missing: "선택 필요", checking: "확인 중", wrong: "이름 다름",
    size: "크기 다름", mismatch: "지문 다름", unreadable: "읽기 실패", match: "일치"};
  const chunkSize = 8 * 1024 * 1024;
  const namespace = "autograde-evaluation-v1@simultech-kr";
  const guides = {
    update: "갱신 ZIP을 설치 경로 밖에 풀고 START.html에서 대상 서버와 백업을 먼저 확인하세요.",
    replacement: "교체 ZIP의 START.html을 열고 중지한 원본과 백업을 대조하세요. 복원 검사가 끝날 때까지 원본을 보관하세요.",
    continuity: "반납 전 최종 백업 도구의 README.md를 따라 중지한 원본과 백업을 대조하고 기록을 발급하세요. CHECKLIST.html에서 반납 전후 항목을 확인하세요."
  };
  let items = [], generation = 0, signedOnly = false;

  async function hash(bytes) {
    const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
    return Array.from(digest, v => v.toString(16).padStart(2, "0")).join("");
  }

  async function catalog() {
    const encoded = get("manifest").textContent.trim();
    if (encoded.length > 65536) throw new Error();
    const bytes = Uint8Array.from(atob(encoded), c => c.charCodeAt(0));
    if (await hash(bytes) !== "__CATALOG_PIN__") throw new Error();
    const data = JSON.parse(new TextDecoder("utf-8", {fatal: true}).decode(bytes));
    const rows = new Map(data.artifacts.map(row => [row.name, row]));
    if (data.production_approved !== false || data.schema !== "autograde.delivery.v1" ||
        rows.size !== 15 || data.artifacts.length !== rows.size) throw new Error();
    for (const row of rows.values()) {
      if (row.audience !== "institution" || row.chunks.length !== Math.ceil(row.size / chunkSize)) throw new Error();
    }
    return {rows, bytes};
  }

  function show(state, title, text) {
    result.dataset.state = state;
    get("status").textContent = title;
    get("message").textContent = text;
    const actions = {
      idle: "파일을 모두 선택하고 확인 버튼을 누르세요. 서명 자료가 있다면 공개키 지문과 함께 확인하세요.",
      checking: "검사가 끝날 때까지 파일을 열거나 이동하지 마세요.",
      failed: "확인되지 않은 파일은 열지 마세요. 문제가 계속되면 발행자에게 원본과 서명 자료를 다시 요청하세요.",
      unavailable: "검증기 자체를 확인한 후 다시 시작하세요.",
      unsigned: "별도 대장에서 원본 지문을 확인할 때까지 압축을 풀지 마세요. 서명본을 받기로 했다면 발행자 서명을 확인하세요.",
      signed: guides[mode.value]
    };
    get("next-action").textContent = actions[state];
    button.disabled = state === "checking" || state === "unavailable";
  }

  function mark(item, state) {
    item.row.dataset.state = state;
    item.row.lastChild.textContent = labels[state];
    item.input.setAttribute("aria-invalid", String(!["pending", "checking", "match"].includes(state)));
  }

  function ready() {
    return mode.value === "update" || (edition.value && target.value);
  }

  function invalidate() {
    generation++;
    for (const item of items) mark(item, "pending");
    signedOnly ||= !!signature.files.length || !!fingerprint.value;
    get("signature-mode").textContent = signedOnly ? "서명 확인 필요" : "선택 사항";
    button.textContent = signedOnly ? "파일과 서명 확인" : "파일 확인";
    const selected = items.filter(i => i.input.files.length === 1).length;
    show("idle", ready() ? "ZIP 선택 " + selected + " / " + items.length : "원본 서버 선택 필요",
      !ready() ? "원본 서버의 계정 방식과 운영체제·CPU를 선택하세요." :
      selected < items.length ? "목록에 있는 ZIP을 선택하세요. 서로 다른 폴더에서도 선택할 수 있습니다." :
      signedOnly ? "서명 파일과 공개키 지문을 함께 확인합니다." : "서명을 받았다면 발행자 서명도 함께 확인하세요.");
  }

  function configure() {
    get("profile").hidden = mode.value === "update";
    const profile = edition.value + "-" + target.value;
    const fields = tasks[mode.value].map(key => {
      const old = key === "previous";
      const names = old ? (ready() ? ["Autograde-Classroom-R10.49.62-" + profile + ".zip",
        "Autograde-Compact-" + profile + ".zip"] : []) : [roles[key][1]];
      const existing = items.find(i => i.key === key && i.names.join() === names.join());
      if (existing) return existing;
      const title = old ? "기존 .62 설치본 한 개" : roles[key][0];
      const box = document.createElement("div"), label = document.createElement("label");
      const input = document.createElement("input"), hint = document.createElement("p");
      box.className = "archive";
      input.type = "file";
      input.id = "zip-" + key;
      input.disabled = !names.length;
      input.autocomplete = "off";
      input.accept = ".zip";
      label.htmlFor = input.id;
      label.textContent = title;
      hint.id = input.id + "-hint";
      hint.textContent = names.length ? names.join(" 또는 ") : "계정 방식과 장비를 선택하면 파일명이 표시됩니다.";
      input.setAttribute("aria-describedby", hint.id);
      const row = document.createElement("li"), name = document.createElement("a");
      name.href = names.length ? "#" + input.id : "#edition";
      name.textContent = title;
      row.append(name, document.createElement("b"));
      box.append(label, hint, input);
      return {key, names, input, row, box};
    });
    get("files").replaceChildren(...fields.map(i => i.box));
    get("rows").replaceChildren(...fields.map(i => i.row));
    items = fields;
    invalidate();
  }

  function clear() {
    mode.value = "update";
    edition.value = target.value = signature.value = fingerprint.value = "";
    signedOnly = false;
    items = [];
    configure();
  }

  async function compare(file, info, token) {
    if (file.size !== info.size) return "size";
    // The trusted manifest fixes both the exact length and ordered SHA-256
    // of each 8 MiB piece. No browser buffer for the full installer is needed.
    try {
      for (let i = 0; i < info.chunks.length; i++) {
        if (token !== generation) return "unreadable";
        const start = i * chunkSize;
        const part = await file.slice(start, start + chunkSize).arrayBuffer();
        if (part.byteLength !== Math.min(chunkSize, info.size - start)) return "unreadable";
        if (await hash(part) !== info.chunks[i]) return "mismatch";
      }
      return "match";
    } catch {
      return "unreadable";
    }
  }

  async function issuer(file, pin, bytes) {
    if (!file || !pin) return "서명 파일과 별도 경로로 받은 공개키 지문을 모두 입력하세요.";
    if (file.name !== "delivery.json.sig" || !file.size || file.size > 4096)
      return "발행자가 제공한 delivery.json.sig를 선택하세요.";
    try {
      const raw = await file.arrayBuffer();
      if (file.size !== raw.byteLength) throw new Error();
      const armor = new TextDecoder("utf-8", {fatal: true, ignoreBOM: true}).decode(raw);
      if (await verifyDeliverySignature(armor, bytes, pin, namespace) === true) return "";
    } catch (error) {
      if (error?.code === "unsupported") return "이 브라우저에서는 서명을 확인할 수 없습니다. 터미널 검증기를 사용하세요.";
      if (error?.code === "fingerprint") return "별도 경로로 받은 공개키 지문을 확인하세요.";
    }
    return "서명과 배포 목록 또는 발행자가 일치하지 않습니다. 파일을 열지 마세요.";
  }

  async function verify(source) {
    invalidate();
    if (!ready()) {
      (edition.value ? target : edition).focus();
      return;
    }
    const current = generation;
    const proof = signature.files[0], pin = fingerprint.value.trim();
    const entries = items.map(item => [item, item.input.files[0]]);
    let complete = true;
    show("checking", "파일 확인 중", "확인이 끝날 때까지 선택한 파일을 변경하지 마세요.");
    const position = result.getBoundingClientRect().top;
    if (position < 0 || position > innerHeight * .6) {
      result.focus({preventScroll: true});
      result.scrollIntoView({block: "start"});
    }
    for (const [item, file] of entries) {
      mark(item, "checking");
      const state = !file ? "missing" : !item.names.includes(file.name) ? "wrong" :
        await compare(file, source.rows.get(file.name), current);
      if (current !== generation) return;
      mark(item, state);
      if (state !== "match") complete = false;
    }
    if (!complete) {
      show("failed", "파일 확인 실패", "목록에서 문제가 표시된 ZIP만 다시 선택한 뒤 확인하세요.");
    } else if (!signedOnly) {
      show("unsigned", "파일 일치 · 서명 미확인", "선택한 ZIP이 목록과 일치합니다. 발행자는 확인되지 않았습니다.");
    } else {
      show("checking", "서명 확인 중", "배포 목록의 서명을 확인합니다.");
      const error = await issuer(proof, pin, source.bytes);
      if (current !== generation) return;
      if (error) show("failed", "서명 확인 실패", error);
      else show("signed", "파일·서명 일치", "선택한 ZIP과 배포 목록의 발행자 서명이 일치합니다. 내부 시험 전용입니다.");
    }
  }

  try {
    const source = await catalog();
    clear();
    reset.disabled = false;
    for (const control of [mode, edition, target]) control.addEventListener("change", configure);
    for (const control of [get("files"), signature, fingerprint]) {
      control.addEventListener("input", invalidate);
      control.addEventListener("change", invalidate);
    }
    reset.addEventListener("click", clear);
    button.addEventListener("click", () => verify(source));
    window.addEventListener("pagehide", clear);
    window.addEventListener("pageshow", e => { if (e.persisted) clear(); });
  } catch {
    show("unavailable", "검증기 사용 불가", "신뢰 경로로 새 검증기를 받거나 터미널 검증기를 사용하세요.");
  }
})();
