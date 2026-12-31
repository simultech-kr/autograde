"use strict";
const links = [...document.querySelectorAll("nav a")];
const pages = [...document.querySelectorAll("article")];
function showStep(focus) {
  const index = Math.max(0, links.findIndex(link => link.hash === location.hash));
  pages.forEach((page, i) => {
    page.hidden = i !== index;
    if (i === index) links[i].setAttribute("aria-current", "step");
    else links[i].removeAttribute("aria-current");
  });
  document.title = links[index].textContent + " · 임시 채점 엔진 운영 · Autograde";
  if (focus) pages[index].querySelector("h2").focus({preventScroll:true});
  window.scrollTo(0,0);
}
window.addEventListener("hashchange", () => showStep(true));
showStep(false);
