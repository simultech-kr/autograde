'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const {webcrypto,createHash} = require('node:crypto');
const {readFileSync} = require('node:fs');
const {resolve} = require('node:path');
const {runInNewContext} = require('node:vm');
const source = readFileSync(resolve(__dirname, '../../src/autograde/workshops/semester/reconcile.js'), 'utf8');
const {compare} = runInNewContext(source + '\nSemesterCheck', {crypto:webcrypto, TextDecoder, TextEncoder});
const digest = value => createHash('sha256').update(value).digest('hex');
const encoded = value => Buffer.from(JSON.stringify(value)+'\n');
const hash = 'sha256:' + digest('print(7)');
const asOf = '2026-10-31T02:03:04.000000Z', received = '2026-10-31T00:00:00.000030Z';
const key = '학생 １', directory = 'students/submission-'+digest(key).slice(0,12);
const folder = directory+'/lab-1-'+digest('lab 1').slice(0,12)+'-v2';
const path = folder+'/nested/main.py';
const metadata = {size:8,sha256:hash};
const column = {assignment_key:'lab 1',title:'@정산',assignment_id:'A2',release_id:'R2',
                max_score:120,rubric_version:'rubric'};
const latest = {submission_id:'S3',received_at:asOf,state:'accepted',status:'제출 접수',has_receipt:true};
const cell = {assignment_key:'lab 1',assignment_id:'A1',title:'수정 전 과제',release_id:'R1',max_score:100,
              status:'결과 공개',state:'published',has_receipt:true,score:60,source_digest:'sha256:'+digest('source'),
              submission_id:'S2',receipt_id:'private-receipt',received_at:received,version:2,needs_review:true,
              latest,directory:folder};
const row = {student_key:key,name:'\t=1,"줄\n바꿈"',active:false,total:60,total_max:100,
             review_count:1,directory,cells:[cell]};
const manifest = {schema:'autograde.semester-submissions.v1',policy:'best',as_of:asOf,course_key:'class',
                  snapshot_id:digest('snapshot'),assignments:[column],students:[row],review_count:1,review_students:1,
                  file_inventory:{schema:'autograde.semester-files.v1',files:[{path,...metadata}]}};
const header = '\ufeff수업 식별자,기준 ID,기준 시각 (UTC),반영 기준,학번,이름,수강 상태,' +
  ['점수','배점','상태','제출 ID','최신 접수 상태','최신 접수 ID','점검 필요'].map(v=>"'@정산 [lab 1] "+v).join(',') +
  ',점검 건수,총점,총배점\r\n';
const student = ['class',manifest.snapshot_id,asOf,'공개 최고점',key,'"\u0027\t=1,""줄\n바꿈"""','이전 수강생'].join(',')+',';
const body = '60.0,100.0,결과 공개,S2,제출 접수,S3,예,1,60.0,100.0\r\n';
const csv = Buffer.from(header+student+body);
const expected = {policy:'best',students:1,assignments:1,submissions:1,files:1,review:1,missing:0,unscored:0,
                  earlier:1,unsettled:0,emptySubmissions:0,noPoints:0,verified:true};

function bundle(edit=()=>{}) {
  const doc = structuredClone(manifest);
  edit(doc,doc.students[0].cells[0]);
  return {manifest:encoded(doc),csv,files:new Map([[path,metadata]]),directories:new Set([directory,folder,folder+'/nested'])};
}
async function expectTotals(a, changes={}) {
  const totals = await compare(a.csv,a);
  assert.deepEqual({...totals},{...expected,...changes});
}
async function fail(a, code='manifest', input=a.csv) {
  await assert.rejects(compare(input,a), e => e.message===code);
}

test('older release, pending latest, differing max, protected CSV and former student disclose counts only', async()=>{
  await expectTotals(bundle());
  await expectTotals(bundle(doc=>delete doc.file_inventory),{verified:false});
  await fail(bundle(),'pair',Buffer.from(csv.toString().replace('최고점','latest')));
  const missing = bundle();
  missing.files.clear();
  await fail(missing,'missing');
  await assert.rejects(compare(csv,bundle(),{aborted:true}),e=>e.message==='cancelled');
});

test('independently changed scores, dates, headers, IDs and spreadsheet escaping do not match the manifest', async()=>{
  for (const [old,changed] of [['S2','S4'],['S3','S7'],['이전 수강생','수강 중'],['60.0','6e1'],['60.0',''],
    ["'@정산",'@정산'],["'\t",'\t'],['\n바꿈','바꿈'],['예,1','예,2'],['\ufeff',''],[asOf,received],
    ['\r\n','\n'],['점검 건수','총점'],[manifest.snapshot_id,digest('other')],['공개 최고점','최신 제출']]) {
    const a = bundle();
    a.csv=Buffer.from(csv.toString().replace(old,changed));
    await fail(a,'grades');
  }
  const a=bundle();
  a.csv=Buffer.concat([csv,csv]);
  await fail(a,'grades');
});

