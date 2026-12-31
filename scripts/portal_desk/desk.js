(() => {
  "use strict";
  const commands = @COMMANDS@;
  const $ = (id) => document.getElementById(id);
  const editions = {standard: "표준판", google: "Google 연동판"};
  const platforms = {ubuntu: "Ubuntu 24.04", mac: "Mac"};
  const tasks = {
    new: {
      title: "신규 설치 자료 준비",
      notice: "처음 설치하는 시험 서버에 사용하세요. 기존 수업이 있는 폴더와 백업 경로는 사용하지 마세요.",
      requirement: "전달받은 ZIP 2개는 풀지 않고 서명·공개키와 함께 별도 폴더에 둡니다.",
      result: "준비 폴더 안의 Autograde-Institution-Python/START-HERE.md에서 설치 절차를 확인하세요.",
      next: "설치 자료 준비 후",
    },
    upgrade: {
      title: "갱신 자료 준비",
      notice: "abc69d6ee0b9 → e0d6c0c18db4 전용입니다. 현재 서버와 같은 판을 선택하세요. Git 파일럿에는 적용할 수 없습니다.",
      requirement: "설치판과 버전을 먼저 확인하세요. 갱신 전에 새 백업을 만들고 복원 연습을 마쳐야 합니다.",
      result: "준비 폴더의 갱신 안내에서 전환 계획을 먼저 확인하세요. 백업과 복원 연습이 실패하면 중단하세요.",
      next: "갱신 자료 준비 후",
    },
    help: {
      title: "중단된 신규 설치 대조",
      notice: "이 버전을 처음 설치하다 중단된 경우에만 사용하세요. 점검 중에는 설치 파일과 설정을 바꾸지 않습니다.",
      requirement: "처음 받은 원본과 설치 중인 폴더를 모두 보존하세요. 복원 또는 갱신 도중이라면 원래 절차로 돌아가세요.",
      result: "check_prerequisites일 때만 원인을 해결하고 원래 설정으로 preflight를 진행하세요. 그 밖의 결과는 아래 안내에서 점검 코드를 확인하세요.",
      next: "점검 코드 확인",
    },
    site: {
      title: "현장 점검 도구 대조",
      notice: "서버가 설치된 장비에서 진행하세요. 이 명령은 도구 파일을 확인합니다. 접속과 수업 준비는 다음 화면에서 점검합니다.",
      requirement: "점검은 시험 계정으로 진행합니다. 서버 기동과 관리자 등록이 끝난 뒤 접속을 확인하세요.",
      result: "도구 파일이 모두 일치하면 현장 점검을 엽니다. site 폴더에서 파일 일치, 내부·HTTPS 연결, 두 좌석 교대와 수업 준비를 순서대로 확인하세요.",
      next: "현장 점검 도구 2판",
    }
  };
  const buttons = [...document.querySelectorAll("[data-mode]")];
  const selected = (field) => document.querySelector('input[name="' + field + '"]:checked')?.value;
  let mode = "new";
  let revision = 0;
  function configure() {
    revision++;
    const key = selected("edition");
    const os = selected("platform");
    const ready = !!key && !!os;
    const job = tasks[mode];
    const receive = mode === "new" || mode === "upgrade";
    for (const button of buttons) {
      button.setAttribute("aria-pressed", String(button.dataset.mode === mode));
    }
    $("notice").textContent = job.notice;
    $("task").textContent = job.title;
    $("nextTitle").textContent = job.next;
    $("requirement").textContent = job.requirement;
    const needs = ["별도로 받은 도구 ZIP과 SHA256SUMS의 지문", "설치 전용 일반 계정과 Python 3.12"];
    if (receive) needs.push("별도로 확인한 발행자 공개키 지문", "준비 폴더로 쓸 새 경로와 OpenSSH");
    if (mode === "help") needs.push("원래 source 폴더와 설치 설정 파일의 절대 경로");
    if (mode === "site") needs.push("설치 경로, 관리자·담당 교수자 계정과 시험 좌석 두 대");
    $("needs").replaceChildren(...needs.map((text) => {
      const li = document.createElement("li");
      li.textContent = text;
      return li;
    }));
    $("manifest").hidden = !receive || !key;
    $("installer").textContent = key ? "Autograde-Portal-" + key + ".zip" : "";
    $("command").textContent = ready ? commands[[mode, key, os].join("-")] : "";
    $("selected").textContent = ready ? editions[key] + " · " + platforms[os] : "";
    $("copied").textContent = "";
    $("terminal").hidden = !ready;
    $("prompt").hidden = ready;
    $("prompt").textContent = (!key && !os ? "설치판과 서버 운영체제를" : key ? "서버 운영체제를" : "설치판을") + " 선택하면 명령이 표시됩니다.";
    $("hint").textContent = "첫 입력에는 따로 받은 SHA256SUMS 파일의 지문 64자리를 사용하세요. " +
      (receive ? "검증 후 물어보는 폴더 경로는 따옴표 없이 입력하세요." : "실제 점검 결과가 일치하는지 확인하세요.");
    let result = job.result;
    if (ready && mode === "new") {
      result = "신규 설치 자료 " + (key === "standard" ? "499" : "500") + "개를 확인하세요. " + result;
    }
    if (ready && mode === "upgrade") {
      const guide = os === "mac" ? "Mac.html" : "START.html";
      result = "파일 5개가 준비되면 Autograde-Portal-Maintenance-e0d6c0c18db4/" + guide +
        "에서 갱신 계획을 조회하세요. 수업을 중지한 뒤 새 백업과 복원 연습을 완료하세요.";
    }
    $("result").textContent = result;
    $("openSite").hidden = !ready || mode !== "site";
    if ($("openSite").hidden) $("openSite").removeAttribute("href");
    else $("openSite").setAttribute("href", "site/START.html?platform=" + os + "#" + key);
    $("continue").hidden = !ready || !receive;
    $("manual").hidden = mode !== "help";
  }
  function choose(next) {
    mode = next;
    $("manifest").open = false;
    configure();
  }
  function route() {
    const match = /^#site-(standard|google)(?:-(mac|ubuntu))?$/.exec(location.hash);
    if (match) document.querySelector('input[value="' + match[1] + '"]').checked = true;
    if (match?.[2]) document.querySelector('input[value="' + match[2] + '"]').checked = true;
    choose(match ? "site" : "new");
  }
  for (const tab of buttons) tab.onclick = () => choose(tab.dataset.mode);
  for (const radio of document.querySelectorAll("input")) radio.onchange = configure;
  $("continue").onclick = () => {
    choose("site");
    buttons.find((tab) => tab.dataset.mode === "site").focus();
  };
  $("copy").onclick = async () => {
    const value = $("command").textContent;
    const current = revision;
    if (!value) return;
    try {
      await navigator.clipboard.writeText(value);
      if (current === revision) $("copied").textContent = "명령을 복사했습니다. Bash에 붙여넣으세요.";
    } catch {
      if (current !== revision) return;
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.selectAllChildren($("command"));
      $("copied").textContent = "선택된 명령을 직접 복사하세요.";
    }
  };
  window.addEventListener("hashchange", route);
  window.addEventListener("pageshow", (e) => { if (e.persisted) configure(); });
  route();
})();
