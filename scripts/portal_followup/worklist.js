// The release and all local destinations come from the pinned index.
const workFilters = new Map();
function addFilter(id,label,test){
 scopes.cases[id]=label;
 workFilters.set(id,test);
}
// Keep "missing" as a receipt state distinct from the original rights topic.
delete scopes.cases.missing;
addFilter('topic-missing',topics.missing,r=>r.topic==='missing');
addFilter('own','자체 서버 변경',r=>!!r.first_party);
if(review){
 for(const id of ['missing','received','needs-info'])addFilter(id,states[id],r=>tag(r)===id);
}
const teams = [...new Set(index.cases.map(row=>row.worklist.team))].sort();
teams.forEach((team,i)=>addFilter('team-'+i,team,r=>r.worklist.team===team));
function briefIntro(){
 by('summary').textContent = review?'검토 필요 '+review.pending.length+'건':'검토 요청서 '+index.summary.briefs+'건';
 by('why').textContent = review?'확인 범위에서 회신 상태를 선택하고 필요한 항목만 저장하세요.':'담당자나 배포 파일로 목록을 좁히세요. 항목을 열면 요청서와 대조할 원본을 볼 수 있습니다.';
}
function caseFiles(r){
 const own=r.first_party;
 heading('권장 담당 · '+r.worklist.team);
 actions([['검토 요청서 열기',r.worklist.path]]);
 if(!own)return;
 heading(own.previous+' 이후 달라진 파일');
 note('두 판의 버전 표기는 '+r.version+'으로 같습니다. 아래 파일이 바뀌었고 나머지 '+own.unchanged+'개는 동일합니다.');
 const changes=node('ul');
 for(const path of [...own.changed,...own.metadata])changes.append(node('li',node('code',path)));
 by('body').append(changes,node('p','이전 판 wheel의 SHA-256'),node('code',own.previous_sha256),
                   node('p','현재 판 wheel의 SHA-256'),node('code',r.sha256));
 actions([['파일별 비교 기록',own.proof]]);
}

const saveList=node('button','현재 목록 CSV 저장');
saveList.type='button';
saveList.id='save-list';
saveList.setAttribute('aria-describedby','count');
const exportBar=by('batch').parentElement;
exportBar.classList.add('export-bar');
exportBar.append(saveList);
const applied=r=>index.profiles.filter(p=>p.cases.includes(r.id)).map(p=>device(p.key)).join(' / ');
// Select only public inventory fields and the state label, never response metadata.
const columns={
 cases:[
  ['항목 ID',r=>r.id],['구성요소',titleOf],['버전',r=>r.version||'미확인'],
  ['검토 상태',r=>review?states[tag(r)]:'미적용'],['권장 담당',r=>r.worklist.team],
  ['검토 범위',r=>basis[r.archive_scope]],['지문 대상',r=>r.basis.path],['SHA-256',r=>r.sha256],
  ['적용 대상',applied],['남은 질문',r=>r.additional?.remaining||r.remaining],['요청서',r=>r.worklist.path]
 ],
 packages:[
  ['패키지',r=>r.name],['버전',r=>r.version],['SHA-256',r=>r.sha256],['대조 방법',r=>reasons[r.basis]],
  ['증명',att],['적용 대상',r=>r.targets.map(device).join(' / ')]
 ],
 profiles:[
  ['배포 대상',r=>device(r.key)],['원본 ZIP',r=>r.file],['SHA-256',r=>r.sha256],
  ['외부 패키지 수',r=>r.archives],['검토 항목 수',r=>r.cases.length],['검토 필요',r=>review?todo(r):'미적용']
 ]
};
function csvCell(value){
 const text=String(value??'').replace(/[\u0000-\u001f\u007f]/g,' ').trim();
 const literal=/^[=+\-@＝＋－＠]/u.test(text)?"'"+text:text;
 return '"'+literal.replaceAll('"','""')+'"';
}
let exporting=false;
function offerExport(rows){
 saveList.disabled=exporting||!rows.length;
 const tab=mode;
 saveList.onclick=()=>{
  if(exporting||!rows.length)return;
  const fields=columns[tab];
  const records=[['판',...fields.map(([label])=>label)],
                 ...rows.map(row=>[index.release,...fields.map(([,get])=>get(row))])];
  const csv=records.map(values=>values.map(csvCell).join(',')+'\r\n').join('');
  const url=URL.createObjectURL(new Blob(['\ufeff',csv],{type:'text/csv;charset=utf-8'}));
  const a=node('a');
  a.href=url;
  a.download='Autograde-'+index.release+'-'+tab+'.csv';
  document.body.append(a);
  exporting=true;
  saveList.disabled=true;
  try{a.click()}finally{
   a.remove();
   setTimeout(()=>URL.revokeObjectURL(url),3000);
   // Ignore double-clicks, even if the tab or filter changes between them.
   setTimeout(()=>{
    exporting=false;
    saveList.disabled=!by('list').querySelector('button.line');
   },350);
  }
 };
}