test('submission selection, pending review and totals must be consistent within the manifest', async()=>{
  for (const edit of [
    d => d.review_count=2, d=>d.review_students=0, d=>d.students[0].total=0,
    d=>d.students[0].total_max=120, d=>d.students[0].review_count=0,
    d=>d.policy='latest', d=>d.policy='constructor', d=>d.assignments.push(column),
    d=>d.as_of='2026-10-32T02:03:04.000000Z', d=>d.schema='unknown',
    (d,c)=>c.latest=null, (d,c)=>c.latest.status='결과 공개', (d,c)=>c.needs_review=false,
    (d,c)=>c.receipt_id=null, (d,c)=>c.source_digest='invalid', (d,c)=>c.has_receipt=false,
    (d,c)=>c.version=2.3, (d,c)=>c.score=-1, (d,c)=>c.score=101, (d,c)=>c.score=null,
    (d,c)=>c.assignment_key='wrong key', (d,c)=>c.latest.submission_id=c.submission_id,
  ]) await fail(bundle(edit));
  await fail(bundle((d,c)=>c.version=3),'source');
  await fail(bundle(d=>d.students[0].student_key='another'),'source');
});

test('reject altered file lists, orphan paths, missing folders and content changes without exposing paths',async()=>{
  for (const edit of [
    a=>a.files.set(path,{...metadata,size:0}),
    a=>a.files.set(path,{...metadata,sha256:'sha256:'+digest('!')}),
    a=>a.files.set(folder+'/another.py',metadata),
    a=>a.directories.add(directory+'/other-v1'),
    a=>a.files.set('students/another/private/source.py',metadata)
  ]) {
    const a=bundle();edit(a);await fail(a,'source');
  }
  const orphan=bundle();orphan.directories.delete(directory);
  await fail(orphan,'missing');
  const dropped=bundle(d=>d.file_inventory.files.push({path:folder+'/x',...metadata}));
  await fail(dropped,'missing');
  await fail(bundle(d=>d.file_inventory=null));
  await fail(bundle(d=>d.file_inventory.files.push({...d.file_inventory.files[0]})));
  await fail(bundle(d=>d.file_inventory.schema='wrong-version'));
});

test('JSON duplicates (including escaped keys), invalid UTF-8 and excessive nesting fail closed', async()=>{
  for (const unreadable of [
    Buffer.from('{"private-student":'),
    Buffer.from([0xff]),
    Buffer.from(manifestString().replace('"policy":','"pol\\u0069cy":"best","policy":')),
    Buffer.from(manifestString().replace('"version":','"version":2,"version":')),
    Buffer.from(manifestString().replace('"version":','"__proto__":{"bad":true},"version":'))
  ]) await fail({...bundle(),manifest:unreadable});
  function manifestString(){ return JSON.stringify(manifest); }
  await fail({...bundle(),manifest:Buffer.from('['.repeat(24)+']'.repeat(24))},'limits');
});

test('unsubmitted, ungraded, no published score and incomparable attempts are distinct from zero',async()=>{
  for (const [state,status,last] of [['unsubmitted','미제출',null],
        ['no_published_score','공개 점수 없음 · 제출 접수',latest],
        ['incomparable','배점·채점 기준이 달라 비교 확인 필요',latest]]) {
    const review=Number(!!last);
    const a=bundle((d,c)=>{
      Object.assign(c,{assignment_id:'A2',release_id:'R2',title:'@정산',version:null,received_at:null,has_receipt:false,
        score:null,source_digest:null,submission_id:null,receipt_id:null,directory:null,max_score:120,
        state,status,latest:last,needs_review:!!last});
      Object.assign(d.students[0],{total:null,total_max:120,review_count:review});
      d.review_count=d.review_students=review;
      d.file_inventory.files=[];
    });
    a.files.clear();a.directories=new Set([directory]);
    a.csv=Buffer.from(header+student+['',120,status,'',last?.status||status,last?.submission_id||'',last?'예':'',review,'',120].join(',')+'\r\n');
    await expectTotals(a,{review,submissions:0,files:0,missing:1-review,unscored:1,earlier:0,unsettled:1});
  }
  const a=bundle((d,c)=>{
    c.score=0;d.students[0].total=0;d.policy='latest';
    c.latest={...latest,submission_id:c.submission_id,state:'published',status:'결과 공개',received_at:c.received_at};
    c.needs_review=false;
    d.review_count=d.review_students=d.students[0].review_count=0;
  });
  a.csv=Buffer.from(header+student.replace('공개 최고점','최신 제출')+'0.0,100.0,결과 공개,S2,결과 공개,S2,,0,0.0,100.0\r\n');
  await expectTotals(a,{policy:'latest',review:0,earlier:0});
});

