(() => {
  "use strict";
  const data = @DATA@;
  const el = id => document.getElementById(id);
  const node = (tag, text) => {
    const n = document.createElement(tag);
    if (text !== undefined) n.textContent = text;
    return n;
  };
  const original = name => data.docs.files[name].map(i => data.docs.lines[i]).join("\n");
  const save = name => {
    const blob = new Blob([original(name)], {type:name.endsWith(".json") ? "application/json" : "text/plain;charset=utf-8"});
    const link = node("a");
    link.download = name;
    link.href = URL.createObjectURL(blob);
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 10000);
    el("tip").textContent = "브라우저의 다운로드에서 " + name + " 파일을 확인하세요.";
  };
  function downloadButton(label, name) {
    const button = node("button", label);
    button.type = "button";
    button.addEventListener("click", () => save(name));
    return button;
  }
  function issue(row) {
    const block = node("details");
    block.className = "issue";
    block.open = row.kind === "unconfirmed";
    const heading = node("summary"), badge = node("span", row.label);
    if (block.open) badge.className = "ask";
    heading.append(node("strong",row.name), node("small",row.version + " · " + row.declared), badge);
    block.append(heading, node("p",row.explanation));
    if (!row.sources.length) {
      block.append(downloadButton("영문 원문 요청서 받기 · TXT","request-client-only.txt"),
        node("p","발송 전 내용을 검토하세요. 이 버튼은 요청서 파일만 저장합니다."));
    }
    for (const source of row.sources) {
      const name = source.sha256 + ".txt";
      const text = node("details");
      const preview = node("pre", original(name));
      preview.setAttribute("aria-label",source.title + " 원문");
      preview.tabIndex = 0;
      text.append(node("summary",source.title), node("code",source.url), preview,
        downloadButton("원문 파일 받기",name));
      block.append(text);
    }
    return block;
  }
  const key = () => el("edition").value + "-" + el("target").value;
  function change() {
    const profile = data.profiles[key()];
    el("result").hidden = el("txt").disabled = el("cdx").disabled = !profile;
    el("review").replaceChildren();
    el("digests").replaceChildren();
    el("tip").textContent = "두 항목을 선택하면 해당 환경의 자료만 받을 수 있습니다.";
    el("choice").textContent = el("totals").textContent = "";
    if (!profile) return;
    el("choice").textContent = profile.title;
    el("tip").textContent = profile.title + "의 검토 자료가 준비되었습니다.";
    el("totals").textContent = "Python " + profile.python + "개　·　웹 " + profile.npm +
      "개　·　중복을 제외한 원문 " + profile.text_count + "개";
    el("review").append(...profile.review.map(issue));
    const hashes = [["설치 ZIP",profile.installer],["고지 검토본",profile.report_sha256],["명세",profile.bom_sha256]];
    hashes.forEach(([label, hash]) => el("digests").append(node("dt",label),node("dd",hash)));
  }
  el("release").textContent = data.release;
  for (const id of ["edition","target"]) {
    const list = id === "edition" ? data.editions : data.targets;
    for (const [k, label] of Object.entries(list)) el(id).add(new Option(label,k));
    el(id).addEventListener("change",change);
  }
  el("txt").addEventListener("click",() => save(key() + ".txt"));
  el("cdx").addEventListener("click",() => save(key() + ".cdx.json"));
  change();
})();
