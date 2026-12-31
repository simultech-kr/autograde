  const health = (() => {
@HEALTH@
    return {parse, label, advice};
  })();
  const notChecked = "not_checked";
  const targets = {"ubuntu-amd64":"Ubuntu AMD64", "ubuntu-arm64":"Ubuntu ARM64", "macos-arm64":"Mac Apple Silicon"};
  const pkgFixes = {
    target:["운영체제 확인", "서버의 OS와 프로세서를 확인하세요. Ubuntu 24.04 또는 Apple Silicon Mac에서 실행합니다."],
    python:["Python 의존성 확인", "설치한 가상환경과 원본 wheel의 일치 여부를 확인하세요."],
    web:["웹 패키지 확인", "웹 의존성과 설치 자료를 확인하세요. 다른 빌드의 파일을 덮어쓰지 마세요."],
    size:["설치 목록 확인", "목록 외 항목이 많습니다. 이전 백업이나 다른 설치판의 파일이 섞였는지 확인하세요."],
    difference:["패키지 차이 발견", "‘결과 파일도 저장’을 선택해 다시 점검하세요. review.json에서 누락 또는 변경된 패키지를 확인하고 원본으로 복구하세요."]
  };
  let ticket = "", readId = 0;
  function issue() {
    ticket = Array.from(crypto.getRandomValues(new Uint8Array(16)), b => b.toString(16).padStart(2,"0")).join("");
    const live = scope === "live", save = $("keepFiles").checked;
    set("command", "python3.12 -ISB ./Inspect.pyz --expect " + edition +
      " --ticket " + ticket + (live ? " --online" : "") + (save ? " --save" : ""));
    set("copied","");
    set("scopeHint",live ? "서비스 기동 후 실행하세요. 파일이 일치하면 내부와 등록된 HTTPS 주소에 연결합니다." :
      "네트워크 연결 없이 설치 원본과 Python·웹 패키지를 대조합니다.");
    set("selected", names[edition] + " · " + (live ? "파일과 접속" : "파일만"));
    $("saveHint").hidden = !save;
  }
  function ensure(ok, reason) {
    if (!ok) throw new Error(reason || "형식이 맞지 않습니다. 이번 명령이 출력한 JSON 한 줄 또는 report.json을 사용하세요.");
  }
  function parse(raw) {
    let r;
    try { r = JSON.parse(raw); } catch { ensure(false); }
    const keys = "checked_at edition https installation internal notices ok optional packages portal present production_approved release rounds routes schema scope target ticket tools";
    ensure(r && JSON.stringify(r) === raw && Object.keys(r).join(" ") === keys && /^[\x20-\x7e]+$/.test(raw));
    ensure(r.schema === "autograde.inspection.v1" && r.release === version && r.production_approved === false);
    ensure(r.edition === edition, "설치판이 다릅니다. 시작 화면에서 선택한 판을 확인하세요.");
    ensure(r.scope === scope, "현재 선택한 점검 범위의 명령으로 다시 실행하세요.");
    ensure(r.ticket === ticket && ticket, "다른 점검의 결과입니다. 이 화면에서 복사한 명령으로 다시 실행하세요.");
    ensure(typeof r.checked_at === "string" && /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/.test(r.checked_at));
    const when = Date.parse(r.checked_at), age = Date.now() - when;
    ensure(Number.isFinite(when) && new Date(when).toISOString() === r.checked_at.replace("Z",".000Z"));
    ensure(age >= -60000 && age <= 900000, "결과가 15분을 지났거나 서버 시각이 다릅니다. 시계를 확인한 뒤 다시 실행하세요.");
    const installed = r.installation === "verified", matched = r.packages === "verified";
    ensure(typeof r.installation === "string" && (installed || Object.hasOwn(fixes,r.installation)));
    ensure(typeof r.packages === "string" && (installed ? (matched || Object.hasOwn(pkgFixes,r.packages)) : r.packages === notChecked));
    if (matched || r.packages === "difference") {
      ensure(typeof r.target === "string" && Object.hasOwn(targets,r.target));
      const os = new URLSearchParams(location.search).get("platform");
      if (os === "mac" || os === "ubuntu") ensure(r.target.startsWith(os), "서버 운영체제가 다릅니다. 시작 화면에서 장비를 다시 선택하세요.");
    } else ensure(r.target === null);
    if (matched) {
      const base = edition === "standard" ? 79 : 87;
      ensure(Number.isInteger(r.present) && r.present >= base && r.present <= base + 2 &&
             r.tools === 1 && r.optional === 32 + base - r.present && r.notices === 5);
    } else ensure([r.present,r.tools,r.optional,r.notices].every(x => x === null));
    if (r.routes === notChecked) {
      ensure(r.internal === null && r.https === null && JSON.stringify(r.rounds) === "{}");
      ensure(matched && scope === "live" ? ["address","timeout","error"].includes(r.portal) : r.portal === notChecked);
      ensure(r.ok === (matched && scope === "local"));
    } else {
      ensure(scope === "live" && matched && ["passed","failed"].includes(r.routes));
      ensure(["ok","unstable","internal","https"].includes(r.portal));
      health.parse(JSON.stringify({checked_at:r.checked_at,code:r.portal,edition,ok:r.portal === "ok",
        production_approved:false,release:version,rounds:r.rounds,schema:"autograde.portal-health.v1"}));
      for (const side of ["internal","https"]) {
        const list = r[side];
        ensure(Array.isArray(list) && list.every(x => typeof x === "string" && Object.hasOwn(checks,x)) &&
               list.join() === [...new Set(list)].sort().join());
        const stages = side === "internal" ? ["before","after"] : ["https"];
        for (const [route,key] of [["next","health"],["instructor_portal","instructor"],["student_portal","student"]]) {
          ensure(list.includes(route) === stages.some(step => r.rounds[step][key] !== "ok"));
        }
      }
      ensure(r.ok === (!r.internal.length && !r.https.length && r.portal === "ok") && r.ok === (r.routes === "passed"));
    }
    return r;
  }
  function inspect() {
    const raw = $("input").value.trim();
    resetInput();
    let row;
    try { row = parse(raw); }
    catch (error) {
      set("error", error.message && /[가-힣]/.test(error.message) ? error.message :
          "점검 결과를 읽지 못했습니다. 현재 화면에서 복사한 명령으로 다시 확인하세요.");
      $("input").focus();
      return;
    }
    result = row;
    const time = new Date(row.checked_at).toLocaleString("ko-KR", {hour12:false});
    set("observed", (targets[row.target] || names[edition]) + " · " + time + " 확인");
    if (row.installation !== "verified") {
      set("fileStatus","확인 필요","issue");
      show(...fixes[row.installation],"issue");
    } else {
      set("fileStatus","일치","good");
      if (row.packages !== "verified") {
        set("packageStatus","확인 필요","issue");
        show(...pkgFixes[row.packages],"issue");
      } else {
        set("packageStatus",row.present + "개 일치","good");
        set("inventory", "설치 도구 pip " + row.tools + "개 별도 · 미설치 허용 " + row.optional +
          "개 · 직접 고지 검토 " + row.notices + "개");
        if (scope === "local") {
          show("파일과 패키지가 일치합니다.", "접속은 아직 확인하지 않았습니다. 서버 기동 후 ‘파일과 접속’을 선택해 새 명령을 실행하세요.");
        } else if (row.routes === notChecked) {
          set("portalStatus","점검 중단","issue");
          const hint = row.portal === "address" ? "설치 설정의 포털과 API 주소를 확인하세요." :
            row.portal === "timeout" ? "90초 안에 끝나지 않았습니다. 서버 부하와 DNS 응답 시간을 확인하세요." :
            "포털과 API 서비스의 실행 상태와 설치 설정을 확인하세요.";
          show("접속 점검을 마치지 못했습니다.",hint,"issue");
        } else {
          const normal = row.portal === "ok";
          set("portalStatus",normal ? "정상" : "확인 필요", normal ? "good" : "issue");
          renderRoutes(row);
          if (!normal) {
            const details = make("div"); details.className = "issue";
            for (const [phase, title] of [["before","내부"],["https","HTTPS"],["after","내부 재확인"]]) {
              for (const [key, label] of [["health","상태"],["instructor","교수자"],["student","학생"]]) {
                const reason = row.rounds[phase][key];
                if (reason !== "ok") details.append(make("p", title+" · "+label+" · "+health.label(reason)));
              }
            }
            $("problems").prepend(details);
            show(...health.advice({code:row.portal,rounds:row.rounds}), "issue");
          }
        }
      }
    }
    $("result").focus();
  }
  $("refreshTicket").onclick = () => ask(configure, () => {});
  $("keepFiles").onchange = () => {
    if (result || $("input").value) ask(configure, () => { $("keepFiles").checked = !$("keepFiles").checked; });
    else configure();
  };
  $("reportFile").onchange = async event => {
    const file = event.target.files[0];
    if (!file) return;
    resetInput();
    const seq = readId;
    try {
      ensure(file.size > 0 && file.size <= 4096);
      const value = await file.text();
      if (seq !== readId) return;
      $("input").value = value;
      inspect();
    } catch {
      if (seq === readId) set("error","4KB 이내의 report.json을 선택하세요.");
    }
  };
