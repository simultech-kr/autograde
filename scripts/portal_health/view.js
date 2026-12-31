"use strict";
(() => {
  const $ = key => document.getElementById(key);
  const input = $("input"), file = $("file"), result = $("result");
  const phases = {before: "내부 연결", https: "HTTPS 연결", after: "내부 재확인"};
  const routes = {health: "Next.js 상태", instructor: "교수자 포털", student: "학생 포털"};
  const editions = {standard: "표준판", google: "Google 연동판"};
  const stopped = {
    installation: ["설치 파일을 확인하세요", "설치 계정으로 실행했는지, 설치 폴더와 설치판이 맞는지 확인하세요. 해당 판의 현장 점검에서 파일 대조부터 진행하세요."],
    changed: ["점검 도중 설치 상태가 바뀌었습니다", "설치·갱신·복구 작업이 끝났는지 확인한 뒤 같은 설치 경로에서 다시 점검하세요."],
    address: ["포털 주소를 확인하세요", "설치 프로필에 등록한 포털의 HTTPS 주소와 포트가 맞는지 확인하세요."],
    timeout: ["점검 제한 시간 90초를 넘겼습니다", "서버 부하와 도메인 이름 조회, HTTPS 연결 상태를 확인한 뒤 다시 점검하세요."],
    unsupported: ["설치본 지문을 확인하세요", "설치 도우미에서 버전을 대조하세요. 이 도구는 운영 이력판 3405e7cc80d5와 수업 준비 점검판 e0d6c0c18db4를 지원합니다."]
  };
  const labels = {
    ok: "정상", timeout: "시간 초과", connection: "연결 실패", tls: "TLS 확인 실패", size: "응답 길이 오류",
    content_type: "응답 형식 오류", health_response: "서비스 응답 불일치", title: "화면 제목 불일치",
    malformed_html: "HTML 형식 오류", unexpected_base: "기준 경로 오류", too_many_assets: "파일 수 초과",
    assets_mismatch: "파일 목록 불일치", invalid_path: "경로 오류", missing: "참조 누락", html: "HTML 응답",
    empty: "빈 응답", mismatch: "내용 불일치"
  };
  const limit = 4096;
  const direct = /^(?:ok|http_[1-5]\d\d|timeout|connection|tls|size|content_type|health_response|title|malformed_html|unexpected_base|too_many_assets|assets_mismatch)$/;
  const resource = /^(?:js|css)_(?:invalid_path|missing|http_[1-5]\d\d|timeout|connection|tls|size|content_type|html|empty|mismatch)$/;
  const require = value => { if (!value) throw Error(); };

  // CLI output is sorted, compact ASCII. Comparing against its exact representation
  // rejects duplicate names and hidden fields before any received data is displayed.
  function shape(obj, keys) {
    require(obj !== null && typeof obj === "object" && !Array.isArray(obj));
    const found = Object.keys(obj);
    require(found.length === keys.length && found.every((k, i) => k === keys[i]));
  }

  function parse(text) {
    require(typeof text === "string" && text.length <= limit);
    const line = text.replace(/\r?\n$/, "");
    require(/^[\x20-\x7e]+$/.test(line));
    const row = JSON.parse(line);
    shape(row, ["checked_at","code","edition","ok","production_approved","release","rounds","schema"]);
    require(JSON.stringify(row) === line && row.schema === "autograde.portal-health.v1");
    require(typeof row.checked_at === "string" && /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/.test(row.checked_at));
    require(new Date(row.checked_at).toISOString() === row.checked_at.replace("Z", ".000Z"));
    require(row.production_approved === false && typeof row.code === "string" && row.ok === (row.code === "ok"));
    if (Object.hasOwn(stopped, row.code)) {
      shape(row.rounds, []);
      require(row.edition === null && row.release === null);
      return row;
    }
    require(typeof row.edition === "string" && Object.hasOwn(editions, row.edition));
    require(["3405e7cc80d5", "e0d6c0c18db4"].includes(row.release));
    shape(row.rounds, ["after","before","https"]);
    for (const stage of Object.values(row.rounds)) {
      shape(stage, Object.keys(routes));
      for (const reason of Object.values(stage)) {
        require(typeof reason === "string" && (direct.test(reason) || resource.test(reason)));
      }
    }
    const {before, https, after} = row.rounds;
    const changed = Object.keys(routes).some(k => before[k] !== after[k]);
    const failed = stage => Object.values(stage).some(reason => reason !== "ok");
    const verdict = changed ? "unstable" : failed(before) ? "internal" : failed(https) ? "https" : "ok";
    require(row.code === verdict);
    return row;
  }

  function advice(row) {
    if (Object.hasOwn(stopped, row.code)) return stopped[row.code];
    const {before, https, after} = row.rounds;
    if (row.code === "ok") {
      return ["세 단계 모두 정상 응답", "이 기록에서는 두 포털과 Next.js 상태를 세 차례 모두 확인했습니다. 변경 사항이 있다면 새 결과를 분석하세요."];
    }
    if (row.code === "unstable") {
      if (Object.values(after).every(r => r === "ok")) {
        return ["내부 연결이 복구됐습니다", "처음과 마지막 응답이 달랐습니다. Next.js가 재시작됐는지 확인한 뒤 세 단계를 다시 점검하세요."];
      }
      return ["점검 중 내부 응답이 바뀌었습니다", "먼저 Next.js 실행 기록과 서버 부하를 확인하세요. 서비스가 안정된 뒤 HTTPS 경로를 다시 점검하세요."];
    }
    const local = row.code === "internal", stage = local ? before : https;
    const reasons = Object.values(stage);
    if (local && stage.health !== "ok") {
      return ["Next.js 실행 상태를 확인하세요", "먼저 서버 내부 18082 포트와 /app/healthz 응답, Next.js 시작 기록을 확인하세요."];
    }
    if (!local && reasons.includes("tls")) {
      return ["HTTPS 인증서를 확인하세요", "기관 포털 주소와 인증서 이름, 유효 기간, 인증서 체인을 대조하세요."];
    }
    if (reasons.some(r => r.endsWith("_mismatch"))) {
      return local
        ? ["설치한 웹 파일과 응답이 다릅니다", "실행 중인 Next.js가 현재 설치판의 빌드를 사용하고 있는지 확인하세요. 다른 판의 파일을 섞지 마세요."]
        : ["HTTPS에서 다른 웹 파일이 전달됩니다", "내부와 HTTPS의 빌드가 일치하도록 프록시의 전달 대상과 이전 캐시를 확인하세요."];
    }
    if (reasons.some(r => resource.test(r) || r === "too_many_assets")) {
      return local
        ? ["내부 정적 파일을 확인하세요", "해당 화면에서 불러오는 CSS와 JavaScript가 현재 설치판의 빌드에 포함됐는지 확인하세요."]
        : ["정적 파일 전달을 확인하세요", "Nginx가 /app/_next/static/ 경로를 유지하는지, 파일 형식과 캐시가 맞는지 확인하세요."];
    }
    return local
      ? ["내부 포털 화면을 확인하세요", "Next.js 상태는 정상이지만 화면을 확인할 수 없습니다. /app과 /app/student의 응답과 웹 빌드를 대조하세요."]
      : ["HTTPS 연결을 확인하세요", "내부 연결은 정상입니다. 포털 도메인과 포트, Nginx가 /app 경로를 18082 포트로 전달하는지 확인하세요."];
  }

  function label(reason) {
    const prefix = resource.test(reason) ? reason.slice(0, reason.indexOf("_")) : "";
    const code = prefix ? reason.slice(prefix.length + 1) : reason;
    const message = code.startsWith("http_") ? "HTTP " + code.slice(5) : labels[code];
    return prefix ? prefix.toUpperCase() + " · " + message : message;
  }

  function add(parent, tag, text, cls) {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    if (cls) node.className = cls;
    parent.append(node);
    return node;
  }

  function display(row) {
    const [title, hint] = advice(row);
    $("verdict").textContent = title;
    $("advice").textContent = hint;
    const stamp = row.checked_at.slice(0,-1).replace("T"," ") + " UTC";
    const version = row.edition ? editions[row.edition] + " · " + row.release : "경로 확인 전 중단";
    $("metadata").textContent = version + " · " + stamp;
    $("next").textContent = row.ok
      ? "다음 단계 · 해당 설치판의 설치 도우미에서 현장 점검을 열어 실제 좌석의 로그인과 과제 제출까지 확인하세요."
      : "조치 후 서버에서 명령을 다시 실행하고 새 결과를 확인하세요.";
    if (row.edition) {
      Object.keys(phases).forEach((phase, index) => {
        const data = row.rounds[phase];
        const group = add($("steps"), "div", "", "round");
        group.dataset.phase = phase;
        const head = add(group, "div", "", "round-title");
        add(head, "h3", (index + 1) + ". " + phases[phase]);
        const total = Object.values(data).filter(v => v === "ok").length;
        add(head, "span", total + " / 3 정상");
        const list = add(group, "ul");
        for (const route of Object.keys(routes)) {
          const reason = data[route];
          const entry = add(list, "li", "", "record");
          entry.dataset.route = route;
          entry.dataset.status = reason === "ok" ? "ok" : "fail";
          entry.dataset.reason = reason;
          add(entry, "span", routes[route]);
          add(entry, "strong", label(reason));
        }
      });
    }
    result.dataset.code = row.code;
    result.hidden = false;
    $("verdict").focus();
  }

  let revision = 0;
  function invalidate() {
    revision += 1;
    result.hidden = true;
    delete result.dataset.code;
    for (const name of ["metadata","verdict","advice","steps","next","status","error","copied"]) {
      $(name).replaceChildren();
    }
    input.removeAttribute("aria-invalid");
    file.value = "";
    return revision;
  }

  function clear() {
    invalidate();
    input.value = "";
    input.focus();
  }

  function reject(message) {
    clear();
    input.setAttribute("aria-invalid", "true");
    $("error").textContent = message;
  }

  function analyze(raw) {
    invalidate();
    input.value = "";
    try {
      display(parse(raw));
    } catch {
      reject("결과를 읽을 수 없습니다. 진단 명령이 출력한 JSON 한 줄을 편집 없이 다시 넣어 주세요.");
    }
  }

  input.addEventListener("input", invalidate);
  input.addEventListener("keydown", event => {
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      analyze(input.value);
    }
  });
  $("analyze").addEventListener("click", () => analyze(input.value));
  $("clear").addEventListener("click", clear);
  $("again").addEventListener("click", clear);
  $("open").addEventListener("click", () => {
    invalidate();
    file.click();
  });
  file.addEventListener("change", async () => {
    const picked = file.files[0];
    const ticket = invalidate();
    input.value = "";
    if (!picked || !/\.json$/i.test(picked.name) || !picked.size || picked.size > limit) {
      reject("진단 결과가 담긴 4KB 이하의 JSON 파일을 선택하세요.");
      return;
    }
    $("status").textContent = "파일을 확인하고 있습니다.";
    try {
      const raw = await picked.text();
      if (ticket === revision) analyze(raw);
    } catch {
      if (ticket === revision) reject("파일을 읽지 못했습니다. 다시 선택하거나 결과 한 줄을 붙여넣으세요.");
    }
  });
  $("copy").addEventListener("click", async () => {
    const ticket = invalidate();
    const command = $("command");
    try {
      await navigator.clipboard.writeText(command.textContent);
      if (ticket === revision) $("copied").textContent = "명령을 복사했습니다.";
    } catch {
      if (ticket !== revision) return;
      command.focus();
      const range = document.createRange();
      range.selectNodeContents(command);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      $("copied").textContent = "선택한 명령을 Ctrl+C 또는 ⌘C로 복사하세요.";
    }
  });
  window.addEventListener("pagehide", () => { invalidate(); input.value = ""; });
})();
