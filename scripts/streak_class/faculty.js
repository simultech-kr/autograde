(() => {
  "use strict";
  const id = key => document.getElementById(key);
  const samples = JSON.parse(id("samples").textContent);
  id("samples").remove();
  const pages = [...document.querySelectorAll("article")];
  const tabs = [...document.querySelectorAll("nav button")];
  const example = id("example"), zoom = id("zoom");
  let page = 0, sequence = 0;
  function hide() {
    sequence++;
    id("code").value = "";
    id("copied").textContent = "";
    example.close();
  }
  function select(index,align=false) {
    if (index < 0 || index >= pages.length) return;
    hide();
    zoom.close();
    for (const details of document.querySelectorAll("details")) details.open = false;
    pages.forEach((article, i) => {
      article.hidden = index !== i;
      if (index === i) tabs[i].setAttribute("aria-current","step");
      else tabs[i].removeAttribute("aria-current");
    });
    page = index;
    id("prev").disabled = page === 0;
    id("progress").textContent = (page+1)+" / "+pages.length;
    id("next").textContent = page === pages.length-1 ? "처음으로 ↑" : "다음 →";
    if (align) {
      tabs[page].focus({preventScroll:true});
      const nav = document.querySelector("nav");
      if (page===0) window.scrollTo(0,0);
      else if (nav.getBoundingClientRect().top < 0) nav.scrollIntoView();
    }
  }
  id("prev").onclick = () => select(page-1,true);
  id("next").onclick = () => select((page+1)%pages.length,true);
  tabs.forEach((tab,i) => tab.onclick=()=>select(i));
  window.addEventListener("keydown",e=>{
    if (e.altKey || e.ctrlKey || e.metaKey || e.defaultPrevented || example.open || zoom.open) return;
    if (e.key==="ArrowLeft"||e.key==="ArrowRight") {
      e.preventDefault();
      select(page+(e.key==="ArrowLeft"?-1:1),true);
    }
  });
  for (const picture of document.querySelectorAll("figure img")) {
    const button = document.createElement("button");
    button.setAttribute("aria-label","확대 · "+picture.alt);
    picture.replaceWith(button);
    button.append(picture);
    button.onclick = () => {
      id("zoom-label").textContent = picture.alt;
      id("visual").replaceChildren(picture.cloneNode());
      zoom.showModal();
    };
  }
  id("close-zoom").onclick=()=>zoom.close();
  for (const action of document.querySelectorAll("[data-example]")) {
    action.hidden=false;
    action.onclick=()=>{
      hide();
      id("example-title").textContent = action.dataset.example === "attempt" ? "첫 풀이 · main.py" : "수정 코드 · main.py";
      id("code").value = samples[action.dataset.example];
      example.showModal();
    };
  }
  id("copy").onclick=async()=>{
    const stamp=++sequence;
    try {
      await navigator.clipboard.writeText(id("code").value);
      if (stamp===sequence) id("copied").textContent="복사했습니다.";
    } catch {
      if (stamp!==sequence || !example.open) return;
      id("code").select();
      id("copied").textContent="전체 선택했습니다. Ctrl+C 또는 ⌘+C로 복사하세요.";
    }
  };
  id("close-code").onclick=hide;
  example.oncancel=hide;
  document.addEventListener("visibilitychange",()=>{if (document.hidden) hide();});
  for (const event of ["pagehide","beforeprint","blur"]) window.addEventListener(event,hide);
  document.querySelector("nav").hidden = id("paging").hidden = false;
  select(0);
})();
