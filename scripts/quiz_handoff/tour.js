'use strict';
const id = key => document.getElementById(key);
const controls = [...document.querySelectorAll('nav button')];
const pages = [...document.querySelectorAll('.tour')];
const modal = document.querySelector('dialog');
let current = 0;
function hideCode() {
  for (const detail of document.querySelectorAll('details')) {
    detail.open = false;
    detail.querySelector('.status').textContent = '';
  }
}
function show(index, follow = false) {
  if (index < 0 || index >= pages.length) return;
  hideCode();
  current = index;
  pages.forEach((section, i) => {
    section.hidden = i !== index;
    if (i === index) controls[i].setAttribute('aria-current', 'step');
    else controls[i].removeAttribute('aria-current');
  });
  id('progress').textContent = (index + 1)+' / '+pages.length+' · '+controls[index].textContent.slice(3);
  id('prev').disabled = index === 0;
  id('next').disabled = index === pages.length - 1;
  if (follow && document.querySelector('nav').getBoundingClientRect().top < 0) {
    document.querySelector('nav').scrollIntoView();
  }
}
for (const [i, button] of controls.entries()) button.onclick = () => show(i);
id('prev').onclick = () => show(current - 1, true);
id('next').onclick = () => show(current + 1, true);
window.addEventListener('keydown', e => {
  if (e.defaultPrevented || e.metaKey || e.ctrlKey || e.altKey || modal.open) return;
  if (e.key === 'Escape') hideCode();
  if (e.target.closest('textarea')) return;
  if (e.key === 'ArrowRight') show(current + 1, true);
  if (e.key === 'ArrowLeft') show(current - 1, true);
});
for (const img of document.querySelectorAll('figure img')) {
  const button = document.createElement('button');
  button.setAttribute('aria-label', '원본 크기로 보기 · '+img.alt);
  img.replaceWith(button);
  button.appendChild(img);
  const hint = document.createElement('small');
  hint.textContent = '원본 크기로 보기 ↗';
  hint.className = 'kicker';
  button.appendChild(hint);
  button.onclick = () => {
    const full = id('full').querySelector('img');
    full.src = img.src;
    full.alt = img.alt;
    id('image-title').textContent = img.closest('figure').querySelector('figcaption').textContent;
    modal.showModal();
    id('full').scrollTo(0, 0);
  };
}
id('close').onclick = () => modal.close();
for (const button of document.querySelectorAll('[data-copy]')) {
  button.hidden = false;
  button.onclick = async () => {
    const slot = id(button.dataset.copy);
    const detail = slot.closest('details');
    const statusLine = detail.querySelector('.status');
    try {
      await navigator.clipboard.writeText(slot.value);
      if (detail.open) statusLine.textContent = '함수 본문을 복사했습니다.';
    } catch {
      if (!detail.open) return;
      slot.focus();
      slot.select();
      statusLine.textContent = '선택한 코드를 Ctrl+C 또는 ⌘+C로 복사하세요.';
    }
  };
}
show(0);
document.querySelector('nav').hidden = false;
id('controls').hidden = false;
window.addEventListener('pageshow', hideCode);
window.addEventListener('pagehide', hideCode);
