'use strict';
const cfg=__CONFIG__;
const $=id=>document.getElementById(id);
const checks=Object.keys(cfg.labels);
const fields=['schema','release','visit','room_size','seat','target','run','checked_at','checks','passed','production_approved'];
const stages=['prepare','seats','compare'];
const states={ok:'정상',attention:'확인 필요',missing:'미수집'};
const icons={ok:'✓',attention:'!',missing:'–'};
const clock=()=>Math.floor(Date.now()/1000);
const kst=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Seoul',dateStyle:'short',timeStyle:'medium'});
const stamp=t=>kst.format(t*1000)+' KST';
const hex=buf=>Array.from(new Uint8Array(buf),b=>b.toString(16).padStart(2,'0')).join('');
const identifier=s=>typeof s==='string'&&s.length===32&&/^[0-9a-f]+$/.test(s);
const own=(o,k)=>Object.prototype.hasOwnProperty.call(o,k);
const num=n=>String(n).padStart(2,'0');
function item(tag,text,cls){
 const el=document.createElement(tag);
 if(text!==undefined)el.textContent=text;
 if(cls)el.className=cls;
 return el;
}
function note(id,text,state=''){
 const el=$(id);
 if(el.textContent!==text)el.textContent=text;
 el.dataset.state=state;
}
let plan=null, records=new Map(), filter='all', settingsRevision=0, selection=0, copyRevision=0;
function stage(){
 const name=location.hash.slice(1);
 return stages.includes(name)?name:'prepare';
}
function navigate(focus=false){
 const name=stage(), blocked=!plan&&name!=='prepare';
 for(const el of document.querySelectorAll('nav a')){
  if(el.hash==='#'+name)el.setAttribute('aria-current','page');
  else el.removeAttribute('aria-current');
 }
 $('need-plan').hidden=!blocked;
 for(const id of stages)$(id).hidden=blocked||id!==name;
 $('active').hidden=!plan;
 $('back').hidden=!plan;
 note('round',plan?plan.count+'대 · 회차 '+plan.visit.slice(0,8):'회차 준비 전',plan?'active':'');
 if(name!=='seats')resetCopy();
 if(focus){
  window.scrollTo(0,0);
  const title=$(blocked?'need-plan':name).querySelector('h2');
  title.focus({preventScroll:true});
 }
}
function go(next){
 if(stage()===next)navigate(true);
 else location.hash=next;
}
window.addEventListener('hashchange',()=>navigate(true));

