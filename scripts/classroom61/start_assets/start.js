'use strict';
const by=id=>document.getElementById(id);
const steps=[...document.querySelectorAll('nav a')];
const copies=[...document.querySelectorAll('button[data-copy]')];
const labels={preflight:by('preflight').textContent,setup:by('setup').textContent};
const independent=by('proxy-info').textContent;
let revision=0,timer,selection;
function report(text){
  clearTimeout(timer);
  by('status').textContent=text;
  if(text) timer=setTimeout(()=>by('status').textContent='',5500);
}
function forget(){
  const current=window.getSelection();
  if(selection && current.rangeCount===1 && current.getRangeAt(0)===selection)current.removeAllRanges();
  selection=null;
  revision++;
  report('');
}
function controls(){
  forget();
  const verified=by('confirmed').checked;
  const proxy=by('proxy').checked;
  for(const id of ['missing','fresh']){
    if(!verified)by(id).checked=false;
    by(id).disabled=!verified;
  }
  const missing=by('missing').checked,launch=by('fresh').checked;
  if(!launch||proxy)by('proxy-start-confirm').checked=false;
  by('pin-info').textContent=verified?'명령을 한 번에 하나씩 확인하고 실행하세요.':'확인하면 명령이 표시됩니다.';
  by('grader-step').hidden=!missing;
  by('launch-steps').hidden=!launch;
  by('launch-hint').textContent=!verified?'먼저 ZIP 지문을 확인하세요.':
    (proxy?'기관의 기존 프록시 사용':'새 장비의 독립 프록시 사용')+' · 서버 설치에서 바꿀 수 있습니다.';
  by('independent').hidden=proxy;
  by('existing').hidden=!proxy;
  by('proxy-step').hidden=proxy||!by('proxy-start-confirm').checked;
  for(const [key,text] of Object.entries(labels))by(key).textContent=text+(proxy?' --existing-proxy':'');
  by('proxy-info').textContent=proxy?
    '설치 전 점검과 설치에 --existing-proxy를 적용합니다. 외부 포트와 인증서는 기관 담당자가 확인하세요.':independent;
  for(const button of copies){
    const id=button.dataset.copy;
    button.disabled=!verified||!!button.closest('[hidden]');
    by(id).parentElement.hidden=button.disabled;
  }
}
function navigate(focus){
  const current=steps.find(a=>a.hash===location.hash)||steps[0];
  for(const link of steps){
    const active=current===link;
    by(link.hash.slice(1)).hidden=!active;
    if(active)link.setAttribute('aria-current','step');
    else link.removeAttribute('aria-current');
  }
  for(const id of ['missing','fresh','proxy-start-confirm'])by(id).checked=false;
  controls();
  window.scrollTo(0,0);
  if(focus)by(current.hash.slice(1)+'-title').focus({preventScroll:true});
}
function reset(){
  by('confirmed').checked=by('proxy').checked=false;
  navigate(false);
}
for(const input of document.querySelectorAll('input'))input.addEventListener('change',controls);
for(const button of copies)button.addEventListener('click',async()=>{
  const code=by(button.dataset.copy);
  if(!by('confirmed').checked||button.disabled||code.closest('[hidden]'))return;
  forget();
  const token=revision;
  try{
    await navigator.clipboard.writeText(code.textContent);
    if(token===revision)report('명령을 복사했습니다. 터미널의 현재 폴더를 확인하세요.');
  }catch{
    if(token!==revision)return;
    const range=document.createRange(),current=window.getSelection();
    range.selectNodeContents(code);
    current.removeAllRanges();
    current.addRange(range);
    selection=current.getRangeAt(0);
    report('명령을 선택했습니다. Ctrl+C 또는 ⌘C로 복사하세요.');
  }
});
if('scrollRestoration' in history)history.scrollRestoration='manual';
for(const link of steps)link.addEventListener('click',event=>{
  if(location.hash!==link.hash||event.metaKey||event.ctrlKey||event.shiftKey||event.altKey)return;
  event.preventDefault();
  window.scrollTo(0,0);
  by(link.hash.slice(1)+'-title').focus({preventScroll:true});
});
window.addEventListener('hashchange',()=>navigate(true));
window.addEventListener('pageshow',reset);
window.addEventListener('pagehide',reset);
reset();
