'use strict';
const cfg=__CONFIG__;
const $=id=>document.getElementById(id);
const seats=['A','B'],steps=['prepare','seats','compare','field'];
const keys=Object.keys(cfg.labels),now=()=>Math.floor(Date.now()/1000);
const hex=bytes=>Array.from(new Uint8Array(bytes),b=>b.toString(16).padStart(2,'0')).join('');
const tasks=[
 ['room','학교망과 실물 좌석','서로 다른 두 PC에서 학생용 네트워크와 기관 주소로 접속합니다. 인증서 경고 없이 교수자·학생 포털을 엽니다.'],
 ['login','교수자 로그인과 다중 인증(MFA)','관리자 시험 계정으로 인증 앱 코드를 입력해 로그인합니다. 다른 로그인 탭을 새로 고쳐 같은 계정이 유지되는지 확인합니다.'],
 ['rights','담당 권한 회수','시험 교수자에게 분반을 배정했다가 회수합니다. 기존 탭에서 다시 조회해 접근이 차단되는지 확인하고 관리 이력에서 두 기록을 대조합니다.'],
 ['score','합성 과제 제출과 재제출','덧셈 실습을 60 → 100 → 60점 순서로 세 번 제출합니다. 학생의 내 점수와 교수자 제출 현황에서 최신 60점, 이전 최고 100점을 확인합니다.'],
 ['materials','학생별 자료와 제출 코드','서로 다른 시험 계정으로 본인 자료만 열리는지 확인합니다. 교수자 화면에서 세 제출의 코드와 시각을 대조합니다.'],
 ['swap','좌석 교대','포털에서 로그아웃하고 IDE를 종료한 뒤 다음 시험 계정으로 시작합니다. 이전 계정, 답안과 수령 정보가 보이지 않는지 두 좌석에서 확인합니다.'],
 ['restore','별도 장비에서 백업 복원','시험 서버의 최신 백업을 격리한 빈 설치본에 복원합니다. 제출·점수·권한을 대조하고 수업 재개 시간을 별도 기록합니다.'],
 ['oauth','Google 로그인(OAuth)','허용된 시험용 Google 계정의 동의와 로그인, 학번·이메일 명단 대조를 확인합니다.'],
 ['classroom','Google Classroom','시험 교실만 선택해 명단과 필요한 권한 범위를 확인합니다. Google 로그인과 별도로 점검합니다.']
];
let plan=null,revision=0,copyRevision=0;
const requests={A:0,B:0},records={},notes={};
const own=(obj,k)=>Object.prototype.hasOwnProperty.call(obj,k);
function element(tag,text){
 const node=document.createElement(tag);
 if(text!==undefined)node.textContent=text;
 return node;
}
function status(id,text,state=''){
 const node=$(id);
 if(node.textContent!==text)node.textContent=text;
 node.dataset.state=state;
}
function stage(){
 const id=location.hash.slice(1);
 return steps.includes(id)?id:'prepare';
}
function navigate(){
 const id=stage();
 for(const key of steps)$(key).hidden=key!==id;
 for(const link of document.querySelectorAll('nav a')){
  if(link.hash==='#'+id)link.setAttribute('aria-current','page');
  else link.removeAttribute('aria-current');
 }
 $('need-visit').hidden=!!plan||id==='prepare';
 if(id!=='seats')clearCopy();
 refresh();
}
function openStage(){
 navigate();
 const selected=stage(),compact=window.matchMedia('(max-width:880px)').matches;
 const target=compact&&selected==='seats'&&plan?$('seat'):
              compact&&selected==='prepare'&&!plan?$('portal'):$(selected);
 target.scrollIntoView({block:'start'});
 if(target.tagName==='SECTION')target.querySelector('h2').focus({preventScroll:true});
}
function goTo(selected){
 if(stage()===selected)openStage();
 else location.hash=selected;
}
// Match scripts.site55.receipt.canonical; URL parsers can normalize unsafe forms before inspection.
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
function inputAddress(id){
 const node=$(id),value=canonical(node.value);
 if(!value){
  node.setAttribute('aria-invalid','true');
  let help='HTTPS 주소에 도메인 또는 IPv4와 선택 사항인 포트만 입력하세요. 경로와 공백은 제외하세요.';
  if(/\.example\.edu(:\d+)?\/?$/i.test(node.value))help='예시 도메인 대신 기관에서 승인한 주소를 입력하세요.';
  else if(/:1808[012]\/?$/.test(node.value))help='18080~18082는 서버 내부 포트입니다. 학생이 접속하는 외부 포트를 입력하세요.';
  status('target-error',(id==='portal'?'학생 포털':'채점 API')+' 주소를 확인하세요. '+help);
  node.focus();
 }
 return value;
}
function resetError(){
 for(const id of ['portal','api','resume-code'])$(id).removeAttribute('aria-invalid');
 status('target-error','');
 status('resume-error','');
}
let suggestedApi='';
function updatePair(){
 const enabled=canonical($('portal').value)?.endsWith(':20010');
 $('pair').hidden=!enabled;
 $('url-hint').hidden=!!enabled;
}
$('settings').addEventListener('input',event=>{
 resetError();
 if(event.target.id==='portal'){
  if(suggestedApi&&$('api').value===suggestedApi)$('api').value='';
  suggestedApi='';
  updatePair();
 }else if(event.target.id==='api')suggestedApi='';
});
$('resume-code').addEventListener('keydown',event=>{
 if(event.key==='Enter'&&!event.isComposing){
  event.preventDefault();
  $('settings').requestSubmit($('continue'));
 }
});
$('pair').addEventListener('click',()=>{
 resetError();
 const portal=inputAddress('portal');
 if(!portal)return;
 if(portal.endsWith(':20010')){
  suggestedApi=portal.replace(/:20010$/,':20000');
  $('api').value=suggestedApi;
 }
 $('api').focus();
});
$('settings').addEventListener('submit',async event=>{
 event.preventDefault();
 if(plan||$('start').disabled)return;
 resetError();
 const portal=inputAddress('portal');
 if(!portal)return;
 const api=inputAddress('api');
 if(!api)return;
 if(api===portal){
  $('api').setAttribute('aria-invalid','true');
  status('target-error','포털과 채점 API 주소가 같습니다. 포털과 다른 호스트 또는 포트를 입력하세요. 기본 443 포트는 생략해도 같은 주소입니다.');
  $('api').focus();
  return;
 }
 const resume=event.submitter===$('continue');
 const existing=$('resume-code').value;
 if(resume&&(existing.length!==32||!/^[a-f0-9]+$/.test(existing))){
  $('resume-code').setAttribute('aria-invalid','true');
  status('resume-error','숫자와 영문 소문자 a~f로 된 32자리를 입력하세요. 따옴표는 제외하세요.');
  $('resume-code').focus();
  return;
 }
 const token=++revision;
 for(const control of $('settings').elements)control.disabled=true;
 try{
  const visit=resume?existing:hex(crypto.getRandomValues(new Uint8Array(16)));
  const data=new TextEncoder().encode([visit,portal,api].join('\n'));
  const target=hex(await crypto.subtle.digest('SHA-256',data));
  if(token!==revision)return;
  plan={visit,portal,api,target};
  $('portal-value').textContent=portal;
  $('api-value').textContent=api;
  $('visit').textContent=visit;
  renderPlan();
  goTo(resume?'compare':'seats');
 }catch{
  if(token===revision)status('target-error','회차를 만들지 못했습니다. 로컬 파일에서 Web Crypto를 지원하는 최신 브라우저로 다시 열어 주세요.');
 }finally{
  if(token===revision)for(const control of $('settings').elements)control.disabled=false;
 }
});
function renderPlan(){
 $('settings').hidden=!!plan;
 for(const id of ['active','commands','comparison','worksheet'])$(id).hidden=!plan;
 makeCommand();
 navigate();
}
function clearRound(){
 ++revision;
 plan=null;
 $('resume-code').value='';
 $('resume').open=false;
 for(const slot of seats){
  ++requests[slot];
  records[slot]=null;
  notes[slot]='';
  $('file-'+slot).value='';
 }
 for(const checkbox of document.querySelectorAll('#tasks input'))checkbox.checked=false;
 for(const id of ['portal-value','api-value','visit','automatic','command','filename','auto-summary','status-A','status-B'])$(id).textContent='';
 for(const id of ['advice','checks','printout'])$(id).replaceChildren();
 for(const control of $('settings').elements)control.disabled=false;
 resetError();
 $('results').hidden=true;
 renderPlan();
}
$('restart').addEventListener('click',()=>$('confirm').showModal());
$('cancel').addEventListener('click',()=>$('confirm').close());
$('clear').addEventListener('click',()=>{
 $('confirm').close();
 clearRound();
 location.hash='prepare';
 $('portal').focus();
});
$('focus-target').addEventListener('click',()=>$('portal').focus());
function clearCopy(){++copyRevision;status('copy-status','');}
function makeCommand(){
 clearCopy();
 if(!plan)return;
 const seat=$('seat').value,os=$('os').value;
 const output='seat-'+seat+'-'+plan.visit.slice(0,8)+'.json';
 const args=' --portal-url '+plan.portal+' --api-url '+plan.api+
  ' --visit '+plan.visit+' --seat '+seat+' --report '+output;
 const shell={windows:'Windows PowerShell',linux:'Linux · Bash',mac:'macOS · 터미널'};
 $('shell').textContent='좌석 '+seat+' · '+shell[os];
 $('filename').textContent=output;
 const body=os==='windows'?[
  '& {', "  $ErrorActionPreference = 'Stop'",
  "  if (Test-Path -LiteralPath '"+output+"') { throw '새 점검 폴더를 사용하세요.' }",
  "  if ((Get-FileHash -LiteralPath '.\\"+cfg.tool+"' -Algorithm SHA256).Hash -ne '"+cfg.digest+"') { throw '도구 지문이 다릅니다.' }",
  '  py -3.12 -ISB .\\'+cfg.tool+args,'}'
 ]:[
  '(', 'set -eu','umask 077',
  'test ! -e '+output+' && test ! -L '+output+" || { echo '새 점검 폴더를 사용하세요.'; exit 1; }",
  "printf '%s  %s\\n' "+cfg.digest+' '+cfg.tool+' | '+(os==='mac'?'shasum -a 256 -c -':'sha256sum -c -'),
  'python3.12 -ISB '+cfg.tool+args,')'
 ];
 $('command').textContent=body.join('\n');
}
for(const id of ['os','seat'])$(id).addEventListener('change',makeCommand);
$('copy').addEventListener('click',async()=>{
 if(!plan)return;
 const token=++copyRevision;
 try{
  await navigator.clipboard.writeText($('command').textContent);
  if(token===copyRevision)status('copy-status','명령을 복사했습니다. 좌석과 주소를 확인한 뒤 실행하세요.');
 }catch{
  if(token!==copyRevision)return;
  const range=document.createRange(),selection=window.getSelection();
  range.selectNodeContents($('command'));
  selection.removeAllRanges();
  selection.addRange(range);
  status('copy-status','명령을 선택했습니다. Ctrl+C 또는 ⌘C로 복사하세요.');
 }
});

