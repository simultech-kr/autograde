'use strict';
const $ = id => document.getElementById(id);
const config = JSON.parse($('config').textContent);
const examples = JSON.parse($('examples').textContent);
const waves = ['first','final'];
const names = {standard:'표준판', google:'Google 선택판'};
const hosts = {arm64:'Mac · Apple Silicon', aarch64:'Ubuntu · ARM64 VM', x86_64:'Ubuntu · x86-64'};
const editionOf = row => Object.keys(config.servers).find(k => config.servers[k] === row.kit_sha256);
const metrics = row => row.runs[0].web_capacity;
const sec = n => n.toFixed(3) + '초';
const values = row => waves.map(w => metrics(row)[w + '_visible_seconds']);
const examplesOnly = examples.length && examples.every(row => row.arch !== 'x86_64');
const checks = Array.from(document.querySelectorAll('#observations input'));
let current = null, readNumber = 0;

function need(ok, hint) {
  if (!ok) throw new Error(hint || '완료된 20명 모의 수업 기록과 수치를 확인하세요. 설치 파일 대조용 보고서는 사용할 수 없습니다.');
}
function fields(o, required) {
  need(o && typeof o === 'object' && !Array.isArray(o) &&
       Object.keys(o).length === required.length && required.every(k => Object.hasOwn(o,k)));
}
function equal(o, expected, others=[]) {
  fields(o, Object.keys(expected).concat(others));
  for (const [k,v] of Object.entries(expected)) need(o[k] === v);
}
function time(t) {
  fields(t, ['p95','max']);
  for (const n of Object.values(t)) need(Number.isFinite(n) && n >= 0 && n <= 1800 &&
                                        Number(n.toFixed(3)) === n);
  need(t.p95 <= t.max);
}
function validate(row, local) {
  need(row?.schema === 'autograde.institution-rehearsal.v1');
  need(row.passed === true, '시험이 중단된 기록입니다. 터미널의 마지막 단계와 안내를 확인하고 새 결과 폴더에서 다시 시험하세요.');
  const edition = editionOf(row);
  need(edition && row.runner_sha256 === config.tool, '이 화면은 R10.49.@@target@@의 모의 수업 결과 전용입니다. 서버와 시험 도구의 버전을 확인하세요.');
  const mac = row.arch === 'arm64' && row.os === 'Darwin';
  const ubuntu = /^Ubuntu 24\.04(?:\.\d+)? LTS$/.test(row.os) && ['aarch64','x86_64'].includes(row.arch);
  need(local ? ubuntu && row.arch === 'x86_64' : mac || ubuntu, 'Ubuntu 24.04 x86-64 시험용 PC에서 생성한 결과를 선택하세요.');
  need(!local || edition === $('edition').value, '이 파일은 ' + names[edition] + '의 결과입니다. 수업 서버에서 해당 판을 선택한 후 다시 여세요.');
  const cpu = row.arch === 'x86_64' ? 'amd64' : 'arm64';
  equal(row, {schema:'autograde.institution-rehearsal.v1', synthetic:true, production_approved:false,
    passed:true, runner_sha256:config.tool, kit_sha256:config.servers[edition],
    image_sha256:config.images[cpu], image_platform:'linux/'+cpu},
    ['os','arch','python','started_utc','runs']);
  need(typeof row.os === 'string' && typeof row.arch === 'string' && typeof row.python === 'string' &&
       /^3\.12\.\d{1,3}$/.test(row.python) && typeof row.started_utc === 'string' &&
       /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|\+00:00)$/.test(row.started_utc));
  const start = Date.parse(row.started_utc);
  need(start >= Date.UTC(2026,0) && start <= Date.now()+60000 &&
       new Date(start).toISOString().slice(0,19) === row.started_utc.slice(0,19),
       '시작 시각이 올바르지 않습니다. 이 PC와 시험 PC의 시계를 확인하세요.');
  need(Array.isArray(row.runs) && row.runs.length === 1);
  const run = row.runs[0];
  equal(run, {passed:true,scenario:'fresh'}, ['checks','phases','seconds','web_capacity']);
  need(Number.isFinite(run.seconds) && run.seconds > 0 && run.seconds <= 3600);
  fields(run.checks,config.checks);
  need(Object.values(run.checks).every(v => v === true));
  fields(run.phases, waves);
  const m = run.web_capacity;
  const times = ['setup_seconds','practice_seconds',
    ...waves.flatMap(w => ['receipt','result','visible'].map(k => w+'_'+k+'_seconds'))];
  equal(m, {students:20, submissions:40, replays:8, improved:10, regressed:10, verified_exports:2,
    portal_results:40, previous_verified:20, verified_logouts:20, practice_downloads:20,
    web_submissions:40, ide_claims:0, cross_student_denials:1},
    [...times,'workers','guidance','restore','retries','retry_stages']);
  need([4,8].includes(m.workers));
  equal(m.guidance,{messages:20, acknowledged:20, retained:20, other_student_denied:1, stale_denied:1, replay_verified:1});
  equal(m.restore,{verified_latest:20, stale_denied:1, other_student_denied:1},['restore_seconds']);
  time(m.restore.restore_seconds);
  for (const key of times) time(m[key]);
  fields(m.retry_stages, ['login','practice','first','final','export','logout']);
  for (const r of [m.retries,...Object.values(m.retry_stages)]) {
    fields(r,['web_429','web_busy']);
    need(Object.values(r).every(v => Number.isInteger(v) && v >= 0 && v <= 2000));
  }
  for (const k in m.retries) need(Object.values(m.retry_stages).reduce((a,v)=>a+v[k],0) === m.retries[k]);
  for (const w of waves) {
    const phases = run.phases[w];
    equal(phases, {submissions:20}, [...config.steps,'receipt_to_publication_seconds']);
    const total = phases.receipt_to_publication_seconds;
    time(total);
    for (const stage of config.steps) time(phases[stage]);
    need(total.p95 > 0 && total.max <= 360 &&
         total.max <= config.steps.reduce((a,k)=>a+phases[k].max,0)+.002001);
    for (const k of ['p95','max']) {
      need(total[k] === m[w+'_result_seconds'][k] && total[k] <= m[w+'_visible_seconds'][k] &&
           config.steps.every(stage=>phases[stage][k] <= total[k]));
    }
  }
}
function parse(raw) {
  // The pinned harness writes only plain ASCII identifiers and no backslash escapes.
  // Count actual members to reject duplicates which JSON.parse would otherwise collapse.
  need(!raw.includes('\\'));
  let data;
  try { data = JSON.parse(raw); } catch { need(false); }
  validate(data, true);
  function count(o) {
    if (!o || typeof o !== 'object') return 0;
    return (Array.isArray(o) ? 0 : Object.keys(o).length) + Object.values(o).reduce((n,v)=>n+count(v),0);
  }
  need(count(data) === (raw.match(/"[^"]*"\s*:/g)||[]).length);
  return data;
}
function observations() {
  const n = checks.filter(el=>el.checked).length;
  $('observed').textContent = '직접 확인 '+n+' / 3 · ' + (n < 3 ? (3-n)+'개 확인 필요' : '담당자 표시 완료 · 기관 승인 별도');
}
function verdict() {
  if (!current) return;
  const limit = Number($('limit').value);
  const worst = Math.max(...values(current).map(t=>t.max));
  $('verdict').classList.toggle('over',limit > 0 && worst > limit);
  if (!limit) {
    $('verdict').textContent = '두 회차에서 가장 긴 대기는 '+sec(worst)+'입니다. 수업 시간을 고려해 목표를 선택하세요.';
  } else {
    const over = values(current).map((t,i) => t.max > limit ? ['첫 제출','재제출'][i] : '').filter(Boolean);
    $('verdict').textContent = limit+'초 목표 · '+ (over.length ?
      over.join('과 ')+'에서 목표를 넘긴 학생이 있습니다. 수업 PC에서 대기 구간을 확인하세요.' :
      '두 회차 모두 20명이 목표 시간 안에 점수를 조회했습니다.');
  }
}
function line(id,label,numbers,active=false) {
  const row = $(id).insertRow();
  const title = document.createElement('th');
  title.scope='row'; title.textContent=label;
  row.append(title);
  for (const n of numbers) row.insertCell().textContent=sec(n);
  if (active) row.className='active';
}
function show(data) {
  current = data;
  const m = metrics(data), phases=data.runs[0].phases;
  const timeLabel = new Date(data.started_utc).toLocaleString('ko-KR', {timeZone:'Asia/Seoul',hour12:false});
  $('meta').textContent = [names[editionOf(data)], hosts[data.arch], '작업자 '+m.workers+'개', timeLabel+' KST'].join('  ·  ');
  $('workers').value = String(m.workers);
  for (const w of waves) {
    const timing=m[w+'_visible_seconds'];
    $(w+'95').textContent=sec(timing.p95);
    $(w+'Max').textContent=sec(timing.max);
  }
  for (const id of ['times','stages','alternatives']) $(id).replaceChildren();
  for (const [key,label] of [['receipt','전송 → 접수 응답'],['result','접수 → 서버 공개'],['visible','전송 → 점수 조회']]) {
    line('times',label,waves.map(w=>m[w+'_'+key+'_seconds'].p95),key==='visible');
  }
  const steps = ['채점 대기','준비와 채점','점수 공개 처리'];
  const waits = config.steps.map((k,i)=>{
    const pair=waves.map(w=>phases[w][k].p95);
    line('stages',steps[i],pair);
    return Math.max(...pair);
  });
  const slow = waits.indexOf(Math.max(...waits));
  $('tip').textContent='서버에서 가장 오래 걸린 구간은 '+steps[slow]+'입니다. '+
    ['CPU와 메모리 여유를 확인한 뒤 작업자 수를 바꿔 재시험해 보세요.',
     '실행 제한 시간과 테스트별 처리량을 확인하세요.', '결과 저장과 공개 처리 상태를 확인하세요.'][slow];
  $('retry').textContent='혼잡 재시도 '+m.retries.web_busy+'회 · 요청 제한 재시도 '+m.retries.web_429+'회. 점수는 첫 1분간 3초, 이후 15초 간격으로 조회하므로 서버 공개 직후보다 늦을 수 있습니다.';
  const comparable = examples.filter(x=>x.arch===data.arch && x.os===data.os && x.python===data.python &&
     x.kit_sha256===data.kit_sha256).sort((a,b)=>metrics(a).workers-metrics(b).workers);
  $('compare').hidden=comparable.length<2;
  for (const x of comparable) line('alternatives',metrics(x).workers+'개',values(x).map(v=>v.p95), x===data);
  $('results').hidden=$('print').hidden=false;
  $('message').textContent='';
  observations();
  verdict();
}
function reset() {
  readNumber++;
  current = null;
  $('results').hidden=$('print').hidden=true;
  $('message').className='';
  $('message').textContent='';
  $('load').value='';
  $('timing').open=false;
  for (const checkbox of checks) checkbox.checked=false;
  observations();
}

function configure(select,items) {
  const prev = select.value;
  select.replaceChildren(...items.map(([key,name])=>new Option(name,key)));
  if (items.some(([k])=>k===prev)) select.value=prev;
  select.disabled=items.length<2;
}
function selectExample() {
  reset();
  const rows=examples.filter(x=>editionOf(x)===$('edition').value);
  const machines=Array.from(new Set(rows.map(x=>x.arch)));
  configure($('machine'), machines.map(k=>[k,hosts[k]]));
  $('hardware').hidden=machines.length<2;
  const candidates=rows.filter(x=>x.arch===$('machine').value);
  configure($('workers'),candidates.map(x=>[String(metrics(x).workers),metrics(x).workers+'개']));
  show(candidates.find(x=>metrics(x).workers===Number($('workers').value)));
}
function updateCommand() {
  $('copied').textContent='';
  const edition=$('edition').value;
  const base='python3.12 -ISB prepare.pyz --edition '+edition+' --bundle "$PWD/../ubuntu-amd64.zip"';
  const install=$('install').checked ? ' --install-grader' : '';
  $('command').textContent='(\n  set -eu\n  umask 077\n  sha256sum --check SHA256SUMS\n  '+base+
    ' --verify-only\n  out="$HOME/autograde-test-@@target@@-'+edition+'-$(date +%Y%m%d-%H%M%S)"\n  '+
    base+install+' --workers '+$('workers').value+' --rehearse "$out"\n  printf "%s\\n" "$out/RESULT.html"\n)';
}
async function copy() {
  const command=$('command').textContent;
  try {
    await navigator.clipboard.writeText(command);
    if ($('command').textContent===command) $('copied').textContent='명령을 복사했습니다.';
  } catch {
    const range=document.createRange();
    range.selectNodeContents($('command'));
    window.getSelection().removeAllRanges();
    window.getSelection().addRange(range);
    $('copied').textContent='선택한 명령을 직접 복사하세요.';
  }
}
async function loadFile() {
  const file=$('load').files[0];
  reset();
  const id=readNumber;
  if (!file) return;
  $('message').textContent='수업 기록을 확인하고 있습니다.';
  let bytes;
  try {
    if (file.size>65536) throw new Error();
    bytes=await file.arrayBuffer();
  } catch {
    if (id!==readNumber) return;
    $('message').textContent='시험 결과 폴더의 64KB 이하 report.json을 다시 선택하세요.';
    $('message').className='error';
    return;
  }
  if (id!==readNumber) return;
  try {
    const raw=new TextDecoder('utf-8',{fatal:true}).decode(bytes);
    const row=parse(raw);
    show(row);
    updateCommand();
  } catch (err) {
    reset();
    $('message').className='error';
    $('message').textContent=err.constructor===Error ? err.message : '모의 수업 결과의 형식을 확인하고 다시 선택하세요.';
  }
}
$('limit').addEventListener('change',verdict);
$('print').addEventListener('click',()=>window.print());
for (const el of checks) el.addEventListener('change',observations);
if (examples.length) {
  for (const item of examples) validate(item,false);
  $('mode').textContent=examplesOnly ? '개발팀 측정 · 실습실 시험 별도' : '선택한 시험 PC · 모의 수업';
  $('summary').textContent='한 장비에서 합성 학생 20명이 100점 과제를 두 번씩 제출했습니다. 전송부터 학생 포털에서 점수를 읽기까지의 시간입니다. 브라우저 렌더링은 제외했습니다.';
  const editions=Array.from(new Set(examples.map(editionOf)));
  configure($('edition'),editions.map(k=>[k,names[k]]));
  for (const el of ['edition','workers','machine']) $(el).addEventListener('change',selectExample);
  selectExample();
} else {
  $('intake').hidden=false;
  $('load').addEventListener('change',loadFile);
  $('clear').addEventListener('click',()=>{reset();$('message').textContent='기록을 닫았습니다.';});
  $('install').addEventListener('change',updateCommand);
  for (const id of ['edition','workers']) $(id).addEventListener('change',()=>{
    reset();
    $('install').checked=false;
    updateCommand();
  });
  $('copy').addEventListener('click',copy);
  updateCommand();
}
