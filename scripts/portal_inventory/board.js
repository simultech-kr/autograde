"use strict";
const board = JSON.parse(document.getElementById('payload').textContent);
const fingerprint = '@@REVIEW@@';
const by = id => document.getElementById(id);
const all = selector => [...document.querySelectorAll(selector)];
const node = (tag, text, css) => {
  const el = document.createElement(tag);
  if (text != null) el.textContent = text;
  if (css) el.className = css;
  return el;
};
const rows = board.rows;
const keys = ['all','missing','version','source','extra'];
const labels = {all:'전체',...board.labels};
const types = {open:'미검토',followup:'추가 확인',compared:'근거 대조함'};
const pages = ['review','files','records'];
const small = matchMedia('(max-width:820px)');
const prefs = () => Object.fromEntries(rows.map(x => [x.id,'open']));
const os = id => id.replace('ubuntu-amd64','Ubuntu x86-64').replace('ubuntu-arm64','Ubuntu ARM64').replace('macos-arm64','macOS ARM64');
const env = id => os(id.replace('standard/','표준판 · ').replace('google/','Google 연동판 · '));
const platforms = row => [...new Set(row.targets.map(id=>os(id.split('/')[1])))].join(', ');
const link = (text,path) => {
  const a = node('a',text);
  a.href = path;
  a.target = '_blank';
  a.rel = 'noopener noreferrer';
  return a;
};
let states=prefs(), current=rows[0], topic='all', dirty=false, staged=null, reading=false, uploading=0;
let lastList=null, position=0;
const tabs = new Map();
function announce(text,error=false){
  by('status').classList.toggle('error',error);
  by('status').hidden=!text;
  by('status').textContent=text;
}
for (const key of keys) {
  const btn=node('button');
  btn.type='button';
  btn.append(node('span',labels[key]),node('b',key==='all'?rows.length:board.counts[key]));
  btn.onclick=()=>{topic=key; filterChanged();};
  by('topics').append(btn);
  tabs.set(key,btn);
}
function match(row){
  const q=by('find').value.toLowerCase().trim();
  return (topic==='all'||row.topic===topic) && (!by('filter').value||by('filter').value===states[row.id]) &&
    [row.title,row.declared,row.group,row.version,row.parent,row.summary,row.remaining,platforms(row),
      ...row.targets.map(env),...row.verified_archives.map(env)]
    .join(' ').toLowerCase().includes(q);
}
function update(){
  const counts=Object.fromEntries(Object.keys(types).map(k=>[k,rows.filter(r=>states[r.id]===k).length]));
  by('progress').textContent=dirty?'저장 필요':(rows.length-counts.open)+' / '+rows.length+' 기록';
  for(const id of ['progress','save']) by(id).dataset.dirty=String(dirty);
  by('save').setAttribute('aria-label',dirty?'기록 저장 · 저장하지 않은 변경 있음':'기록 저장');
  by('totals').replaceChildren();
  Object.entries(counts).forEach(([k,v])=>{
    const box=node('div',types[k]);box.append(node('b',v+'건'));by('totals').append(box);
  });
  by('next').disabled=!rows.some(r=>r!==current&&states[r.id]==='open'&&match(r));
}
function listing(){
  tabs.forEach((b,k)=>b.setAttribute('aria-pressed',String(k===topic)));
  const filtered=rows.filter(match);
  by('count').textContent=filtered.length+'건 표시';
  by('empty').hidden=filtered.length>0;
  const buttons=filtered.map(row=>{
    const button=node('button');
    button.type='button';button.dataset.id=row.id;
    if(current===row)button.setAttribute('aria-current','true');
    button.append(node('strong',row.title),node('small',row.group+' · '+(row.version||'독립 버전 미확인')+' · '+platforms(row)),
                  node('small',labels[row.topic]+' · '+types[states[row.id]]));
    button.onclick=()=>{
      position=window.scrollY;
      current=row; reading=true; lastList=row.id;
      all('#list button').forEach(b=>b.removeAttribute('aria-current'));
      button.setAttribute('aria-current','true');
      detail();
      if(small.matches) window.scrollTo(0,0);
      by('detail').focus({preventScroll:small.matches});
    };
    return button;
  });
  const old=by('list').scrollTop;
  by('list').replaceChildren(...buttons);
  by('list').scrollTop=old;
  update();
}
function related(row) {
  const box=node('details',null,'related');
  const rust=row.title.startsWith('@next/swc-');
  const name=rust?'Rust 구성 후보':row.title==='babel-packages'?'Babel 입력 패키지':'참고 자료';
  box.append(node('summary',name+' '+row.related.length+'건'));
  const warning=rust?'바이너리 경로에서 찾은 후보입니다. 실제 포함 범위는 공급자에게 확인하세요.':
    '빌드 입력, 이전 버전 또는 별도 출처의 자료입니다. 이 버전에 적용되는지 확인하세요.';
  box.append(node('p',warning,'muted'));
  const field=node('label','자료 검색');
  const input=node('input');input.type='search';input.placeholder='이름 또는 원문 미확인';input.autocomplete='off';
  field.append(input);
  const count=node('p',null,'muted');count.setAttribute('role','status');
  const list=node('section');list.tabIndex=0;list.setAttribute('aria-label',name);
  box.append(field,count,list);
  function show(){
    const q=input.value.trim().toLowerCase();
    const items=row.related.filter(e=>(e.name+' '+e.label).toLowerCase().includes(q));
    count.textContent=items.length?items.length+'건 표시':'일치하는 자료가 없습니다.';
    list.replaceChildren(...items.map(e=>{
      const line=node('div');line.append(node('strong',e.name),node('small',e.label));
      e.paths.forEach((p,i)=>line.append(link('자료 열기'+(e.paths.length>1?' '+(i+1):'')+' ↗',p)));
      if(!e.paths.length && Object.hasOwn(board.rust_drafts,e.name))
        line.append(link('영문 문의 초안 ↗',board.rust_drafts[e.name]));
      return line;
    }));
    list.scrollTop=0;
  }
  box.ontoggle=()=>{if(box.open)show();};
  input.oninput=show;
  return box;
}
function detail(){
  by('review').classList.toggle('reading',reading&&!!current);
  by('detail').hidden=!current;
  if(!current)return;
  const r=current;
  const head=node('h2',r.title);head.id='item-title';
  const info=by('item-info');
  const fields=[r.version?'버전 '+r.version:'독립 버전 미확인', r.declared?'표기 '+r.declared:'별도 표기 미확인'];
  if(r.parent)fields.push('상위 구성 '+r.parent);
  info.replaceChildren(node('div',r.group+' · '+labels[r.topic],'caption'),head,
    node('p',fields.join('  /  '),'muted'),node('p',r.summary));
  const todo=node('div',null,'todo');todo.append(node('h3','다음 확인 사항'),node('p',r.remaining));
  info.append(todo);
  const links=node('div',null,'actions');
  if(r.draft)links.append(link('문의 초안 열기 ↗',r.draft));
  r.notices.forEach((path,i)=>links.append(link((r.topic==='extra'?'동봉 파일':'고지 자료')+(r.notices.length>1?' '+(i+1):'')+' ↗',path)));
  links.append(link('근거 JSON ↗',r.path));
  info.append(links);
  const more=node('details');
  more.append(node('summary','검토 환경과 출처'),node('p',(r.topic==='extra'?'파일 확인 환경':'기존 검토 환경')+' · '+r.targets.map(env).join(', ')));
  if(r.comparison)more.append(node('p','아래 '+r.comparison+' 자료는 x86-64 비교용입니다. ARM64의 실제 파일 지문은 근거 JSON에서 확인하세요.','muted'));
  if(r.verified_archives.length)more.append(node('p','일치 파일 확인 · '+r.verified_archives.map(env).join(', ')));
  if (r.sources.length){
    const source=node('div',null,'actions');
    r.sources.forEach(p=>source.append(link(p.replace('reference/','')+' ↗',p)));
    more.append(source);
  }
  more.append(node('p','근거 파일 SHA-256','muted'),node('code',r.sha256));
  info.append(more);
  if(r.related.length)info.append(related(r));
  all('[name=check]').forEach(radio=>radio.checked=radio.value===states[current.id]);
  update();
}
function filterChanged(){
  current=rows.find(match)||null;reading=false;
  listing();detail();by('list').scrollTop=0;
}
by('find').oninput=filterChanged;
by('filter').onchange=filterChanged;
by('reset').onclick=()=>{topic='all';by('find').value='';by('filter').value='';filterChanged();by('find').focus();};
function back(){
  reading=false;
  if(!current||!match(current))current=rows.find(match)||null;
  listing();detail();
  const target=all('#list button').find(el=>el.dataset.id===lastList)||by('list').firstElementChild||by('reset');
  window.scrollTo(0,position);
  target.focus({preventScroll:true});
  const bounds=target.getBoundingClientRect();
  if(bounds.top<0||bounds.bottom>innerHeight)target.scrollIntoView({block:'center'});
}
by('back').onclick=back;
window.addEventListener('keydown',e=>{
  if(small.matches&&reading&&e.key==='Escape'&&!by('review').hidden)back();
});
all('[name=check]').forEach(radio=>radio.onchange=()=>{
  if(!current||!radio.checked)return;
  states[current.id]=radio.value;dirty=true;discard();announce('');
  const old=current;
  if(!small.matches&&!match(old)){
    current=rows.find(match)||null;
    detail();
    const target=current?by('detail'):by('reset');
    target.focus();
    announce(old.title+' · '+types[states[old.id]]+'로 기록했습니다. 선택한 조건에 맞는 목록을 갱신했습니다.');
  }
  listing();
});
by('next').onclick=()=>{
  const index=rows.indexOf(current);
  const next=rows.slice(index+1).concat(rows.slice(0,index)).find(r=>states[r.id]==='open'&&match(r));
  if(!next)return;
  current=next;lastList=next.id;reading=true;listing();detail();
  if(!small.matches)by('list').querySelector('[aria-current]').scrollIntoView({block:'nearest'});
  by('detail').focus();
  by('detail').scrollIntoView({block:'start'});
};
small.addEventListener('change',()=>{if(!small.matches&&current&&!match(current))filterChanged();});
function screen(){
  const key=pages.includes(location.hash.slice(1))?location.hash.slice(1):'review';
  for(const tab of pages)by(tab).hidden=tab!==key;
  all('nav a').forEach(a=>a.hash==='#'+key?a.setAttribute('aria-current','page'):a.removeAttribute('aria-current'));
  announce('');window.scrollTo(0,0);by('main').focus({preventScroll:true});
}
window.addEventListener('hashchange',screen);
all('nav a').forEach(a=>a.onclick=e=>{
  if(a.hash==='#review'&&!by('review').hidden&&reading&&small.matches){e.preventDefault();back();}
  else if(a.hash===location.hash){e.preventDefault();screen();}
});
for(const [id,info] of Object.entries(board.archives)){
  const box=node('details');
  box.append(node('summary',env(id)+' · '+info.members+'개'),node('p',info.path),node('code',info.sha256));
  by('archive-list').append(box);
}
by('fingerprint').textContent=board.field_sha256;
by('description').textContent='중복을 제외한 npm 패키지 '+board.package_counts.npm+'개와 Python wheel '+board.package_counts.wheel+
  '개를 확인했습니다. npm 잠금 경로 중 '+board.unobserved_npm+'개는 이번 파일 묶음에 없습니다.';
