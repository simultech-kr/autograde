"use strict";
(() => {
  const byId = id => document.getElementById(id);
  const show = (id, value) => { byId(id).textContent = value; };
  const node = (parent, tag, value, cls) => {
    const element = document.createElement(tag);
    if (value !== null) element.textContent = value;
    if (cls) element.className = cls;
    parent.append(element);
    return element;
  };
  const link = (parent, filename, label, cls, context) => {
    if (!/^(?:index\.json|portal(?:\.cdx\.json|-notices\.txt)|grader-linux-(?:arm64|amd64)(?:\.cdx\.json|\.txt)|sources\/[a-f0-9]{64}\.txt)$/.test(filename)) {
      throw new Error("file");
    }
    const anchor = node(parent, "a", label, cls);
    anchor.href = filename;
    anchor.target = "_blank";
    anchor.rel = "noopener noreferrer";
    anchor.title = "새 탭에서 열기 · " + filename;
    anchor.setAttribute("aria-label", (context || parent.parentElement.querySelector("h2").textContent)
      + " · " + label + " · 새 탭에서 열기");
  };
  const digest = (parent, label, value) => {
    node(parent, "dt", label);
    node(parent, "dd", value);
  };
  const terms = {source:"원본", reference:"참조 문서", nested:"하위 폴더"};

  function renderFiles(info) {
    const {portal, grader} = info;
    show("portalStats", "Python " + portal.python + "개 · 웹 패키지 " + portal.npm + "개");
    show("graderTitle", "Python 채점기 · " + (grader.bom.includes("arm64") ? "ARM64" : "AMD64"));
    show("graderStats", "구성 요소 " + grader.totals.components + "개 · 고지 " + grader.totals.notices + "건");
    link(byId("portalFiles"), "portal-notices.txt", "고지 TXT");
    link(byId("portalFiles"), "portal.cdx.json", "명세 JSON");
    link(byId("graderFiles"), grader.notice, "고지 TXT");
    link(byId("graderFiles"), grader.bom, "명세 JSON");
    link(byId("indexFile"), "index.json", "검토 목록 JSON");
    for (const text of grader.caveats) node(byId("graderLimits"), "li", text);
    for (const [label, value] of [["포털 설치 ZIP",portal.installer_sha256],
      ["설치용 의존성",portal.kit_sha256], [grader.name,grader.sha256],
      [info.vips.target.package,info.vips.target.sha256], [info.env.name,info.env.sha256]]) {
      digest(byId("hashes"), label, value);
    }
  }

  function renderGaps(gaps) {
    show("pendingCount", "직접 고지 미확인 " + gaps.length + "개");
    for (const gap of gaps) {
      const detail = node(byId("gaps"), "details", null, "gap");
      const summary = node(detail, "summary", null);
      node(summary, "strong", gap.name);
      node(summary, "small", gap.version);
      node(detail, "b", gap.label);
      node(detail, "p", gap.explanation);
      node(detail, "p", "패키지 선언 · " + gap.declared);
      for (const source of gap.sources) {
        const links = node(detail, "div", null, "links");
        link(links, "sources/" + source.sha256 + ".txt", source.title, "reference", gap.name);
        node(detail, "code", source.url);
      }
      const group = gap.name === "@next/env" ? "env" : gap.name.startsWith("@img/sharp-libvips-") ? "vips" : null;
      if (group) {
        const button = node(detail, "button", group === "env" ? "내장 라이브러리 2개 보기" : "이미지 처리 자료 29개 보기");
        button.type = "button";
        button.dataset.filter = group;
        button.addEventListener("click", () => {
          byId("query").value = "";
          byId("group").value = group;
          byId("group").dispatchEvent(new Event("change"));
          byId("toSearch").click();
        });
      }
    }
    byId("pendingGo").addEventListener("click", () => {
      byId("pendingTitle").focus({preventScroll:true});
      byId("pending").scrollIntoView({block:"start"});
    });
    byId("toSearch").addEventListener("click", () => {
      byId("query").focus({preventScroll:true});
      byId("sourceTitle").scrollIntoView({block:"start"});
    });
  }

  function renderLibrary(item, group) {
    const detail = node(byId("libraries"), "details", null, "library");
    detail.dataset.group = group;
    const summary = node(detail, "summary", null);
    const label = node(summary, "span", null, "label");
    node(label, "strong", item.name);
    node(label, "small", item.version || "버전 미확인", item.version ? "" : "warning");
    node(summary, "span", group === "env" ? "환경 설정" : "이미지 처리", "area");
    const body = node(detail, "div", null, "body");
    node(body, "p", item.scope);
    const names = [item.name, item.version || "버전 미확인"];
    for (const source of item.sources) {
      const files = node(body, "div", null, "documents");
      for (const notice of source.notices) {
        const row = node(files, "div", null, "document");
        link(row, "sources/" + notice.sha256 + ".txt", notice.path, "notice", item.name);
        node(row, "small", terms[notice.kind] || "원본");
        names.push(notice.path);
      }
      const evidence = node(body, "details", null, "evidence");
      node(evidence, "summary", "출처와 원본 지문");
      const sources = node(evidence, "dl", null);
      digest(sources, "소스 위치", source.url);
      digest(sources, "원본 SHA-256", source.sha256);
      if (item.patch) {
        digest(sources, "패치 위치", item.patch.url);
        digest(sources, "패치 SHA-256", item.patch.sha256);
      }
    }
    return {detail, group, terms:names.join(" ").toLowerCase()};
  }

  function renderLibraryList(info) {
    const filter = byId("group");
    const query = byId("query");
    const rows = [];
    for (const group of ["env", "vips"]) {
      for (const item of info[group].libraries) rows.push(renderLibrary(item, group));
    }
    const {sources, references, texts} = info.totals;
    show("sourceStats", "라이브러리 " + sources + "개에서 찾은 자료 " + references +
      "건을 대조해 중복을 제외한 원문 " + texts + "개를 모았습니다.");
    function update() {
      const needle = query.value.trim().toLowerCase();
      let count = 0;
      for (const row of rows) {
        row.detail.hidden = (filter.value !== "all" && filter.value !== row.group) || !row.terms.includes(needle);
        if (!row.detail.hidden) count++;
      }
      show("found", count + "개 표시 · 전체 " + rows.length + "개");
      byId("empty").hidden = count !== 0;
    }
    query.addEventListener("input", update);
    filter.addEventListener("change", update);
    byId("reset").addEventListener("click", () => {
      query.value = "";
      filter.value = "all";
      update();
      query.focus();
    });
    update();
  }

  try {
    const bytes = Uint8Array.from(atob(byId("packet").content.textContent), c => c.charCodeAt(0));
    const info = JSON.parse(new TextDecoder("utf-8", {fatal:true}).decode(bytes));
    if (info.release !== info.portal.release || info.profile !== info.portal.edition + "-" + info.portal.target
        || info.vips.target.sha256 !== info.portal.vips.sha256) throw new Error("profile");
    show("profile", info.title);
    show("release", info.release);
    document.title = info.title + " · " + document.title;
    renderFiles(info);
    renderGaps(info.portal.missing_direct_notice);
    renderLibraryList(info);
    byId("load").hidden = true;
    byId("ready").hidden = false;
  } catch {
    show("load", "자료를 읽을 수 없습니다. 같은 설치판의 ZIP을 새 폴더에 다시 풀고 START.html을 여세요.");
  }
})();