test('fractional marks preserve Python CSV notation and the correctly rounded total', async()=>{
  const scores = [0.1,0.2,0.3,1e-5];
  const tokens = ['0.1','0.2','0.3','1e-05'];
  const columns = [], values = [];
  const a=bundle((doc,c)=>{
    doc.assignments=[];doc.students[0].cells=[];doc.file_inventory.files=[];
    for (const [i,score] of scores.entries()) {
      const assignment_key = 'k'+i;
      const subdir = directory+'/'+assignment_key+'-'+digest(assignment_key).slice(0,12)+'-v2';
      const entry={...c,assignment_key,score,directory:subdir,submission_id:'S'+i,
                   receipt_id:'RC'+i,latest:{...latest,submission_id:'pending'+i},
                   assignment_id:'A'+i,release_id:'r'+i,title:column.title};
      doc.assignments.push({...column,assignment_key,max_score:100,assignment_id:entry.assignment_id,
                            release_id:entry.release_id});
      doc.students[0].cells.push(entry);
      doc.file_inventory.files.push({...metadata,path:subdir+'/main.py'});
      columns.push(header.split('수강 상태,')[1].split(',점검 건수')[0].replaceAll('lab 1', assignment_key));
      values.push([tokens[i],'100.0','결과 공개','S'+i,'제출 접수','pending'+i,'예'].join(','));
    }
    doc.review_count=4;
    Object.assign(doc.students[0],{review_count:4,total:0.60001,total_max:400});
  });
  a.directories=new Set([directory]);a.files.clear();
  const parsed=JSON.parse(a.manifest);
  for (const item of parsed.file_inventory.files) {
    a.directories.add(item.path.slice(0,-8));
    a.files.set(item.path, metadata);
  }
  a.csv=Buffer.from(header.split('수강 상태,')[0]+'수강 상태,'+columns.join(',')+',점검 건수,총점,총배점\r\n'+
                    student+values.join(',')+',4,0.60001,400.0\r\n');
  await expectTotals(a,{assignments:4,submissions:4,files:4,review:4,earlier:4});
  parsed.students[0].total+=Number.EPSILON;
  await fail({...a,manifest:encoded(parsed)});
});

test('empty assignment selection has blank totals even when total possible marks are zero', async()=>{
  const a=bundle(d=>{
    d.assignments=[];
    d.review_students=d.review_count=0;
    Object.assign(d.students[0],{cells:[],total:null,total_max:0,review_count:0});
    d.file_inventory.files=[];
  });
  a.csv=Buffer.from(header.split('수강 상태,')[0]+'수강 상태,점검 건수,총점,총배점\r\n'+student+'0,,0.0\r\n');
  a.files.clear();a.directories=new Set([directory]);
  await expectTotals(a,{assignments:0,submissions:0,files:0,review:0,earlier:0,unsettled:1});
});

test('empty receipts require the version folder and an explicit inventory, including a mixed submission set',async()=>{
  const a=bundle(d=>{d.file_inventory.files=[];});
  a.files.clear();a.directories=new Set([directory,folder]);
  await expectTotals(a,{files:0,emptySubmissions:1});
  a.directories.delete(folder);
  await fail(a,'missing');
  const old=bundle(d=>delete d.file_inventory);
  old.files.clear();
  await fail(old,'missing');
  const lost=bundle();
  lost.files.clear();
  await fail(lost,'missing');
  const secondDir='students/s2-'+digest('s2').slice(0,12);
  const secondFolder=folder.replace(directory,secondDir);
  const mixed=bundle(d=>{
    const another=structuredClone(d.students[0]);
    another.student_key='s2';
    another.directory=secondDir;
    Object.assign(another.cells[0],{directory:secondFolder,submission_id:'S4',receipt_id:'other'});
    another.cells[0].latest.submission_id='S5';
    d.students.push(another);
    d.review_students=d.review_count=2;
  });
  mixed.directories.add(secondDir);mixed.directories.add(secondFolder);
  mixed.csv=Buffer.from(header+student+body+student.replace(key,'s2')+body.replace('S2','S4').replace('S3','S5'));
  await expectTotals(mixed,{students:2,submissions:2,earlier:2,review:2,emptySubmissions:1});
});

test('zero-point ungraded exercises preserve blank grades but scored cells need a positive maximum',async()=>{
  const a=bundle((d,c)=>{
    d.policy='latest';
    d.assignments[0].max_score=0;
    Object.assign(c,latest,{score:null,max_score:0,assignment_id:'A2',release_id:'R2',title:column.title});
    Object.assign(d.students[0],{total_max:0,total:null});
  });
  a.csv=Buffer.from(header+student.replace('공개 최고점','최신 제출')+',0.0,제출 접수,S3,제출 접수,S3,예,1,,0.0\r\n');
  await expectTotals(a,{policy:'latest',noPoints:1,earlier:0,unscored:1,unsettled:1});
  const invalid=JSON.parse(a.manifest);
  invalid.assignments[0].max_score=-1;
  await fail({...a,manifest:encoded(invalid)});
  const graded=bundle((d,c)=>{
    d.assignments[0].max_score=0;
    Object.assign(c,{score:0,max_score:0});
    Object.assign(d.students[0],{total_max:0,total:0});
  });
  graded.csv=Buffer.from(header+student+body.replaceAll('100.0','0.0').replaceAll('60.0','0.0'));
  await fail(graded);
  const revised=bundle(d=>{d.assignments[0].max_score=0;});
  await expectTotals(revised,{noPoints:1});
});