// Match site55.receipt.canonical and public_check_entry.origin before constructing any shell text.
function canonical(value){
 if(typeof value!=='string'||value.length>270||/[^\x21-\x7e]/.test(value))return null;
 const match=/^https:\/\/([a-z0-9.-]+)(?::([1-9][0-9]{0,4}))?\/?$/.exec(value.toLowerCase());
 if(!match||match[1].length>253||Number(match[2])>65535)return null;
 if(match[1].endsWith('.example.edu')||['18080','18081','18082'].includes(match[2]))return null;
 const labels=match[1].split('.');
 if(labels.some(s=>!/^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(s)))return null;
 if(labels.every(s=>/^(?:[0-9]+|0x[a-f0-9]+)$/.test(s))){
  if(labels.length!==4||labels.some(s=>!/^(?:0|[1-9][0-9]{0,2})$/.test(s)||Number(s)>255))return null;
  const [a,b]=labels.map(Number);
  if(match[1]==='0.0.0.0'||(a===169&&b===254)||(a>=224&&a<=239))return null;
 }
 return 'https://'+match[1]+(match[2]&&match[2]!=='443'?':'+match[2]:'');
}
function invalid(id,message){
 $(id).setAttribute('aria-invalid','true');
 note(id==='resume-code'?'resume-error':'error',message);
 $(id).focus();
}
function inputAddress(id,label){
 const text=$(id).value, origin=canonical(text);
 if(origin)return origin;
 let reason='도메인 또는 IPv4 주소에 HTTPS와 필요한 포트만 입력하세요.';
 if(/\.example\.edu(:\d+)?\/?$/i.test(text))reason='예시 주소 대신 기관에서 제공한 주소를 입력하세요.';
 else if(/:1808[012]\/?$/.test(text))reason='서버 내부 포트 대신 학생이 사용하는 외부 포트를 입력하세요.';
 invalid(id,label+' 주소를 확인하세요. '+reason);
 return null;
}
function clearErrors(){
 for(const el of $('settings').querySelectorAll('[aria-invalid]'))el.removeAttribute('aria-invalid');
 note('error','');
 note('resume-error','');
}
function resetComparison(){
 ++selection;
 filter='all';
 records.clear();
 $('detail').close();
 $('detail-time').textContent='';
 $('detail-title').textContent='';
 $('detail-checks').replaceChildren();
 $('files').value='';
 $('print').disabled=true;
 for(const id of ['grid','guidance','summary','printout'])$(id).replaceChildren();
 note('file-status','');
}
function discardPlan(){
 ++settingsRevision;
 resetCopy();
 plan=null;
 resetComparison();
 for(const id of ['command','visit','portal-value','api-value','seat-range'])$(id).textContent='';
 $('start').disabled=$('continue').disabled=false;
 navigate();
}
let suggested='';
function edited(event){
 if(event.target.id==='portal'){
  if(suggested&&$('api').value===suggested)$('api').value='';
  suggested='';
 }else if(event.target.id==='api')suggested='';
 clearErrors();
 if(plan)note('changed','설정이 바뀌어 이전 명령과 결과를 화면에서 지웠습니다. 회차를 다시 준비하세요.');
 discardPlan();
 $('suggest').hidden=!canonical($('portal').value)?.endsWith(':20010');
}
$('settings').addEventListener('input',edited);
$('suggest').addEventListener('click',()=>{
 const portal=canonical($('portal').value);
 if(!portal?.endsWith(':20010'))return;
 suggested=portal.replace(/:20010$/,':20000');
 $('api').value=suggested;
 edited({target:$('suggest')});
 $('api').focus();
});
async function begin(resume){
 clearErrors();
 const portal=inputAddress('portal','학생 포털');
 if(!portal)return;
 const api=inputAddress('api','채점 API');
 if(!api)return;
 if(portal===api)return invalid('api','포털과 채점 API가 같은 주소입니다. 서로 다른 호스트 또는 포트를 입력하세요.');
 const count=Number($('room-size').value);
 if(!/^[1-9][0-9]?$/.test($('room-size').value)||count<2||count>60)
  return invalid('room-size','좌석 수를 2부터 60까지 정수로 입력하세요.');
 const previous=$('resume-code').value;
 if(resume&&!identifier(previous))return invalid('resume-code','회차 코드는 숫자와 영문 소문자 a~f로 된 32자리입니다.');
 discardPlan();
 const revision=settingsRevision;
 $('start').disabled=$('continue').disabled=true;
 try{
  const visit=resume?previous:hex(crypto.getRandomValues(new Uint8Array(16)));
  const bytes=new TextEncoder().encode([visit,portal,api].join('\n'));
  const target=hex(await crypto.subtle.digest('SHA-256',bytes));
  if(revision!==settingsRevision)return;
  plan={portal,api,count,visit,target};
  note('changed','설정을 바꾸면 이전 명령과 파일 결과를 화면에서 지웁니다.');
  $('portal-value').textContent=portal;
  $('api-value').textContent=api;
  $('visit').textContent=visit;
  $('seat-range').textContent='1부터 '+count+'까지 좌석 번호 입력';
  $('resume-code').value='';
  $('resume').open=false;
  renderCommand();
  refresh();
  navigate();
  go(resume?'compare':'seats');
 }catch{
  if(revision!==settingsRevision)return;
  discardPlan();
  note('error','회차를 준비하지 못했습니다. 로컬 파일에서 Web Crypto를 지원하는 브라우저로 다시 여세요.');
 }finally{
  if(revision===settingsRevision)$('start').disabled=$('continue').disabled=false;
 }
}
$('resume-code').addEventListener('keydown',event=>{
 if(event.key==='Enter'&&!event.isComposing){
  event.preventDefault();
  $('settings').requestSubmit($('continue'));
 }
});
$('settings').addEventListener('submit',event=>{
 event.preventDefault();
 if($('start').disabled)return;
 const resume=event.submitter===$('continue');
 if(plan&&!resume)$('restart').showModal();
 else begin(resume);
});
$('cancel').addEventListener('click',()=>$('restart').close());
$('confirm').addEventListener('click',()=>{$('restart').close();begin(false);});
function resetCopy(){
 ++copyRevision;
 note('copy-status','');
}
function renderCommand(){
 resetCopy();
 if(!plan)return;
 const os=$('os').value;
 const args=' --portal-url '+plan.portal+' --api-url '+plan.api+' --visit '+plan.visit+
            ' --room-size '+plan.count+' --ask-seat';
 const lines=os==='windows'?[
  '& {',"  $ErrorActionPreference = 'Stop'",
  "  if ((Get-FileHash -LiteralPath '.\\"+cfg.tool+"' -Algorithm SHA256).Hash -ne '"+cfg.digest+"') { throw '프로그램 지문이 다릅니다.' }",
  '  py -3.12 -ISB .\\'+cfg.tool+args,'}'
 ]:[
  '(', 'set -eu','umask 077',
  "printf '%s  %s\\n' "+cfg.digest+' '+cfg.tool+' | '+(os==='mac'?'shasum -a 256 -c -':'sha256sum -c -'),
  'python3.12 -ISB '+cfg.tool+args,')'
 ];
 $('command').textContent=lines.join('\n');
}
$('os').addEventListener('change',renderCommand);
$('copy').addEventListener('click',async()=>{
 if(!plan)return;
 const token=++copyRevision;
 try{
  await navigator.clipboard.writeText($('command').textContent);
  if(token===copyRevision)note('copy-status','명령을 복사했습니다. 점검할 좌석의 터미널에서 실행하세요.');
 }catch{
  if(token!==copyRevision)return;
  const range=document.createRange(),selected=window.getSelection();
  range.selectNodeContents($('command'));
  selected.removeAllRanges();
  selected.addRange(range);
  note('copy-status','명령을 선택했습니다. Ctrl+C 또는 ⌘C로 복사하세요.');
 }
});

