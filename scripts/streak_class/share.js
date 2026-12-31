(() => {
  "use strict";
  const node = id => document.getElementById(id);
  const input = node("candidate"), pick = node("pick"), panel = node("verdict");
  let revision = 0;
  function clear() {
    revision++;
    input.value = "";
    panel.hidden = true;
    delete panel.dataset.result;
    node("decision").textContent = node("reason").textContent = "";
  }
  function show(state, title, reason) {
    node("decision").textContent = title;
    node("reason").textContent = reason;
    panel.dataset.result = state;
    panel.hidden = false;
    if (state !== "reading") panel.scrollIntoView({block:"nearest"});
  }
  const block = reason => show("stop", "이 파일은 공유하지 마세요", reason);
  pick.hidden = false;
  pick.onclick = () => {
    clear();
    input.click();
  };
  input.onchange = async () => {
    const file = input.files[0];
    clear();
    if (!file) return;
    const check = revision;
    if (!window.crypto?.subtle) return block("Chrome에서 안내서를 다시 열어 파일을 확인하세요.");
    if (!file.size || file.size > 8 * 1024 * 1024)
      return block("학생용 ZIP과 크기가 다릅니다. 학생용 ZIP 받기로 새로 받은 파일만 전달하세요.");
    show("reading", "학생용 배포 파일을 확인 중입니다", "파일을 열거나 압축을 풀지 않습니다.");
    try {
      const bytes = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
      if (revision !== check) return;
      const hash = Array.from(new Uint8Array(bytes), b => b.toString(16).padStart(2,"0")).join("");
      if (hash === "@@INSTRUCTOR@@")
        return block("정답과 비공개 채점 자료가 포함된 교수자용 과제입니다. 학생용 ZIP 받기를 사용하세요.");
      if (hash === "@@STARTER@@")
        return show("partial", "IDE 시작 파일만 들어 있습니다", "브라우저 실습까지 배포하려면 학생용 ZIP 받기를 사용하세요.");
      if (hash !== "@@STUDENT@@")
        return block("이 수업의 학생용 ZIP과 내용이 다릅니다. 학생용 ZIP 받기로 새로 다운로드하세요.");
      show("ready", "학생용 ZIP과 일치합니다", "선택한 파일 그대로 전달하세요. 압축을 풀고 Chrome에서 HTML을 열면 됩니다.");
    } catch {
      if (revision === check) block("파일을 읽을 수 없습니다. 이 기기에 저장한 ZIP을 다시 선택하세요.");
    }
  };
  node("dismiss").onclick = () => { clear(); pick.focus(); };
  window.addEventListener("pagehide",clear);
})();
