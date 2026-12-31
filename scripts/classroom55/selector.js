'use strict';
const {products,supplements}=__DATA__;
const by=id=>document.getElementById(id);
const host=by('host'),edition=by('edition');
const nav=[...document.querySelectorAll('nav a')];
function activate(key,focus=false){
 const current=nav.find(a=>a.hash===key)||nav[0];
 for(const item of nav){
   by(item.hash.slice(1)).hidden=item!==current;
   if(item===current)item.setAttribute('aria-current','page');
   else item.removeAttribute('aria-current');
 }
 if(focus){
   const pane=by(current.hash.slice(1));
   pane.querySelector('h2').focus({preventScroll:true});
   (matchMedia('(max-width:880px)').matches&&current===nav[0]?by('choices'):pane).scrollIntoView({block:'start'});
 }
}
function node(tag,text){
 const e=document.createElement(tag);
 e.textContent=text;
 return e;
}
function file(row,title){
 const box=document.createElement('div');
 box.className='file';
 const line=node('h3',title);
 const link=node('a','ZIP 저장 · '+(row.size/1048576).toFixed(1)+' MiB');
 link.href=row.name;
 link.download=row.name;
 link.className='primary';
 link.setAttribute('aria-label',title+' ZIP 저장');
 const pin=document.createElement('details');
 pin.append(node('summary','SHA-256 확인'),node('code',row.pin));
 box.append(line,link,node('code',row.name),pin);
 return box;
}
function select(){
 const row=products.find(r=>r.host===host.value&&r.ed===edition.value);
 const target=by('chosen'),note=by('prompt');
 target.replaceChildren();
 target.hidden=!row;
 note.hidden=!!row;
 if(row)target.append(file(row,host.selectedOptions[0].textContent+' · '+edition.selectedOptions[0].textContent));
 else note.textContent=!host.value&&!edition.value?'서버 장비와 설치판을 선택하세요.':
      !host.value?'서버 장비를 선택하세요.':'설치판을 선택하세요.';
}
for(const control of [host,edition]) {
 control.disabled=control.options.length===1;
 control.addEventListener('change',select);
}
if(supplements.update){
 by('update-files').replaceChildren(file(supplements.update,'1. 갱신 프로그램 · 두 설치판 공통'),
                                   file(supplements.intake,'2. 수령 도구 · 점검 원본과 운영 도구 준비'));
}
for(const item of nav)item.addEventListener('click',event=>{
 if(event.altKey||event.ctrlKey||event.metaKey||event.shiftKey)return;
 event.preventDefault();
 if(item.hash!==location.hash)history.pushState(null,'',item.hash);
 activate(item.hash,true);
});
addEventListener('hashchange',()=>activate(location.hash,true));
addEventListener('popstate',()=>activate(location.hash,true));
addEventListener('pageshow',()=>{select();activate(location.hash);});
select();
activate(location.hash);