const drafts=new Map(rows.filter(r=>r.draft).map(r=>[r.draft,r.title]));
drafts.forEach((title,path)=>by('requests').append(link(title+' ↗',path)));
Object.entries(board.rust_drafts).forEach(([name,path])=>by('rust-requests').append(link(name+' ↗',path)));
const schema='autograde.evidence-notes.v1';
function download(body,type,ext){
  const url=URL.createObjectURL(new Blob([body],{type}));
  const a=node('a');a.download='Autograde-review-'+board.release+'.'+ext;a.href=url;
  document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),60000);
}
function save(){
  download(JSON.stringify({schema,release:board.release,fingerprint,states,production_approved:false},null,2)+'\n',
    'application/json','json');
  dirty=false;update();announce('기록을 저장하도록 요청했습니다. 브라우저의 다운로드 목록에서 JSON 파일을 확인하세요.');
}
by('save').onclick=by('download').onclick=save;
by('csv').onclick=()=>{
  function cell(v){
    let s=String(v).replace(/[\r\n\t]/g,' ');
    if(/^\s*[=+\-@]/.test(s))s="'"+s;
    return '"'+s.replaceAll('"','""')+'"';
  }
  const data=[['배포판','검토 항목','구분','이름','버전','환경','검토 기록','남은 일','근거 파일'],
    ...rows.map(r=>[board.release,labels[r.topic],r.group,r.title,r.version||'독립 버전 미확인',r.targets.map(env).join(', '),types[states[r.id]],r.remaining,r.path])];
  download('\uFEFF'+data.map(r=>r.map(cell).join(',')).join('\r\n')+'\r\n','text/csv;charset=utf-8','csv');
  announce('전체 항목의 CSV 저장을 요청했습니다. 검토를 이어가려면 JSON도 저장하세요.');
};
function discard(){
  uploading++;staged=null;by('load').value='';by('preview').hidden=true;
}
function exact(obj,keys){
  return obj!==null&&typeof obj==='object'&&!Array.isArray(obj)&&Object.keys(obj).length===keys.length&&keys.every(k=>Object.hasOwn(obj,k));
}
by('load').onchange=async e=>{
  const file=e.target.files[0];discard();announce('');
  if(!file)return;
  const turn=uploading;
  try{
    if(file.size>32000||!file.size)throw Error();
    const data=JSON.parse(await file.text());
    if(turn!==uploading)return;
    if(!exact(data,['schema','release','fingerprint','states','production_approved'])||
      data.schema!==schema||data.release!==board.release||data.fingerprint!==fingerprint||
      data.production_approved!==false||!exact(data.states,rows.map(r=>r.id))||
      !Object.values(data.states).every(s=>typeof s==='string'&&Object.hasOwn(types,s)))throw Error();
    staged=data.states;
    const changed=rows.filter(r=>states[r.id]!==staged[r.id]).length;
    by('changes').textContent=changed+'개 항목이 달라집니다. '+(dirty?'저장하지 않은 변경 사항이 있습니다. ':'')+'교체하면 현재 기록을 덮어씁니다.';
    by('preview').hidden=false;by('cancel').focus();
  }catch{
    if(turn===uploading){
      announce('기록을 열 수 없습니다. 같은 배포 자료에서 저장한 JSON을 선택하세요. 현재 기록은 유지됩니다.',true);
      by('status').scrollIntoView({block:'center'});
    }
  }
};
by('cancel').onclick=()=>{discard();by('load').focus();};
by('apply').onclick=()=>{
  if(!staged)return;
  states=staged;dirty=false;discard();filterChanged();
  announce('기록을 불러왔습니다. 검토 목록에서 적용된 상태를 확인하세요.');
  by('status').scrollIntoView({block:'center'});
};
window.addEventListener('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue=true;}});
filterChanged();screen();