const errors={
 file:'점검 도구가 저장한 4 KiB 이하의 JSON 원본을 선택하세요.',
 format:'파일 형식이 맞지 않습니다. 내용을 편집하지 않은 원본을 선택하세요.',
 release:'버전이나 점검 방식이 다릅니다. 현재 도구의 실습실 점검 명령으로 다시 확인하세요.',
 visit:'다른 회차입니다. 현재 회차에서 생성한 파일을 선택하세요.',
 target:'접속 주소가 다릅니다. 모든 좌석에서 같은 포털과 API 주소를 사용하세요.',
 room:'좌석 수 또는 번호가 다릅니다. 현재 회차의 명령과 좌석 번호를 확인하세요.',
 time:'점검 시각이 허용 범위를 벗어났습니다. PC 시각을 맞추고 2시간 이내에 다시 점검하세요.',
 seat:'좌석 번호가 중복됩니다. 한 번호에 한 파일만 선택하세요.',
 run:'같은 실행 기록이 여러 번 포함됐습니다. 좌석마다 따로 점검하세요.',
 spread:'점검 시각 차이가 2시간을 넘습니다. PC 시각을 맞추고 다시 점검하세요.',
 count:'좌석 수보다 많은 파일을 선택했습니다. 좌석별로 최신 파일 한 개만 선택하세요.'
};
function expect(valid,key='format'){
 if(!valid)throw new Error(key);
}
function exactKeys(obj,keys){
 if(!obj||typeof obj!=='object'||Array.isArray(obj))return false;
 const actual=Object.keys(obj);
 return actual.length===keys.length&&actual.every((k,i)=>keys[i]===k);
}
function current(row,now){
 const age=now-row.checked_at;
 return now>0&&row.checked_at>0&&age>=-120&&age<=7200;
}
function validate(bytes,expected,now){
 expect(bytes.byteLength>0&&bytes.byteLength<=4096,'file');
 const text=new TextDecoder('utf-8',{ignoreBOM:true,fatal:true}).decode(bytes);
 const row=JSON.parse(text);
 expect(row&&row.schema===cfg.schema&&row.release===cfg.release,'release');
 expect(exactKeys(row,fields));
 expect(row.visit===expected.visit,'visit');
 expect(row.target===expected.target,'target');
 expect(row.room_size===expected.count&&Number.isSafeInteger(row.seat)&&row.seat>=1&&row.seat<=expected.count,'room');
 expect(identifier(row.run));
 expect(Number.isSafeInteger(row.checked_at)&&current(row,now),'time');
 expect(exactKeys(row.checks,checks));
 expect(checks.every(k=>typeof row.checks[k]==='string'&&own(cfg.guidance,row.checks[k])));
 expect(row.passed===checks.every(k=>row.checks[k]==='ok')&&row.production_approved===false);
 // Compare the canonical bytes, including the final LF, rather than only checking parsed values.
 expect(JSON.stringify(row)+'\n'===text);
 return row;
}
async function compare(files){
 if(!plan||!files.length)return;
 const expected=plan;
 resetComparison();
 const token=selection;
 refresh();
 note('file-status','선택한 파일을 확인하고 있습니다.');
 let position=0;
 try{
  expect(files.length<=expected.count,'count');
  const indexed=new Map(),runs=new Set(),times=[];
  for(const file of files){
   ++position;
   expect(file.name.endsWith('.json')&&file.size>0&&file.size<=4096,'file');
   const raw=await file.arrayBuffer();
   if(token!==selection)return;
   const row=validate(raw,expected,clock());
   expect(!indexed.has(row.seat),'seat');
   expect(!runs.has(row.run),'run');
   indexed.set(row.seat,row);
   runs.add(row.run);
   times.push(row.checked_at);
  }
  position=0;
  expect(Math.max(...times)-Math.min(...times)<=7200,'spread');
  const now=clock();
  expect([...indexed.values()].every(row=>current(row,now)),'time');
  records=indexed;
  note('file-status','파일 '+indexed.size+'개 확인 · '+stamp(now));
 }catch(error){
  if(token!==selection)return;
  const reason=own(errors,error.message)?errors[error.message]:errors.format;
  note('file-status',(position?position+'번째 파일 · ':'')+reason+' 선택한 결과 전체를 다시 불러오세요.','error');
 }
 refresh();
}
$('read').addEventListener('click',()=>$('files').click());
$('files').addEventListener('change',()=>{
 const files=Array.from($('files').files);
 $('files').value='';
 compare(files);
});
function recheck(){
 if(!plan||!records.size)return;
 const now=clock();
 if([...records.values()].some(row=>!current(row,now))){
  resetComparison();
  refresh();
  note('file-status','유효 시간이 지난 파일이 있어 화면의 결과를 지웠습니다. PC 시각을 확인하고 최신 결과 전체를 선택하세요.','error');
 }
}
function action(title,detail){
 const line=item('div',undefined,'advice');
 line.append(item('strong',title),item('p',detail));
 $('guidance').append(line);
}
function guidance(rows){
 $('guidance').replaceChildren();
 const groups=new Map(),missing=[];
 rows.forEach(({seat,state,row})=>{
  if(state==='missing'){missing.push(num(seat));return;}
  for(const name of checks){
   const code=row.checks[name];
   if(code==='ok')continue;
   if(!groups.has(code))groups.set(code,{seats:new Set(),items:new Set()});
   groups.get(code).seats.add(num(seat));
   groups.get(code).items.add(cfg.labels[name]);
  }
 });
 const sorted=[...groups].sort(([k,a],[l,b])=>Number(k==='not_checked')-Number(l==='not_checked')||b.seats.size-a.seats.size);
 for(const [code,group] of sorted){
  action(group.seats.size+'대 · '+[...group.items].join(', ')+' ('+code+')',
         cfg.guidance[code]+' 해당 좌석 '+[...group.seats].join(', '));
 }
 if(missing.length===plan.count)action('좌석에서 받은 파일을 선택하세요.','각 PC에서 같은 회차의 명령을 실행하고 결과 파일을 모으세요.');
 else if(missing.length)action('미수집 '+missing.length+'대','좌석 '+missing.join(', ')+'의 결과를 모아 기존 파일과 함께 선택하세요.');
 if(!missing.length&&!groups.size)action('모든 좌석에서 10개 연결 항목을 확인했습니다.',
   '모의 계정으로 로그인과 과제 수령·제출·재제출을 확인하세요. 로그아웃하고 IDE를 종료한 뒤 다음 사용자가 이전 계정이나 코드에 접근할 수 없는지 확인하세요.');
}
function detail(seat){
 recheck();
 if(!plan)return;
 const row=records.get(seat),panel=$('detail-checks');
 panel.replaceChildren();
 $('detail-title').textContent='좌석 '+num(seat)+' · '+states[!row?'missing':row.passed?'ok':'attention'];
 $('detail-time').textContent=row?'점검 시각 '+stamp(row.checked_at):'이 좌석의 결과 파일이 없습니다.';
 if(row){
  const order=[...checks].sort((a,b)=>Number(row.checks[a]==='ok')-Number(row.checks[b]==='ok'));
  for(const key of order){
   const code=row.checks[key],ok=code==='ok';
   const line=item('div',undefined,'check'),title=item('div',undefined,'bar');
   const tag=item('span',ok?'정상':code==='not_checked'?'미점검':'확인 필요','tag');
   tag.dataset.state=ok?'ok':'attention';
   title.append(item('strong',cfg.labels[key]),tag);
   line.append(title);
   if(!ok)line.append(item('p',code+' · '+cfg.guidance[code]));
   panel.append(line);
  }
 }else panel.append(item('p','이 PC에서 점검 명령을 실행하고 좌석 번호로 '+seat+'번을 입력하세요. 새 JSON 파일과 기존 좌석의 파일을 함께 선택하세요.'));
 $('detail').showModal();
 $('detail').scrollTop=0;
}
$('detail-close').addEventListener('click',()=>$('detail').close());
function refresh(){
 if(!plan)return;
 const rows=[],count={all:plan.count,ok:0,attention:0,missing:0};
 for(let seat=1;seat<=plan.count;seat++){
  const row=records.get(seat);
  const state=!row?'missing':row.passed?'ok':'attention';
  count[state]++;
  rows.push({seat,state,row});
 }
 note('summary',plan.count+'대 중 '+records.size+'대 수집 · 정상 '+count.ok+'대 · 확인 필요 '+count.attention+'대 · 미수집 '+count.missing+'대');
 $('print').disabled=!records.size;
 for(const button of document.querySelectorAll('[data-filter]')){
  const key=button.dataset.filter;
  button.setAttribute('aria-pressed',String(key===filter));
  $('count-'+key).textContent=count[key];
 }
 $('empty').hidden=count[filter]!==0;
 const cards=document.createDocumentFragment();
 for(const {seat,state} of rows){
  if(filter!=='all'&&filter!==state)continue;
  const button=item('button');
  button.type='button';
  button.dataset.seat=seat;
  button.dataset.state=state;
  button.setAttribute('aria-label','좌석 '+num(seat)+' '+states[state]+' 상세 보기');
  button.setAttribute('aria-haspopup','dialog');
  button.append(item('strong',num(seat)),item('span',icons[state]+' '+states[state]));
  button.addEventListener('click',()=>detail(seat));
  cards.append(button);
 }
 $('grid').replaceChildren(cards);
 guidance(rows);
}
for(const button of document.querySelectorAll('[data-filter]'))button.addEventListener('click',()=>{
 recheck();
 filter=button.dataset.filter;
 refresh();
});
function printSummary(){
 recheck();
 const sheet=$('printout');
 sheet.replaceChildren(item('h1','실습실 연결 점검 · '+cfg.release));
 if(!plan||!records.size){
  sheet.append(item('p','현재 비교할 수 있는 좌석 기록이 없습니다.'));
  return;
 }
 sheet.append(item('p','회차 '+plan.visit+' · 인쇄 시각 '+stamp(clock())),
  item('p','주소 대조 지문 '+plan.target),item('h2',$('summary').textContent));
 for(const state of ['attention','missing','ok']){
  const seats=[];
  for(let n=1;n<=plan.count;n++){
   const row=records.get(n);
   if((!row?'missing':row.passed?'ok':'attention')===state)seats.push(num(n));
  }
  if(seats.length)sheet.append(item('p',states[state]+' · '+seats.join(', ')));
 }
 sheet.append(item('h2','다음 조치'));
 for(const advice of $('guidance').children)sheet.append(advice.cloneNode(true));
 sheet.append(item('p','기관 내부 연결 점검용입니다. 실물 PC, 실제 로그인 및 제출, 운영 승인은 별도 확인이 필요합니다.'));
}
$('print').addEventListener('click',()=>window.print());
window.addEventListener('beforeprint',printSummary);
window.addEventListener('afterprint',()=>$('printout').replaceChildren());
window.addEventListener('focus',recheck);
document.addEventListener('visibilitychange',recheck);
window.setInterval(recheck,1000);
function wipe(){
 $('restart').close();
 $('settings').reset();
 $('os').selectedIndex=0;
 $('resume').open=false;
 $('suggest').hidden=true;
 suggested='';
 clearErrors();
 note('changed','');
 discardPlan();
}
for(const el of document.querySelectorAll('.tool'))el.textContent=cfg.tool;
$('pin').textContent=cfg.digest;
window.addEventListener('pagehide',wipe);
window.addEventListener('pageshow',wipe);
wipe();
