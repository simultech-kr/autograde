;(async () => {
  "use strict";
  const get = id => document.getElementById(id);
  const files = get("files"), signature = get("signature"), fingerprint = get("fingerprint");
  const button = get("verify"), result = get("result"), reset = get("reset");
  const names = [
    "START.html", "UPDATE.md", "REPLACEMENT.md", "SHA256SUMS",
    "Autograde-Portal-Update-R10.49.62.zip", "Autograde-Replacement-R10.49.62.zip"
  ];
  const chunkSize = 8 * 1024 * 1024;
  const namespace = "autograde-evaluation-v1@simultech-kr";
  const labels = {
    pending: "대기", checking: "확인 중", match: "일치", missing: "누락",
    duplicate: "중복", size: "크기 다름", mismatch: "지문 다름", unreadable: "읽기 실패"
  };
  const rows = new Map();
  let revision = 0, needsSignature = false;

  function show(state, title, message) {
    result.dataset.state = state;
    get("status").textContent = title;
    get("message").textContent = message;
    button.disabled = state === "checking" || state === "unavailable";
  }

  function loadManifest() {
    const base64 = get("manifest").textContent.trim();
    if (!base64 || base64.length > 65536) throw new Error();
    const raw = atob(base64);
    if (btoa(raw) !== base64) throw new Error();
    const bytes = Uint8Array.from(raw, c => c.charCodeAt(0));
    const text = new TextDecoder("utf-8", {fatal: true, ignoreBOM: true}).decode(bytes);
    const data = JSON.parse(text);
    const digest = value => typeof value === "string" && /^[a-f0-9]{64}$/.test(value);
    if (data.schema !== "autograde.delivery.v1" || data.production_approved !== false ||
        !Array.isArray(data.artifacts) || data.artifacts.length !== names.length) throw new Error();
    const records = new Map();
    for (const item of data.artifacts) {
      if (!names.includes(item.name) || records.has(item.name) ||
          item.release !== "R10.49.62" || item.audience !== "institution" ||
          !Number.isSafeInteger(item.size) || item.size < 1 || item.size > 32 * 1024 * 1024 ||
          !digest(item.sha256) || !Array.isArray(item.chunks) ||
          item.chunks.length !== Math.ceil(item.size / chunkSize) ||
          !item.chunks.every(digest)) throw new Error();
      records.set(item.name, item);
    }
    return {bytes, records};
  }

  function mark(name, state) {
    const row = rows.get(name);
    row.dataset.state = state;
    row.lastElementChild.textContent = labels[state];
  }

  function invalidate() {
    revision++;
    for (const name of names) mark(name, "pending");
    const count = files.files.length;
    needsSignature = needsSignature || signature.files.length > 0 || fingerprint.value.length > 0;
    get("count").textContent = count ? count + "개 선택" : "선택한 파일 없음";
    get("selected").textContent = signature.files.length ? "서명 파일 선택됨" : "선택 안 함";
    get("mode").textContent = needsSignature ? "두 항목 모두 필요" : "선택 사항";
    button.textContent = needsSignature ? "파일과 서명 확인" : "파일 확인";
    show("ready", "확인 전", needsSignature
      ? "배포 파일 6개와 서명 파일, 공개키 지문을 준비한 뒤 확인하세요. 파일만 확인하려면 초기화하세요."
      : "배포 파일 6개를 선택한 뒤 파일 확인을 누르세요. 서명이 없으면 발행자는 확인할 수 없습니다.");
  }

  function clear() {
    files.value = "";
    signature.value = "";
    fingerprint.value = "";
    needsSignature = false;
    invalidate();
    show("idle", "선택 대기", "배포 파일 6개를 선택하세요. 서명 없이 대조하면 파일 일치 여부만 표시합니다.");
  }

  async function sha256(bytes) {
    const hash = await crypto.subtle.digest("SHA-256", bytes);
    return Array.from(new Uint8Array(hash), b => b.toString(16).padStart(2, "0")).join("");
  }

  async function compare(file, item, token) {
    if (file.size !== item.size) return "size";
    try {
      // One bounded snapshot for both the complete SHA-256 and individual chunk hashes.
      const buffer = await file.arrayBuffer();
      if (revision !== token || buffer.byteLength !== item.size) return "unreadable";
      const hash = await sha256(buffer);
      if (hash !== item.sha256) return "mismatch";
      if (item.chunks.length === 1) return hash === item.chunks[0] ? "match" : "mismatch";
      for (let i = 0; i < item.chunks.length; i++) {
        if (revision !== token) return "unreadable";
        const offset = i * chunkSize;
        const part = new Uint8Array(buffer, offset, Math.min(chunkSize, item.size - offset));
        if (await sha256(part) !== item.chunks[i]) return "mismatch";
      }
      return "match";
    } catch {
      return "unreadable";
    }
  }

  async function checkIssuer(proof, pin, bytes, token) {
    if (!proof || !pin) return "서명 파일과 별도 경로로 받은 발행자 공개키 지문이 모두 필요합니다.";
    if (proof.name !== "delivery.json.sig" || !proof.size || proof.size > 4096)
      return "발행자에게 받은 원본 delivery.json.sig 파일을 선택하세요.";
    try {
      const raw = await proof.arrayBuffer();
      if (token !== revision || raw.byteLength !== proof.size) return "서명 파일을 다시 선택하세요.";
      const armor = new TextDecoder("utf-8", {fatal: true, ignoreBOM: true}).decode(raw);
      if (await verifyDeliverySignature(armor, bytes, pin, namespace) === true) return "";
    } catch (error) {
      if (error?.code === "unsupported") return "이 브라우저에서는 발행자 서명을 확인할 수 없습니다.";
      if (error?.code === "fingerprint") return "별도 경로로 받은 공개키 지문의 형식과 발행자를 다시 확인하세요.";
    }
    return "서명 파일과 이번 배포 목록의 발행자가 일치하는지 확인하세요.";
  }

  async function verify(manifest) {
    invalidate();
    const token = revision, selected = Array.from(files.files);
    const proof = signature.files.length === 1 ? signature.files[0] : null;
    const pin = fingerprint.value.trim();
    show("checking", "확인 중", "선택한 파일을 읽고 있습니다. 완료할 때까지 파일을 변경하지 마세요.");
    if (result.getBoundingClientRect().top > innerHeight * .6) result.focus();

    const extra = selected.some(file => !manifest.records.has(file.name));
    let complete = !extra && selected.length === names.length;
    for (const name of names) {
      const found = selected.filter(file => file.name === name);
      let state;
      if (!found.length) state = "missing";
      else if (found.length > 1) state = "duplicate";
      else {
        mark(name, "checking");
        state = await compare(found[0], manifest.records.get(name), token);
        if (revision !== token) return;
      }
      mark(name, state);
      if (state !== "match") complete = false;
    }
    if (!complete) {
      show("failed", "파일 확인 실패", extra
        ? "목록에 없는 파일이 있습니다. 배포 파일 6개만 다시 선택하세요. 서명 파일은 따로 선택하세요."
        : "파일을 열지 마세요. 아래 항목을 확인하고 원본 6개를 다시 선택하세요. 계속 다르면 담당자에게 문의하세요.");
      return;
    }
    if (!needsSignature) {
      show("unsigned", "파일 일치 · 서명 미확인", "발행자를 확인하지 못했습니다. 파일을 열기 전에 별도 신뢰 경로로 원본 지문을 대조하세요.");
      return;
    }
    show("checking", "서명 확인 중", "배포 목록의 서명과 발행자 공개키 지문을 확인합니다.");
    const error = await checkIssuer(proof, pin, manifest.bytes, token);
    if (revision !== token) return;
    if (error) show("failed", "서명 확인 실패", "파일을 열지 마세요. " + error);
    else show("signed", "파일·서명 일치", "선택한 6개 파일과 배포 목록의 발행자 서명을 확인했습니다. 내부 시험 전용입니다.");
  }

  try {
    if (!globalThis.crypto?.subtle?.digest) throw new Error();
    const manifest = loadManifest();
    const expected = "8b82f8f632452dfaddd364b5f4d159ab47c0ea9bb95d41ec1b82c9c7cd0c7db3";
    if (await sha256(manifest.bytes) !== expected) throw new Error();
    for (const name of names) {
      const row = document.createElement("li"), title = document.createElement("span");
      title.textContent = name;
      row.append(title, document.createElement("b"));
      rows.set(name, row);
      get("rows").append(row);
    }
    clear();
    reset.disabled = false;
    for (const picker of [files, signature]) {
      picker.addEventListener("input", invalidate);
      picker.addEventListener("change", invalidate);
    }
    fingerprint.addEventListener("input", invalidate);
    reset.addEventListener("click", clear);
    button.addEventListener("click", () => verify(manifest));
    window.addEventListener("pagehide", clear);
    window.addEventListener("pageshow", event => { if (event.persisted) clear(); });
  } catch {
    show("unavailable", "검증기 사용 불가", "파일을 열지 마세요. 검증기를 신뢰 경로로 다시 받거나 최신 브라우저에서 확인하세요.");
  }
})();
