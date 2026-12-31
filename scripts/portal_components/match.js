(() => {
  "use strict";
  const data = @DATA@;
  const el = id => document.getElementById(id);
  const ids = ["installer", "report", "bom"];
  const key = () => el("edition").value + "-" + el("target").value;
  const selected = new Map();
  const references = [];
  for (const [edition, name] of Object.entries(data.editions)) {
    for (const [target, system] of Object.entries(data.targets)) {
      const profile = data.profiles[edition + "-" + target];
      for (const id of ids) {
        const label = name + " · " + (id === "installer" ? "기종 공통" : system);
        references.push({id, label, ...profile.files[id]});
      }
    }
  }

  function save(name, text, type) {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([text], {type}));
    link.download = name;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 10000);
  }

  function current(id) {
    const check = selected.get(id);
    return check && check.key === key() && check.file === el(id).files[0] ? check : null;
  }

  function update() {
    const checks = ids.map(current).filter(Boolean);
    const count = checks.filter(c => c.state === "match").length;
    const errors = checks.filter(c => c.state === "error");
    const status = el("status");
    el("count").textContent = count;
    [...el("progress").children].forEach((bar, i) => bar.classList.toggle("done", i < count));
    el("save").disabled = count !== ids.length;
    status.dataset.state = "";
    if (!data.profiles[key()]) {
      status.textContent = "설치판과 서버 환경을 선택하세요.";
    } else if (errors.length) {
      status.textContent = errors.map(c => c.message).join(" ");
      status.dataset.state = "error";
    } else if (checks.some(c => c.state === "pending")) {
      status.textContent = "파일을 대조하고 있습니다.";
    } else if (count === ids.length) {
      status.textContent = "파일 3개 일치 · 출하 보류";
      status.dataset.state = "match";
    } else {
      status.textContent = count + "개 일치 · 남은 파일 " + (ids.length - count) + "개를 선택하세요.";
    }
  }

  function reset() {
    const profile = data.profiles[key()];
    selected.clear();
    el("more").hidden = !profile;
    el("more").open = false;
    el("digests").replaceChildren();
    el("saved").textContent = "";
    for (const id of ids) {
      const input = el(id);
      const spec = profile?.files[id];
      input.value = "";
      input.disabled = !spec;
      input.previousElementSibling.textContent = "파일 선택";
      el(id + "-state").textContent = "";
      el(id + "-name").textContent = spec?.name || "";
      if (spec) {
        const title = document.createElement("dt");
        const hash = document.createElement("dd");
        title.textContent = spec.name + " · " + spec.bytes.toLocaleString("ko-KR") + "바이트";
        hash.textContent = spec.sha256;
        el("digests").append(title, hash);
      }
    }
    update();
  }

  async function compare(id) {
    const input = el(id);
    const file = input.files[0];
    const spec = data.profiles[key()]?.files[id];
    const result = el(id + "-state");
    el("saved").textContent = "";
    selected.delete(id);
    if (!file || !spec) {
      result.textContent = "";
      input.previousElementSibling.textContent = "파일 선택";
      update();
      return;
    }
    const check = {key:key(), file};
    selected.set(id, check);
    input.previousElementSibling.textContent = "다시 선택";
    function show(state, message) {
      // A different file or profile may have been selected while the digest was pending.
      if (current(id) !== check) return;
      check.state = state;
      check.message = el(id + "-title").textContent + " · " + message;
      result.dataset.state = state;
      result.textContent = message;
      update();
    }

    show("pending", "대조 중…");
    // Never load a file larger than a known reference into memory.
    const candidates = references.filter(ref => ref.bytes === file.size);
    if (!candidates.length) {
      show("error", "크기 불일치 · 원본 파일을 다시 선택하세요.");
      return;
    }
    if (!globalThis.crypto?.subtle) {
      show("error", "SHA-256을 사용할 수 없습니다. 최신 브라우저에서 이 화면을 다시 여세요.");
      return;
    }
    try {
      const bytes = await file.arrayBuffer();
      if (current(id) !== check) return;
      const digest = await crypto.subtle.digest("SHA-256", bytes);
      const hex = Array.from(new Uint8Array(digest), n => n.toString(16).padStart(2, "0")).join("");
      if (bytes.byteLength === spec.bytes && hex === spec.sha256) {
        show("match", "크기와 SHA-256 일치");
        return;
      }
      const other = candidates.find(ref => ref.sha256 === hex);
      if (other) {
        const kind = other.id === id ? "" : " · " + el(other.id + "-title").textContent;
        show("error", "불일치 · " + other.label + kind + " 파일입니다. 선택한 대상의 파일로 교체하세요.");
      } else {
        show("error", "내용 불일치 · 같은 배포 버전의 원본 파일을 다시 선택하세요.");
      }
    } catch {
      show("error", "대조 실패 · 파일을 읽을 수 있는지 확인하고 다시 선택하세요.");
    }
  }

  el("release").textContent = data.release;
  for (const id of ["handout", "supplier"]) {
    if (/^[a-z0-9_.-]+\.html$/i.test(data[id])) el(id).href = data[id];
  }
  for (const id of ["edition", "target"]) {
    const options = id === "edition" ? data.editions : data.targets;
    for (const [value, label] of Object.entries(options)) el(id).add(new Option(label, value));
    el(id).value = "";
    el(id).addEventListener("change", reset);
  }
  for (const id of ids) el(id).addEventListener("change", () => compare(id));
  el("save").addEventListener("click", () => {
    update();
    if (el("save").disabled) return;
    save("Autograde-match-" + data.release + "-" + key() + ".json", data.profiles[key()].record, "application/json");
    el("saved").textContent = "브라우저의 다운로드에서 대조 기록을 확인하세요.";
  });
  el("request").disabled = false;
  el("request").addEventListener("click", () => {
    save("request-markers-" + data.release + ".txt", data.request, "text/plain;charset=utf-8");
    el("requested").textContent = "다운로드에서 초안을 확인하세요. 문의는 발송되지 않았습니다.";
  });
  reset();
})();
