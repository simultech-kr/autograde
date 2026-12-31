'use strict';
const by=id=>document.getElementById(id);
const nav=Array.from(document.querySelectorAll('nav a'));
const copies=Array.from(document.querySelectorAll('[data-copy]'));
const standard={preflight:by('preflight').textContent,setup:by('setup').textContent};
const defaultHint=by('proxy-info').textContent;
let revision=0,timer,fallback;
function clearFallback(){
 if(!fallback)return;
 const selection=window.getSelection();
 // Leave unrelated user selections alone when the command or its context changes.
 if(selection.rangeCount===1&&selection.getRangeAt(0)===fallback)selection.removeAllRanges();
 fallback=null;
}
function message(text){
 clearTimeout(timer);
 by('status').textContent=text;
 if(text)timer=setTimeout(()=>by('status').textContent='',5000);
}
function current(){
 return nav.find(link=>link.hash===location.hash)||nav[0];
}
function controls(){
 revision++;
 clearFallback();
 message('');
 const verified=by('confirmed').checked;
 if(!verified)by('missing').checked=false;
 by('missing').disabled=!verified;
 by('grader-step').hidden=!by('missing').checked;
 const suffix=by('proxy').checked?' --existing-proxy':'';
 for(const [id,body] of Object.entries(standard))by(id).textContent=body+suffix;
 by('proxy-info').textContent=suffix?
  '점검과 설치에 --existing-proxy를 추가했습니다. 프록시 담당자가 외부 포트와 인증서를 따로 확인하세요.':defaultHint;
 for(const button of copies){
  const id=button.dataset.copy;
  button.disabled=!verified||(id==='grader'&&!by('missing').checked);
  by(id).parentElement.hidden=button.disabled;
 }
}
function navigate(){
 by('missing').checked=false;
 const selected=current();
 for(const link of nav){
  const active=link===selected;
  by(link.hash.slice(1)).hidden=!active;
  if(active)link.setAttribute('aria-current','page');
  else link.removeAttribute('aria-current');
 }
 controls();
}
function reset(){
 for(const id of ['confirmed','missing','proxy'])by(id).checked=false;
 navigate();
}
for(const id of ['confirmed','missing','proxy'])by(id).addEventListener('change',controls);
for(const button of copies)button.addEventListener('click',async()=>{
 const code=by(button.dataset.copy);
 if(button.disabled||code.closest('[hidden]')||!by('confirmed').checked)return;
 clearFallback();
 const token=++revision;
 try{
  await navigator.clipboard.writeText(code.textContent);
  if(token===revision)message('명령을 복사했습니다. 실행 위치를 확인한 후 터미널에 붙여 넣으세요.');
 }catch{
  if(token!==revision)return;
  const selection=window.getSelection(),range=document.createRange();
  range.selectNodeContents(code);
  selection.removeAllRanges();
  selection.addRange(range);
  fallback=selection.getRangeAt(0);
  message('명령을 선택했습니다. Ctrl+C 또는 ⌘C로 복사하세요.');
 }
});
window.addEventListener('hashchange',()=>{
 navigate();
 const panel=by(current().hash.slice(1));
 const locked=!by('confirmed').checked&&panel.querySelector('[data-copy]');
 const target=locked&&window.matchMedia('(max-width:880px)').matches?by('confirmed'):panel;
 target.scrollIntoView({block:'start'});
 (target===panel?panel.querySelector('h2'):target).focus({preventScroll:true});
});
window.addEventListener('pageshow',reset);
reset();
