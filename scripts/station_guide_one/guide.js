'use strict';
const profiles=__PROFILES__;
const by=id=>document.getElementById(id);
const links=Array.from(document.querySelectorAll('nav a'));
const ids=['edition','cpu','run'];
let timer,revision=0;
function step(){
 return links.find(link=>link.hash===location.hash)?.hash.slice(1)||'verify';
}
function update(){
 revision++;
 clearTimeout(timer);
 by('status').textContent='';
 const stage=step();
 const profile=profiles[by('edition').value+'/'+by('cpu').value];
 const run=profile?.runs[by('run').value];
 const install=stage==='rehearse'&&by('install').checked;
 by('copy').disabled=true;
 by('code').textContent='';
 if(!run)return;
 for(const link of links){
  const id=link.hash.slice(1);
  by(id).hidden=id!==stage;
  if(id===stage)link.setAttribute('aria-current','page');
  else link.removeAttribute('aria-current');
 }
 by('file').textContent=profile.file;
 by('size').textContent=(profile.size/1048576).toFixed(1)+' MiB';
 by('pin').textContent=profile.sha256;
 by('path').textContent=by('result-path').textContent=run.path;
 by('command').hidden=stage==='result';
 by('verified').hidden=stage!=='verify';
 by('checked').hidden=stage!=='preflight';
 by('finished').hidden=stage!=='rehearse';
 if(stage!=='result'){
  by('code').textContent=stage==='rehearse'?run[install?'install':'rehearse']:profile[stage];
  by('copy').disabled=false;
  by('copy').setAttribute('aria-label',by(stage).querySelector('h2').textContent+' 명령 복사');
 }
}
// Read only end-user-selected bytes. Keep results scoped to this tab and profile.
async function fingerprint(bytes){
 const hash=await crypto.subtle.digest('SHA-256',bytes);
 return Array.from(new Uint8Array(hash),n=>n.toString(16).padStart(2,'0')).join('');
}
async function matchReport(file,profile){
 if(file.name!=='rehearsal.json'||file.size<1||file.size>65536)
  return ['fail','결과 폴더의 원본 rehearsal.json을 선택하세요.'];
 const text=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(await file.arrayBuffer());
 // Do not discard duplicate keys, extra fields or numeric type changes by parsing and reserializing JSON.
 const time=/^  "elapsed_seconds": ((?:0|[1-9]\d{0,6})(?:\.\d)?),$/m;
 const seconds=Number(text.match(time)?.[1]);
 const invalid=['fail','결과가 일치하지 않습니다. 설치판과 CPU, 원본 파일을 확인하세요.'];
 if(!Number.isFinite(seconds)||seconds<=0)return invalid;
 const normalized=text.replace(time,'  "elapsed_seconds": 0,');
 if(await fingerprint(new TextEncoder().encode(normalized))!==profile.expected)return invalid;
 return ['pass','기준 결과 일치 · 이전 최고 100점 · 최신 60점 · 수업 1개 복원 · 정상 종료 2회'];
}
async function matchKit(file,profile){
 if(file.name!==profile.file)return ['fail','파일명이 다릅니다. 설치판과 CPU에 맞는 원본을 선택하세요.'];
 if(file.size!==profile.size)return ['fail','파일 크기가 다릅니다. 복사가 끝났는지 확인하고 원본을 다시 받으세요.'];
 if(await fingerprint(await file.arrayBuffer())!==profile.sha256)
  return ['fail','지문이 다릅니다. 이 파일을 실행하지 말고 원본을 다시 받으세요.'];
 return ['pass','파일명과 SHA-256 일치 · 실행할 장비에서도 아래 명령으로 확인하세요.'];
}
for(const [key,check] of [['kit',matchKit],['report',matchReport]]){
 const input=by(key+'-file'),note=by(key+'-status'),button=by(key+'-open');
 button.addEventListener('click',()=>{
  note.textContent='';
  delete note.dataset.state;
  input.click();
 });
 input.addEventListener('change',async()=>{
  const file=input.files[0], version=revision;
  input.value='';
  if(!file)return;
  const profile=profiles[by('edition').value+'/'+by('cpu').value];
  button.disabled=true;
  note.dataset.state='checking';
  note.textContent='이 기기에서 파일을 확인하고 있습니다.';
  try{
   const [state,text]=await check(file,profile);
   if(version!==revision)return;
   note.dataset.state=state;
   note.textContent=text;
  }catch{
   if(version!==revision)return;
   note.dataset.state='fail';
   note.textContent='파일을 읽거나 지문을 확인하지 못했습니다. 원본과 브라우저의 로컬 파일 접근을 확인하세요.';
  }finally{button.disabled=false}
 });
}

function reset(){
 for(const key of ['report','kit']){
  by(key+'-file').value='';
  by(key+'-status').textContent='';
  delete by(key+'-status').dataset.state;
 }
 by('install').checked=false;
 update();
}
for(const id of ids)by(id).addEventListener('change',reset);
by('install').addEventListener('change',update);
by('open-pin').addEventListener('click',()=>{
 by('fingerprint').open=true;
 by('fingerprint').querySelector('summary').focus();
 by('fingerprint').scrollIntoView({block:'nearest'});
});
function announce(text){
 clearTimeout(timer);
 by('status').textContent=text;
 timer=setTimeout(()=>by('status').textContent='',4000);
}
by('copy').addEventListener('click',async()=>{
 const code=by('code');
 const last=revision;
 if(!code.textContent)return;
 try{
  await navigator.clipboard.writeText(code.textContent);
  if(revision===last)announce('명령을 복사했습니다. 터미널에서 확인한 뒤 실행하세요.');
  else announce('선택이 바뀌었습니다. 새 명령을 다시 복사하세요.');
 }catch{
  if(revision!==last)return;
  const range=document.createRange();
  range.selectNodeContents(code);
  const selection=window.getSelection();
  selection.removeAllRanges();
  selection.addRange(range);
  announce('명령이 선택됐습니다. Ctrl+C 또는 ⌘C로 복사하세요.');
 }
});
function navigate(){
 reset();
 // Preserve the selected file and the navigation bar on compact screens.
 by(step()).scrollIntoView({block:'start'});
}
window.addEventListener('hashchange',navigate);
window.addEventListener('pageshow',reset);
reset();
