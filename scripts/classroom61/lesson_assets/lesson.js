'use strict';
const byId = id => document.getElementById(id);
const tabs = Array.from(document.querySelectorAll("nav a"));
const articles = Array.from(document.querySelectorAll("article"));
const routes = articles.map(article => article.querySelector('.route'));
const labels = routes.map(route => route.textContent);
const method = byId('method'), portal = byId('portal'), ide = byId('ide');
const notice = byId('status'), instructions = byId('ide-instructions');
const buttons = document.querySelector('.buttons');
let applied = null, current;

function chooseRole(move=false) {
  const index = Math.max(0,tabs.findIndex(tab => tab.hash === location.hash));
  current = articles[index];
  tabs.forEach((tab,i) => {
    articles[i].hidden = i !== index;
    if (i === index) tab.setAttribute('aria-current','page');
    else tab.removeAttribute('aria-current');
  });
  const role = tabs[index].textContent;
  document.title = role + ' · 첫 수업 안내 · Autograde';
  byId('save').textContent = role + ' 안내 저장';
  current.querySelector('.banner').append(buttons);
  buttons.hidden = false;
  if (move) {
    if (applied) statusText(current.id === 'student'
      ? '분반 링크와 로그인 방식을 확인한 뒤 학생 안내를 저장하세요.'
      : '학생에게는 학생 탭에서 저장한 안내 파일만 전달하세요.');
    window.scrollTo(0,0);
    current.querySelector("h2").focus({preventScroll:true});
  }
}

function chooseMethod() {
  for (const entry of document.querySelectorAll('[data-mode]')) entry.hidden = entry.dataset.mode !== method.value;
  for (const label of document.querySelectorAll('.method-name')) label.textContent = method.selectedOptions[0].textContent;
}
function statusText(message,error=false) {
  notice.toggleAttribute('data-error',error);
  notice.textContent = message;
}
function reset() {
  applied = null;
  routes.forEach((route,i) => {route.textContent = labels[i];});
  instructions.hidden = true;
  instructions.querySelector('code').textContent = '';
  for (const input of [portal, ide]) input.removeAttribute('aria-invalid');
  statusText('학생에게는 학생 탭에서 저장한 안내 파일만 전달하세요.');
}
function invalid(input,message) {
  statusText(message,true);
  input.setAttribute('aria-invalid','true');
  input.focus();
  return false;
}

__CANONICAL__
function classroomOrigin(raw) {
  const origin = canonical(raw);
  if (!origin) return null;
  try {
    const url = new URL(origin);
    const name = url.hostname;
    if (url.origin!==origin || name==='localhost' || name.endsWith('.localhost')) return null;
    if (/^[0-9.]+$/.test(name) && /^(?:0|127)\./.test(name)) return null;
    return origin;
  } catch { return null; }
}

function configure() {
  reset();
  const raw = portal.value.trim();
  const invite = /^(https:\/\/[^/?#]+)(\/app\/student(?:\?course_key=[a-z0-9][a-z0-9_-]{0,95})?)$/.exec(raw);
  const web = classroomOrigin(invite ? invite[1] : raw);
  const api = classroomOrigin(ide.value.trim());
  if (!web) return invalid(portal,'학생 PC에서 접속할 HTTPS 기본 주소 또는 수업 초대 링크를 넣으세요. 예시·로컬 주소와 개인 코드는 사용할 수 없습니다.');
  if (ide.value.trim() && !api) return invalid(ide,'IDE에서 접속할 API의 HTTPS 기본 주소를 확인하세요. 브라우저 실습만 하면 비워 두세요.');
  if (api === web) return invalid(ide,'포털과 API의 호스트 또는 포트가 달라야 합니다.');
  portal.value = web + (invite ? invite[2] : '');
  ide.value = api || '';
  applied = [portal.value,ide.value];
  routes.forEach((route,i) => {
    const a = document.createElement('a');
    a.href = invite && articles[i].id==='student' ? portal.value : web+route.dataset.path;
    a.textContent = a.href;
    a.rel = 'noopener noreferrer';
    a.target = '_blank';
    route.replaceChildren(a);
  });
  instructions.hidden = !api;
  instructions.querySelector('code').textContent = api || '';
  statusText('주소를 적용했습니다. 학생 탭에서 링크와 로그인 방식을 확인하세요.');
  return true;
}

function ready() {
  if (applied && applied[0] === portal.value && applied[1] === ide.value) return true;
  if (configure()) statusText('주소를 적용했습니다. 링크를 확인한 뒤 다시 눌러 주세요.');
  return false;
}

function saveGuide() {
  if (!ready()) return;
  const doc = document.implementation.createHTMLDocument(document.title);
  doc.documentElement.lang = 'ko';
  const meta = document.querySelectorAll('head > meta,head > title,head > style');
  doc.head.replaceChildren(...Array.from(meta,element => element.cloneNode(true)));
  const policy = doc.head.querySelector('[http-equiv]');
  policy.content = policy.content.replace(/script-src [^;]+/,"script-src 'none'");
  // Build from the selected role, never from the entire worksheet.
  const header = document.querySelector('header').cloneNode(true);
  header.querySelector('.back-to-kit').remove();
  const main = doc.createElement('main');
  main.className = 'wrap';
  const part = current.cloneNode(true);
  for (const node of part.querySelectorAll('.buttons,[hidden]')) node.remove();
  for (const element of part.querySelectorAll('[data-mode],[data-path]')) {
    element.removeAttribute('data-mode');
    element.removeAttribute('data-path');
  }
  main.append(document.querySelector('h1').cloneNode(true),part);
  doc.body.append(header,main,document.querySelector('footer').cloneNode(true));
  const file = new Blob(['<!doctype html>\n',doc.documentElement.outerHTML],{type:'text/html;charset=utf-8'});
  const a = document.createElement('a');
  a.download = ['Autograde',current.id,method.value,byId('release').textContent].join('-') + '.html';
  a.href = URL.createObjectURL(file);
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href),30000);
  statusText('다운로드 폴더에서 '+a.download+' 파일을 확인하세요.');
}

const form = byId('config');
form.hidden = false;
method.disabled = method.options.length === 1;
form.addEventListener('submit',event => {event.preventDefault(); configure();});
method.addEventListener('change',() => {
  chooseMethod();
  statusText('안내의 로그인 방식이 바뀌었습니다. 서버 설정은 유지됩니다.');
});
for (const input of [portal,ide]) input.addEventListener('input', reset);
byId('save').addEventListener('click',saveGuide);
byId('print').addEventListener('click',() => { if (ready()) window.print(); });
window.addEventListener('hashchange',() => chooseRole(true));
function clear() {
  form.reset();
  chooseMethod();
  reset();
  chooseRole();
}
window.addEventListener('pagehide',clear);
window.addEventListener('pageshow',clear);
clear();
