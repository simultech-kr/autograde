"use strict";
(() => {
  const commands = @COMMANDS@;
  const $ = id => document.getElementById(id);
  const paths = {
    offline: ["choices", "intake", "install", "setup", "classroom"],
    regular: ["regular"],
    installed: ["choices", "setup", "classroom"]
  };
  const captions = {offline: "오프라인 설치", regular: "일반 설치·갱신", installed: "설치 후 수업 준비"};
  const labels = {choices: "설치판", intake: "자료 수령", install: "설치", setup: "서버 상태", classroom: "수업 준비"};
  const titles = {choices: "설치판과 서버를 선택하세요", intake: "두 서명을 확인하고 자료를 받으세요",
    install: "두 터미널에서 설치를 진행하세요", setup: "서버가 어떤 상태인가요?",
    classroom: "두 좌석에서 수업을 확인하세요", regular: "어떤 작업을 진행하시나요?"};
  const editions = {standard: "표준판", google: "Google 연동판"};
  const platforms = {mac: "Mac", ubuntu: "Ubuntu 24.04"};
  const selected = name => document.querySelector('input[name="' + name + '"]:checked')?.value;
  const reset = name => document.querySelectorAll('input[name="' + name + '"]').forEach(el => el.checked = false);
  let path = null, index = 0, revision = 0;

  function update() {
    const steps = paths[path], current = steps?.[index];
    const edition = selected("edition"), platform = selected("platform"), state = selected("restore");
    const profile = edition && platform ? edition + "-" + platform : null;
    const ready = profile && Object.hasOwn(commands, profile);
    revision++;
    $("command").textContent = "";
    $("copied").textContent = "";
    $("copy").disabled = true;
    $("openSite").removeAttribute("href");
    $("openSite").hidden = true;
    $("selection").textContent = ready ? editions[edition] + " · " + platforms[platform] : "";
    $("choiceHint").textContent = !edition ? "설치판을 선택하세요." :
      !platform ? "서버 운영체제를 선택하세요." : ready ? "두 항목을 선택했습니다." : "도우미 파일을 다시 확인하세요.";
    $("ubuntuHint").hidden = platform !== "ubuntu";
    $("normalGuide").hidden = state !== "normal";
    $("restoreGuide").hidden = state !== "restore";
    $("activeGuide").hidden = state !== "active";
    $("googleHint").hidden = edition !== "google";
    $("previous").hidden = index === 0;
    $("prepare").hidden = current !== "regular";
    $("next").hidden = !current || index + 1 >= steps.length || (current === "setup" && state === "restore");
    $("next").disabled = !ready || (current === "setup" && !["normal", "active"].includes(state));
    $("next").textContent = $("next").hidden ? "" : labels[steps[index + 1]] + " 단계로";
    if (!ready) return;
    if (current === "intake") {
      $("command").textContent = commands[profile];
      $("copy").disabled = false;
      const count = edition === "standard" ? 503 : 504;
      $("expected").textContent = editions[edition] + " 준비가 끝나면 파일 " + count +
        "개입니다. 준비 폴더에 Autograde-Institution-Python, Portal-Offline.pyz, portal-offline.html이 있는지 확인하세요.";
    }
    if (current === "install") {
      $("example").textContent = "config/deployment/institution-" + (platform === "mac" ? "macos" : "ubuntu") + ".example.json";
    }
    if (current === "classroom" && ["normal", "active"].includes(state)) {
      $("openSite").setAttribute("href", "prepare.html#site-" + profile);
      $("openSite").hidden = false;
    }
  }

  function show(moveFocus = true) {
    const steps = paths[path], current = steps?.[index];
    $("home").hidden = !!path;
    $("work").hidden = !path;
    for (const id of Object.keys(titles)) $(id).hidden = id !== current;
    $("heading").textContent = titles[current] || "";
    $("pathName").textContent = captions[path] || "";
    $("progress").replaceChildren();
    $("progress").hidden = !steps || steps.length === 1;
    if (!$("progress").hidden) {
      $("progress").dataset.count = (index + 1) + " / " + steps.length;
      steps.forEach((id, n) => {
        const item = document.createElement("li");
        item.textContent = (n + 1) + ". " + labels[id];
        if (n === index) item.setAttribute("aria-current", "step");
        $("progress").append(item);
      });
    }
    update();
    if (moveFocus) {
      $(path ? "heading" : "welcome").focus({preventScroll: true});
      window.scrollTo(0, 0);
    }
  }

  function start(value, moveFocus = true) {
    path = value;
    index = 0;
    for (const name of ["edition", "platform", "restore"]) reset(name);
    show(moveFocus);
  }
  document.querySelectorAll("[data-start]").forEach(button => {
    button.onclick = () => start(button.dataset.start);
  });
  $("backHome").onclick = () => start(null);
  $("choices").onchange = () => { reset("restore"); update(); };
  $("setup").onchange = update;
  $("previous").onclick = () => {
    if (index > 0) {
      if (paths[path][index] === "setup") reset("restore");
      index--;
      show();
    }
  };
  $("next").onclick = () => {
    if ($("next").disabled || $("next").hidden) return;
    index++;
    show();
  };
  $("copy").onclick = async () => {
    const current = revision, command = $("command"), text = command.textContent;
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
      if (current === revision) $("copied").textContent = "명령을 복사했습니다. 도우미 폴더의 Bash에 붙여넣으세요.";
    } catch {
      if (current !== revision) return;
      command.parentElement.focus();
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.selectAllChildren(command);
      $("copied").textContent = "선택한 명령을 Ctrl+C 또는 ⌘C로 직접 복사하세요.";
    }
  };
  start(null, false);
})();