const errors={
 format:'점검 도구가 만든 4 KiB 이하의 JSON 원본을 편집 없이 선택하세요.',
 release:'이 판의 도구로 다시 실행하세요. 버전 또는 형식이 다릅니다.',
 visit:'다른 회차의 기록입니다. 현재 회차 명령으로 다시 점검하세요.',
 target:'기관 주소가 다릅니다. 두 좌석에서 같은 포털·API 주소를 사용하세요.',
 seat:'좌석 표시가 다른 파일입니다. A와 B를 확인하세요.',
 time:'기록 시간이 허용 범위를 벗어났습니다. PC 시각을 확인하고 새로 실행하세요.',
 duplicate:'다른 좌석과 같은 실행 기록입니다. 별도 PC에서 해당 좌석 명령을 다시 실행하세요.',
 spread:'두 기록의 시각 차이가 2시간을 넘습니다. 두 PC의 시각을 맞추고 다시 실행하세요.'
};
function requireCheck(valid,reason='format'){
 if(!valid)throw new Error(reason);
}
function current(record,clock){
 const age=clock-record.checked_at;
 return age>=-120&&age<=7200;
}
function validate(text,seat,clock){
 const row=JSON.parse(text);
 requireCheck(Object.keys(row).join('|')==='schema|release|visit|seat|target|run|checked_at|checks|passed|production_approved');
 requireCheck(row.schema===cfg.schema&&row.release===cfg.release,'release');
 requireCheck(row.seat===seat,'seat');
 requireCheck(row.visit===plan.visit,'visit');
 requireCheck(row.target===plan.target,'target');
 requireCheck(typeof row.run==='string'&&row.run.length===32&&/^[0-9a-f]+$/.test(row.run));
 requireCheck(Number.isSafeInteger(row.checked_at)&&current(row,clock),'time');
 const checks=row.checks;
 requireCheck(Object.keys(checks).join('|')===keys.join('|')&&keys.every(k=>typeof checks[k]==='string'&&own(cfg.guidance,checks[k])));
 requireCheck(row.passed===keys.every(k=>checks[k]==='ok')&&row.production_approved===false);
 // Require the CLI's exact byte layout, including order and LF. Duplicate keys cannot survive this check.
 requireCheck(text===JSON.stringify(row)+'\n');
 return row;
}
function expire(clock){
 for(const seat of seats){
  if(records[seat]&&!current(records[seat],clock)){
   records[seat]=null;
   notes[seat]=errors.time;
  }
 }
}
async function readReport(seat,file){
 if(!plan||!file)return;
 const token=++requests[seat];
 records[seat]=null;
 notes[seat]='파일 확인 중…';
 refresh();
 try{
  requireCheck(file.size>0&&file.size<=4096&&file.name.endsWith('.json'));
  const bytes=await file.arrayBuffer();
  if(token!==requests[seat])return;
  const clock=now();
  expire(clock);
  const row=validate(new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(bytes),seat,clock);
  const other=records[seat==='A'?'B':'A'];
  requireCheck(!other||other.run!==row.run,'duplicate');
  requireCheck(!other||Math.abs(other.checked_at-row.checked_at)<=7200,'spread');
  records[seat]=row;
  notes[seat]='';
 }catch(error){
  if(token!==requests[seat])return;
  notes[seat]=own(errors,error.message)?errors[error.message]:errors.format;
 }
 refresh();
}
for(const seat of seats){
 const input=$('file-'+seat);
 $('read-'+seat).addEventListener('click',()=>input.click());
 input.addEventListener('change',()=>{
  const file=input.files[0];
  input.value='';
  readReport(seat,file);
 });
}
const kst=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Seoul',dateStyle:'short',timeStyle:'medium'});
function stamp(seconds){return kst.format(seconds*1000)+' KST';}
function comparison(){
 const both=records.A&&records.B;
 const passed=both&&records.A.passed&&records.B.passed;
 const summary=passed?'두 좌석 모두 정상':both?'조치 후 재점검 필요':'두 좌석의 기록 필요';
 for(const seat of seats){
  const row=records[seat];
  const count=row&&keys.filter(k=>row.checks[k]==='ok').length;
  const label=row?count+' / '+keys.length+'개 정상\n'+stamp(row.checked_at):notes[seat]||'파일을 선택하세요.';
  status('status-'+seat,label,row?(row.passed?'ok':'warn'):notes[seat]?'warn':'');
 }
 status('automatic',summary,both?(passed?'ok':'warn'):'');
 status('auto-summary',summary,both?(passed?'ok':'warn'):'');
 $('results').hidden=!records.A&&!records.B;
 $('checks').replaceChildren();
 $('advice').replaceChildren();
 const problems=new Map();
 for(const key of keys){
  const tr=element('tr'),label=element('th',cfg.labels[key]);
  label.scope='row';
  tr.append(label);
  for(const seat of seats){
   const code=records[seat]?.checks[key];
   const cell=element('td',!code?'대기':code==='ok'?'정상':code==='not_checked'?'미점검':'확인 필요');
   cell.dataset.state=!code?'':code==='ok'?'ok':'warn';
   tr.append(cell);
   if(code&&code!=='ok'){
    if(!problems.has(code))problems.set(code,[]);
    problems.get(code).push(seat+' · '+cfg.labels[key]);
   }
  }
  $('checks').append(tr);
 }
 if(problems.size){
  const list=element('ul');
  for(const [code,labels] of problems){
   const item=element('li');
   item.append(element('strong',labels.join(', ')),element('code',code),' · ',cfg.guidance[code]);
   list.append(item);
  }
  $('advice').append(element('h3','점검 결과별 조치'),list);
 }
}
function setupTasks(){
 for(const [key,title,detail] of tasks){
  const label=element('label'),box=element('input'),text=element('span');
  box.type='checkbox';
  box.autocomplete='off';
  box.id='task-'+key;
  text.append(element('strong',title),detail);
  label.append(box,text);
  $('tasks').append(label);
 }
}
function manual(){
 const count={done:0,total:0};
 const unused=[];
 for(const [key,title] of tasks){
  const enabled=!$(key)||$(key).checked;
  const box=$('task-'+key);
  box.closest('label').hidden=!enabled;
  if(!enabled){
   box.checked=false;
   unused.push(title);
   continue;
  }
  count.total++;
  if(box.checked)count.done++;
 }
 status('manual-summary',count.done+' / '+count.total+'개 확인',count.total===count.done?'ok':'');
 $('optional').textContent=unused.length?'미사용으로 제외한 항목 · '+unused.join(', '):'선택한 외부 연동 두 가지를 모두 확인하세요.';
}
function refresh(){
 if(!plan)return;
 expire(now());
 comparison();
 manual();
}
function recheckTime(){
 if(!plan)return;
 const clock=now();
 if(seats.some(k=>records[k]&&!current(records[k],clock)))refresh();
}
function printSummary(){
 refresh();
 const page=$('printout');
 page.replaceChildren(element('h1','실습실 두 좌석 점검 · '+cfg.release));
 if(!plan){
  page.append(element('p','확인할 회차가 없습니다. 점검 준비에서 회차 코드를 만드세요.'));
  return;
 }
 page.append(element('p','회차 '+plan.visit+' · 인쇄 시각 '+stamp(now())),
  element('p','주소 대조 지문 '+plan.target),
  element('h2','좌석 자동 점검 · '+$('automatic').textContent));
 for(const seat of seats)page.append(element('p','좌석 '+seat+' · '+$('status-'+seat).textContent));
 if(records.A||records.B){
  const results=$('results').cloneNode(true);
  results.removeAttribute('id');
  for(const node of results.querySelectorAll('[id]'))node.removeAttribute('id');
  page.append(results);
 }
 page.append(element('h2','담당자 직접 확인 · '+$('manual-summary').textContent));
 const list=element('ul');
 for(const [key,title] of tasks){
  const box=$('task-'+key);
  const result=box.closest('label').hidden?'미사용':box.checked?'확인':'미확인';
  list.append(element('li',result+' · '+title));
 }
 page.append(list,element('p','현장 시험용으로 전자서명 또는 실물 PC 두 대의 독립성을 증명하지 않습니다. 기관 인수와 상용 배포·운영 승인은 별도입니다.'));
}
$('print').addEventListener('click',()=>window.print());
window.addEventListener('beforeprint',printSummary);
window.addEventListener('afterprint',()=>$('printout').replaceChildren());
window.addEventListener('hashchange',openStage);
window.addEventListener('focus',recheckTime);
document.addEventListener('visibilitychange',recheckTime);
window.setInterval(recheckTime,1000);
function wipe(){
 $('confirm').close();
 $('settings').reset();
 suggestedApi='';
 updatePair();
 for(const id of ['seat','os'])$(id).selectedIndex=0;
 for(const id of ['oauth','classroom'])$(id).checked=false;
 clearRound();
}
window.addEventListener('pagehide',wipe);
window.addEventListener('pageshow',wipe);
$('features').addEventListener('change',manual);
$('tasks').addEventListener('change',manual);
$('tool').textContent=cfg.tool;
$('pin').textContent=cfg.digest;
setupTasks();
wipe();
