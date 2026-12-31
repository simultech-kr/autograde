(() => {
  "use strict";
  const select = selector => document.querySelector(selector);
  const steps = [...document.querySelectorAll("#review article")];
  const links = [...document.querySelectorAll("#review nav a")];
  const devices = [...document.querySelectorAll(".toolbar button")];
  const phone = matchMedia("(max-width: 620px)");
  let override = null;
  function show() {
    const index = links.findIndex(a => a.hash === location.hash);
    const review = index !== -1;
    const returning = !select("#review").hidden && !review;
    select("#review").hidden = !review;
    select("#home").hidden = review;
    if (returning) select("#validation").focus({preventScroll:true});
    if (!review) return;
    steps.forEach((step,n) => {
      step.hidden = index !== n;
      if (index === n) links[n].setAttribute("aria-current","step");
      else links[n].removeAttribute("aria-current");
    });
    const device = override || (phone.matches ? "phone" : "pc");
    devices.forEach(b => b.setAttribute("aria-pressed",String(device === b.id)));
    document.querySelectorAll(".sample img").forEach(img => {
      img.hidden = img.dataset.device !== device || Number(img.dataset.step) !== index;
    });
    const previous = links[index-1], next = links[index+1];
    select("#back").href = previous?.hash || "#home";
    select("#back").textContent = previous ? "← 이전" : "처음으로";
    select("#next").href = next?.hash || "#home";
    select("#next").textContent = next ? "다음 단계 →" : "시연 첫 화면";
  }
  devices.forEach(b => b.addEventListener("click",()=>{override=b.id;show();}));
  phone.addEventListener("change",()=>{override=null;show();});
  window.addEventListener("hashchange",()=>{
    show();
    select("#review article:not([hidden]) h2")?.focus({preventScroll:true});
    window.scrollTo(0,0);
  });
  window.addEventListener("keydown",event=>{
    if (event.key === "Escape" && !select("#review").hidden) location.hash = "home";
  });
  show();
})();
