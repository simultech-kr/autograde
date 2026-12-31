import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {createRequire} from "node:module";
import {dirname, resolve} from "node:path";
import {fileURLToPath} from "node:url";
import {JSDOM} from "jsdom";
import {act, createElement, type ComponentType} from "react";
import ts from "typescript";
import {StudentContractError, parseRecordPage, recordsPath, type CourseData, type Receipt, type RecordQuery} from "../src/features/student/model.ts";
import {allowedStudentPath, studentRequest} from "../src/features/student/client.ts";
import type {WebReceipt} from "../src/features/student/webSubmission.ts";
import {criterionVerdict, fetchMaterial, parseMaterialCatalog, parseSubmissionFeedback, type FeedbackCriterion, type MaterialItem} from "../src/features/student/workbench.ts";

const course = "come2201", student = "20260001", stamp = "2026-11-15T02:00:00Z";
const material = (): MaterialItem => ({id:"mat_one",kind:"material",title:"개별 피드백",filename:"20260001.pdf",format:"pdf",size_bytes:4,updated_at:stamp,opens_at:stamp,closes_at:"2026-12-01T02:00:00Z",availability:"open",revision:3,file_revision:2,edition:1,instructions:"파일을 확인하세요.",change_note:"설명 수정",requested:false,download_path:`/student/api/course/${course}/materials/mat_one/download`});
const feedback = () => ({ok:true,result:{schema_version:1,student_key:student,course_key:course,assignment_id:"a1",submission_id:"bsub_one",feedback_available:true,result:{submission_id:"bsub_one",state:"published",published_at:stamp,score:3,max_score:10,rubric:{compile:{score:3,max_score:3,status:"passed",feedback:"컴파일 성공"},output:{score:0,max_score:7,status:"failed",feedback:"줄바꿈이 다릅니다.",hint:"마지막 개행을 추가하세요.",path:"main.cpp",line:12}},diagnostics:[]}}});
const parseFeedback = (value:unknown) => parseSubmissionFeedback(value,course,student,"bsub_one","a1");

test("material catalog binds file metadata and download endpoint to the current course",()=>{
  const parsed=parseMaterialCatalog({items:[material()],truncated:false},course)!;
  assert.equal(parsed.items[0].download_path,material().download_path);
  assert.equal(parseMaterialCatalog(undefined,course),undefined);
  const closed={...material(),availability:"closed",filename:null,size_bytes:null,download_path:null};
  assert.equal(parseMaterialCatalog({items:[closed],truncated:false},course)!.items[0].availability,"closed");
  for(const patch of [{download_path:"https://evil.test/download"},{download_path:"/student/api/course/other/materials/mat_one/download"},{filename:"../secret.pdf"},{filename:"C:\\secret.pdf"},{size_bytes:26*1024*1024},{availability:"scheduled"},{revision:0},{kind:"exam",format:"zip"}]) {
    assert.throws(()=>parseMaterialCatalog({items:[{...material(),...patch}],truncated:false},course),StudentContractError);
  }
  assert.throws(()=>parseMaterialCatalog({items:[material(),material()],truncated:false},course),StudentContractError);
});

test("learner-facing feedback keeps instructor titles and humanizes generated test IDs",()=>{
  const value = feedback();
  const rubric = {case_4:{}, case_1:{title:"case_1"}, case_7:{title:"빈 입력 처리"}, compile:{}, execution:{}, 출력형식:{}};
  const result = parseFeedback({ok:true,result:{...value.result,result:{...value.result.result,rubric}}});
  assert.deepEqual(result.criteria.map(row=>row.title),["평가 항목 4","평가 항목 1","빈 입력 처리","컴파일","프로그램 실행","출력형식"]);
});

test("feedback rejects mismatched students, submissions, assignments and unpublished payloads",()=>{
  const result=parseFeedback(feedback());
  assert.equal(result.criteria.length,2);assert.equal(result.criteria[1].location,"main.cpp:12");
  for(const patch of [{student_key:"20269999"},{course_key:"other"},{submission_id:"bsub_other"},{assignment_id:"a2"},{feedback_available:false}]) {
    const value=feedback();assert.throws(()=>parseFeedback({...value,result:{...value.result,...patch}}),StudentContractError);
  }
  for(const state of ["queued","graded","failed"]) {const value=feedback();value.result.result.state=state;assert.throws(()=>parseFeedback(value),StudentContractError);}
  const scoreOnly=feedback();scoreOnly.result.feedback_available=false;scoreOnly.result.result.rubric={} as typeof scoreOnly.result.result.rubric;
  assert.equal(parseFeedback(scoreOnly).criteria.length,0);
});

test("criterion status never turns a lower score or blocked evaluation into success",()=>{
  const base:FeedbackCriterion={key:"test",title:"테스트",score:2,max_score:5,status:"passed",feedback:"",hint:""};
  assert.deepEqual(criterionVerdict(base),{status:"partial",label:"부분 충족 · 수정 필요 · 점수·판정 확인 필요",mismatch:true,needsWork:true,rank:0});
  assert.equal(criterionVerdict({...base,status:"blocked",score:0}).status,"blocked");
  assert.equal(criterionVerdict({...base,status:undefined,score:null,max_score:null}).status,"unknown");
  assert.equal(criterionVerdict({...base,score:5}).status,"passed");
});

test("download posts only CSRF and revisions, verifies type/size, and preserves the page",async()=>{
  const file=material();let calls=0;
  const fetcher=(async(path:RequestInfo|URL,options?:RequestInit)=>{
    calls++;assert.equal(path,file.download_path);assert.equal(options?.method,"POST");assert.equal(options?.credentials,"same-origin");assert.equal(options?.redirect,"error");
    const fields=new URLSearchParams(String(options?.body));assert.deepEqual(Object.fromEntries(fields),{csrf:"proof",revision:"3",file_revision:"2"});
    return new Response("%PDF",{headers:{"Content-Type":"application/pdf","Content-Length":"4"}});
  }) as typeof fetch;
  const blob=await fetchMaterial(file,course,"proof",new AbortController().signal,fetcher);
  assert.equal(await blob.text(),"%PDF");assert.equal(calls,1);
  for(const response of [new Response("login",{headers:{"Content-Type":"text/html"}}),new Response("%PDFmore",{headers:{"Content-Type":"application/pdf"}}),new Response("%P",{headers:{"Content-Type":"application/pdf"}})]) {
    await assert.rejects(fetchMaterial(file,course,"proof",new AbortController().signal,async()=>response),StudentContractError);
  }
  await assert.rejects(fetchMaterial(file,course,"proof",new AbortController().signal,async()=>new Response("",{status:409})),/자료가 수정되었습니다/);
  const cancelled=new AbortController();cancelled.abort();
  await assert.rejects(fetchMaterial(file,course,"proof",cancelled.signal,fetcher));
});

type Panel = "StudentScores"|"StudentMaterials"|"StudentRecords";
function loadComponent(name:Panel):ComponentType<{data:CourseData}> {
  const require=createRequire(import.meta.url),cache=new Map<string,{exports:unknown}>();
  function load(path:string):unknown {
    if(cache.has(path))return cache.get(path)!.exports;
    if(path.endsWith(".css"))return {default:new Proxy({}, {get:(_target,key)=>key}),__esModule:true};
    const module={exports:{}};cache.set(path,module);
    const javascript=ts.transpileModule(readFileSync(path,"utf8"),{compilerOptions:{jsx:ts.JsxEmit.ReactJSX,module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,esModuleInterop:true}}).outputText;
    new Function("require","module","exports",javascript)((specifier:string)=>specifier.startsWith(".")?load(resolve(dirname(path),/\.(tsx?|css)$/.test(specifier)?specifier:`${specifier}.ts`)):require(specifier),module,module.exports);
    return module.exports;
  }
  return (load(fileURLToPath(new URL(`../src/features/student/${name}.tsx`,import.meta.url))) as Record<string,ComponentType<{data:CourseData}>>)[name];
}
const receipt:Receipt={submission_id:"bsub_one",assignment_id:"a1",title:"출력 실습",assignment_key:"lab01",received_at:stamp,state:"published",code_version:"a".repeat(64),score:3,max_score:10,published_at:stamp,version:2,previous_best_id:"bsub_old",previous_best_score:9,previous_best_max_score:10,previous_best_at:"2026-11-14T02:00:00Z"};
const data=():CourseData=>({student_key:student,course:{course_key:course,name:"설계 실습",code:course,section:"01"},csrf:"proof",server_time:stamp,api_base_url:"https://example.test:20000",links:{assignments:`/courses/${course}/assignments`},overview:{assignments:[{assignment_id:"a1",assignment_key:"lab01",title:"출력 실습",opens_at:null,due_at:null,accepted_at:null}],latest:[{...receipt}],history:[{...receipt}],history_truncated:false,latest_truncated:false,assignments_truncated:false,limit:100},materials:{items:[material()],truncated:false},gradebook:{publication_id:"gbook_one",title:"중간 평가",published_at:stamp,version:1,items:[{key:"mid",label:"중간고사",value:85}]}});

async function mount(name:Panel, initial:CourseData, fetcher:typeof fetch,
                     options: {webReceipt?:WebReceipt; stale?:boolean; onDenied?:()=>void; background?:boolean} = {}) {
  const dom=new JSDOM("<!doctype html><div id='root'></div>",{url:"https://example.test/app/student",pretendToBeVisual:true}),originals=new Map<string,PropertyDescriptor|undefined>();
  const bind=(key:string,value:unknown)=>{originals.set(key,Object.getOwnPropertyDescriptor(globalThis,key));Object.defineProperty(globalThis,key,{configurable:true,writable:true,value});};
  Object.defineProperty(dom.window.document,"visibilityState",{value:"visible"});dom.window.document.hasFocus=()=>true;
  for(const [key,value]of Object.entries({window:dom.window,document:dom.window.document,navigator:dom.window.navigator,HTMLElement:dom.window.HTMLElement,IS_REACT_ACT_ENVIRONMENT:true,fetch:fetcher}))bind(key,value);
  const {createRoot}=await import("react-dom/client"),root=createRoot(dom.window.document.getElementById("root")!),Component=loadComponent(name);
  await act(async()=>root.render(createElement(Component,{data:initial,...options})));
  return {document:dom.window.document,
    async click(text:string){const button=Array.from(dom.window.document.querySelectorAll("button")).find(node=>node.textContent===text);assert.ok(button,`button: ${text}`);await act(async()=>button.click());},
    async render(next:CourseData){await act(async()=>root.render(createElement(Component,{data:next,...options})));},
    async dispose(){await act(async()=>root.unmount());dom.window.close();for(const [key,descriptor]of originals){if(descriptor)Object.defineProperty(globalThis,key,descriptor);else Reflect.deleteProperty(globalThis,key);}}
  };
}

const webReceipt:WebReceipt={student_key:student,course_key:course,assignment_id:"a1",submission_id:"bsub_one",received_at:stamp,replayed:false};
function latestAttempt() {
  const info=data();
  info.assignment_scope="a1";
  info.overview.latest[0].feedback_policy="details_allowed";
  return info;
}

const recordHash = "f".repeat(64);
const archive = () => {
  const info = data();
  info.overview.assignments_truncated = true;
  return info;
};
const archiveResponse = () => ({ok:true,result:{
  student_key:student, course_key:course, server_time:stamp, csrf:"proof", schema_version:1,
  kind:"assignments", page:1, page_size:20, total:21, version:recordHash, assignment_id:null,
  assignments:Array.from({length:20},(_,i)=>({...data().overview.assignments[0], assignment_id:"a"+(i+1), has_submission:!i})),
  latest:[{...receipt}], history:[],
}});

test("student record URLs permit bounded reads and no extra selectors or writes",async()=>{
  const query:RecordQuery = {kind:"history",assignment:"a1",page:2,version:recordHash};
  const path = recordsPath(course,query);
  assert.equal(path,"/student/api/course/come2201/records?kind=history&assignment=a1&page=2&version="+recordHash);
  assert.equal(allowedStudentPath(path),true);
  for(const patch of [{page:0},{page:1.5},{page:1e9},{assignment:"&student=other"},{version:undefined},
    {version:"F".repeat(64)},{kind:"assignments" as const}])
    assert.throws(()=>recordsPath(course,{...query,...patch}),StudentContractError);
  for(const suffix of ["&student_key=other","&page=3","&assignment=a1","#extra","&csrf=value"])
    assert.equal(allowedStudentPath(path+suffix),false);
  await assert.rejects(studentRequest(path,{},undefined,async()=>assert.fail("unexpected write")),StudentContractError);
});

test("pages reject another seat, duplicate receipts, changed revisions and unrelated records",()=>{
  const {result} = archiveResponse();
  const query:RecordQuery={kind:"assignments",page:1,version:recordHash};
  const parse=(patch:object)=>parseRecordPage({ok:true,result:{...result,...patch}},archive(),query);
  assert.equal(parse({}).assignments.length,20);
  for(const patch of [{student_key:"other"},{course_key:"other"},{csrf:"old"},{page:2},{version:"b".repeat(64)},
    {total:19},{latest:[]},{latest:[receipt,receipt]}, {latest:[{...receipt,assignment_key:"other"}]},
    {assignments:result.assignments.map(()=>result.assignments[0])}]) assert.throws(()=>parse(patch),StudentContractError);
  const history = (items:Receipt[]) => parseRecordPage({ok:true,result:{...result,kind:"history",assignment_id:"a1",
    total:items.length,assignments:[],latest:[],history:items}},archive(),{...query,kind:"history",assignment:"a1"});
  assert.equal(history([receipt]).history[0].version,2);
  assert.throws(()=>history([{...receipt,assignment_id:"other"}]),StudentContractError);
  assert.throws(()=>history([receipt,receipt]),StudentContractError);
});

test("full list is opt-in, drops stale grades on conflict and starts from a fresh page",async()=>{
  const paths:string[]=[];
  const app=await mount("StudentRecords",archive(),async(url,init)=>{
    paths.push(String(url));
    assert.equal(init?.cache,"no-store");
    if(paths.length===2)return Response.json({ok:false,error:{code:"records_changed",message:"changed"}},{status:409});
    return Response.json(archiveResponse());
  });
  try{
    assert.equal(paths.length,0);
    await app.click("전체 과제 보기");
    assert.equal(app.document.querySelectorAll('[data-testid="record-row"]').length,20);
    await app.click("다음 페이지");
    assert.match(paths[1],/page=2&version=f{64}$/);
    assert.match(app.document.body.textContent!,/기록이 바뀌었습니다/);
    assert.doesNotMatch(app.document.body.textContent!,/출력 실습/);
    await app.click("첫 페이지 다시 보기");
    assert.equal(paths[2],paths[0]);
    await app.click("목록 닫기");
    assert.equal(app.document.activeElement?.getAttribute("data-testid"),"student-records-toggle");
    assert.doesNotMatch(app.document.body.textContent!,/출력 실습/);
  }finally{await app.dispose();}
});

test("refresh revalidates the visible version, discards grades and refuses a late previous-seat response",async()=>{
  const paths:string[]=[];
  let signal:AbortSignal|null|undefined,finish!:(value:Response)=>void;
  const app=await mount("StudentRecords",archive(),async(url,init)=>{
    paths.push(String(url));
    if(paths.length===1)return Response.json(archiveResponse());
    signal=init?.signal;
    return new Promise(resolve=>{finish=resolve;});
  });
  try{
    await app.click("전체 과제 보기");
    assert.match(app.document.body.textContent!,/출력 실습/);
    await app.render(archive());
    assert.match(paths[1],/page=1&version=f{64}$/);
    assert.doesNotMatch(app.document.body.textContent!,/출력 실습/);
    await app.render({...archive(),csrf:"another"});
    assert.equal(signal?.aborted,true);
    await act(async()=>finish(Response.json(archiveResponse())));
    assert.doesNotMatch(app.document.body.textContent!,/출력 실습/);
    assert.equal(paths.length,2);
  }finally{await app.dispose();}
});

test("an unchanged poll preserves page input and focus until publication changes",async()=>{
  let reads=0;
  const app=await mount("StudentRecords",archive(),async()=>{
    if(++reads===3)return Response.json({ok:false,error:{code:"records_changed",message:"update"}},{status:409});
    return Response.json(archiveResponse());
  },{background:true});
  try{
    await app.click("전체 과제 보기");
    const input=app.document.querySelector<HTMLInputElement>('[data-testid="records-page"]')!;
    input.value="2";input.focus();
    await app.render(archive());
    assert.equal(app.document.activeElement,input);
    assert.equal(input.value,"2");
    await app.render(archive());
    assert.equal(reads,3);
    assert.doesNotMatch(app.document.body.textContent!,/출력 실습/);
    assert.match(app.document.body.textContent!,/기록이 바뀌었습니다/);
  }finally{await app.dispose();}
});

test("archived attempts show recovery advice and refresh page one even when only older receipts changed",async()=>{
  const paths:string[]=[];
  const main=archive();
  const interrupted:Receipt={...receipt,state:"infra_failed",grading_interrupted:true,score:null,published_at:null};
  const queued:Receipt={...receipt,state:"queued",score:null,published_at:null};
  let attempt=interrupted;
  const app=await mount("StudentRecords",main,async url=>{
    paths.push(String(url));
    const {result}=archiveResponse();
    if (!String(url).includes("kind=history")) return Response.json({ok:true,result});
    return Response.json({ok:true,result:{...result,kind:"history",assignment_id:"a1",total:1,
      version:paths.length.toString().repeat(64),assignments:[],latest:[],history:[attempt]}});
  },{background:true});
  try {
    await app.click("전체 과제 보기");
    await app.click("제출 이력");
    const row=()=>app.document.querySelector('[data-testid="record-row"]')!;
    assert.match(row().textContent!,/채점 중단 · 접수 유지.*접수번호 bsub_one.*교수자에게 접수번호/);
    assert.equal(row().querySelector("details code")?.textContent,receipt.code_version);
    const toggle=app.document.querySelector<HTMLButtonElement>('[data-testid="student-records-toggle"]')!;
    toggle.focus();
    attempt=queued;
    await app.render(archive());
    assert.match(row().textContent!, /채점 대기/);
    assert.doesNotMatch(row().textContent!, /중단|교수자에게 접수번호/);
    attempt=receipt;
    const updated=archive();
    updated.overview.history=[receipt,{...receipt,submission_id:"bsub_old",version:1}];
    await app.render(updated);
    assert.equal(app.document.activeElement,toggle);
    assert.match(row().textContent!, /3 \/ 10점/);
    assert.doesNotMatch(row().textContent!, /중단|교수자에게 접수번호/);
    assert.equal(paths.length,4);
    for (const path of paths.slice(1)) assert.match(path,/kind=history&assignment=a1&page=1$/);
    await app.click("과제 목록으로 돌아가기");
    assert.equal(paths[4],paths[0]);
  } finally {await app.dispose();}
});

test("a slow revalidation of the same visible history is shared until completion",async()=>{
  let reads=0, signal:AbortSignal | null | undefined;
  const delayed = Promise.withResolvers<Response>();
  const app=await mount("StudentRecords",archive(),async(_url,init)=>{
    if (++reads===2) {signal=init?.signal; return delayed.promise;}
    return Response.json(archiveResponse());
  },{background:true});
  try {
    await app.click("전체 과제 보기");
    for(let i=0;i<3;i++) await app.render(archive());
    assert.equal(reads,2);
    assert.equal(signal?.aborted,false);
    await act(async()=>delayed.resolve(Response.json(archiveResponse())));
    await app.render(archive());
    assert.equal(reads,3);
    assert.equal(app.document.querySelectorAll('[data-testid="record-row"]').length,20);
  } finally {await app.dispose();}
});

test("a scoped view cannot open unrelated records, even after a seat change",async()=>{
  let denied=0;
  const info=latestAttempt();
  info.overview.history_truncated=true;
  const app=await mount("StudentRecords",info,async url=>{
    assert.match(String(url),/kind=history&assignment=a1&page=1$/);
    return Response.json({ok:false,error:{code:"login_required",message:"login"}},{status:403});
  },{onDenied:()=>{denied++;}});
  try{
    await app.click("전체 제출 이력 보기");
    assert.equal(denied,1);
    assert.doesNotMatch(app.document.body.textContent!,/전체 과제 보기|출력 실습/);
  }finally{await app.dispose();}
});
test("immediate web score offers the first correction once, and clears it on publication changes",async()=>{
  let calls=0;
  const payload=feedback();
  payload.result.result.rubric.output.hint="<b>시작</b>"+"가".repeat(300)+"마지막";
  const app=await mount("StudentScores",latestAttempt(),async()=>{calls++;return Response.json(payload);},{webReceipt});
  try{
    const note=()=>app.document.querySelector('[data-testid="first-correction"]');
    assert.match(note()!.textContent!,/먼저 확인할 부분 · 출력 결과/);
    assert.match(note()!.textContent!,/<b>시작<\/b>/);
    assert.equal(note()!.querySelector("b"),null);
    assert.doesNotMatch(note()!.textContent!,/마지막/);
    await app.render(latestAttempt());
    await app.click("평가 항목·수정 힌트 보기");
    assert.equal(note(),null);
    assert.match(app.document.querySelector("details[data-status=failed]")!.textContent!,/마지막/);
    await app.click("평가 항목 접기");
    assert.ok(note());
    const revoked=latestAttempt();
    revoked.overview.latest[0].feedback_policy="score_only";
    await app.render(revoked);
    assert.equal(note(),null);
    assert.doesNotMatch(app.document.body.textContent!,/시작<\/b>/);
    assert.equal(calls,1);
  }finally{await app.dispose();}
});

test("no automatic feedback for replay, stale data, hidden scores, previous attempts or full marks",async()=>{
  let calls=0;
  const check=async(info:CourseData,options={webReceipt,stale:false})=>{
    const app=await mount("StudentScores",info,async()=>{calls++;return Response.json(feedback());},options);
    try{assert.equal(app.document.querySelector('[data-testid="first-correction"]'),null);}
    finally{await app.dispose();}
  };
  await check(latestAttempt(),{webReceipt:{...webReceipt,replayed:true},stale:false});
  await check(latestAttempt(),{webReceipt,stale:true});
  for(const patch of [{feedback_policy:undefined},{feedback_policy:"score_only"},{score:10},
    {state:"queued",score:null,published_at:null},{submission_id:"bsub_new",version:3}]){
    const info=latestAttempt();
    Object.assign(info.overview.latest[0],patch);
    await check(info);
  }
  assert.equal(calls,0);
});

test("a failed hint fetch leaves a manual retry without losing the score",async()=>{
  let calls=0;
  const app=await mount("StudentScores",latestAttempt(),async()=>{
    const payload=feedback();
    if(++calls===1)payload.result.result.score=1;
    return Response.json(payload);
  },{webReceipt});
  try{
    assert.match(app.document.body.textContent!,/3 \/ 10점/);
    assert.match(app.document.body.textContent!,/수정 힌트를 불러오지 못했습니다/);
    assert.doesNotMatch(app.document.body.textContent!,/마지막 개행/);
    await app.click("평가 항목·수정 힌트 보기");
    assert.match(app.document.body.textContent!,/마지막 개행/);
    assert.equal(calls,2);
  }finally{await app.dispose();}
});

test("React: newest score follows server receipt order for matching or sub-millisecond timestamps",async()=>{
  const info = data(), first = info.overview.assignments[0];
  info.overview.assignments.push({...first,assignment_id:"a2",assignment_key:"lab02",title:"새 실습"});
  const newer = {...receipt,assignment_id:"a2",assignment_key:"lab02",submission_id:"bsub_two",score:6};
  info.overview.latest = [newer,receipt];
  const app=await mount("StudentScores",info,async()=>assert.fail("unexpected lookup"));
  try {
    for (const received_at of [stamp,"2026-11-15T02:00:00.000950Z"]) {
      await app.render({...info,overview:{...info.overview,latest:[{...newer,received_at},receipt]}});
      const cards=app.document.querySelectorAll("[data-score-assignment]");
      assert.deepEqual(Array.from(cards,item=>item.getAttribute("data-score-assignment")),["a2","a1"]);
      assert.match(cards[0].textContent!, /가장 최근 제출.*새 실습.*6 \/ 10점/);
      assert.doesNotMatch(cards[1].textContent!, /가장 최근 제출|6 \/ 10점/);
      assert.equal(app.document.querySelectorAll('[data-newest="true"]').length,1);
    }
  } finally {await app.dispose();}
});

test("React: latest score comes first, teacher grades are explicit, feedback loads on request with failed criteria expanded",async()=>{
  let calls=0;const payload=feedback();payload.result.result.rubric.output.feedback='<img src=x onerror="alert(1)">';
  const app=await mount("StudentScores",data(),async(path)=>{assert.equal(path,`/student/api/course/${course}/submissions/bsub_one`);calls++;return Response.json(payload);});
  try {
    const card=app.document.querySelector('[data-score-assignment="a1"]')!;
    assert.match(card.textContent!,/3 \/ 10점/);assert.match(card.textContent!,/9 \/ 10점/);assert.equal(app.document.querySelector('[data-gradebook-item="mid"]'),null);assert.equal(calls,0);
    await app.click("평가 항목·수정 힌트 보기");assert.equal(calls,1);
    const criteria=Array.from(card.querySelectorAll('details[data-status]'));assert.equal(criteria[0].getAttribute("data-status"),"failed");assert.equal(criteria[0].hasAttribute("open"),true);
    assert.match(criteria[0].textContent!,/마지막 개행을 추가하세요/);assert.equal(card.querySelector("img"),null);assert.match(card.textContent!,/<img src=x/);
    await app.click("평가 항목 접기");await app.click("평가 항목·수정 힌트 보기");assert.equal(calls,1);
    await app.click("시험·출석 성적");assert.equal(app.document.querySelector('[data-gradebook-item="mid"]')?.textContent,"중간고사85");assert.equal(app.document.querySelector('[data-score-assignment="a1"]'),null);
    assert.match(app.document.body.textContent!, /재제출한 점수는 교수자가 다시 반영한 뒤/);
    assert.doesNotMatch(app.document.body.textContent!, /엑셀에 등록된 값/);
  }finally{await app.dispose();}
});

test("React: failed and partial rows put a real correction before long output, while passed rows retain the original order",async()=>{
  const payload=feedback(), rubric=payload.result.result.rubric;
  const longText="공개 예시 일부 생략\n"+"예".repeat(2000);
  const hint="첫 차이 2행 4열 · 예상 숫자 / 실제 공백.\n공백을 확인하세요.";
  Object.assign(rubric.output,{feedback:longText,hint});
  Object.assign(rubric,{partial:{score:1,max_score:2,status:"partial",feedback:longText,hint},
    missing:{status:"failed",feedback:longText}});
  Object.assign(rubric.compile,{hint:"다음 단계 안내"});
  const app=await mount("StudentScores",data(),async()=>Response.json(payload));
  try{
    await app.click("평가 항목·수정 힌트 보기");
    const rows=app.document.querySelectorAll("details[data-status]");
    assert.deepEqual(Array.from(rows,row=>row.getAttribute("data-status")),["failed","partial","failed","passed"]);
    for(const row of [rows[0],rows[1]]){
      assert.ok(row.hasAttribute("open"));
      assert.deepEqual(Array.from(row.querySelectorAll("h5 + p"),p=>p.textContent),[hint,longText]);
    }
    assert.equal(rows[2].querySelector("h5")?.textContent,"확인된 현상");
    assert.equal(rows[3].querySelector("h5")?.textContent,"확인된 현상");
  }finally{await app.dispose();}
});

test("a missing web receipt escalates after two server minutes without substituting another score",async()=>{
  const active=latestAttempt(), waiting={...webReceipt,submission_id:"bsub_next"};
  const app=await mount("StudentScores",active,async()=>assert.fail("unexpected lookup"),{webReceipt:waiting});
  try {
    const body=app.document.body;
    await app.render({...active,server_time:"2026-11-15T02:01:59Z"});
    assert.match(body.textContent!,/접수번호가 일치하는 채점 기록/);
    assert.doesNotMatch(body.textContent!,/교수자에게 접수번호|10점/);
    await app.render({...active,server_time:"2026-11-15T02:02:00Z"});
    assert.match(body.textContent!,/같은 번호의 기록이 아직 보이지 않습니다.*교수자에게 접수번호/);
    assert.doesNotMatch(body.textContent!,/최신 제출 보기|10점/);
    const pending={...receipt,version:3,state:"queued",submission_id:waiting.submission_id,published_at:null};
    await app.render({...active,server_time:"2026-11-15T02:02:15Z",
      overview:{...active.overview,latest:[pending],history:[pending,receipt]}});
    assert.match(body.textContent!,/채점 대기.*점수 미확정/);
    assert.doesNotMatch(body.textContent!,/기록이 아직 보이지 않습니다|3 \/ 10점/);
  } finally {await app.dispose();}
});

test("React: queued latest result cannot show previous feedback or provisional score",async()=>{
  const value=data();value.overview.latest[0]={...receipt,state:"queued",score:8,published_at:null};
  const app=await mount("StudentScores",value,async()=>{throw new Error("pending feedback must not be requested");});
  try{const card=app.document.querySelector('[data-score-assignment="a1"]')!;assert.match(card.textContent!,/점수 미확정/);assert.match(card.textContent!,/9 \/ 10점/);assert.doesNotMatch(card.textContent!,/8 \/ 10점/);assert.equal(card.querySelector('[aria-controls^="feedback-"]'),null);}finally{await app.dispose();}
});

test("React: an in-flight receipt uses server time, separates queue, grading and publication, and never predicts a deadline outcome", async () => {
  const active = data();
  const checked = "2026-11-15T02:00:38Z";
  active.server_time = checked;
  active.overview.latest = [{...receipt,state:"queued",published_at:null,score:8}];
  active.overview.assignments[0].due_at = "2026-11-15T02:00:20Z";
  const app = await mount("StudentScores",active,async()=>{throw new Error("no extra requests");});
  try {
    const card = app.document.querySelector('[data-score-assignment="a1"]')!;
    assert.match(card.textContent!, /마감 전 공식 제출 접수 완료 · 버전 2.*접수 후 38초.*채점 순서/);
    assert.equal(card.querySelector("time")?.dateTime, stamp);
    assert.match(card.textContent!, /11:00:00 KST.*접수번호 bsub_one/);
    assert.equal(card.querySelector('[role="status"]')?.textContent, "채점 대기");
    for (const due_at of [null, stamp, "2026-11-15T01:59:00Z", "2026-11-15T02:01:00Z"]) {
      active.overview.assignments[0].due_at = due_at;
      await app.render(active);
      assert.doesNotMatch(card.textContent!, /마감 전|마감됨|지각/);
    }
    active.overview.assignments = [];
    for (const [state, wording] of [["received","채점을 준비"],["accepted","채점을 준비"],["running","답안을 채점"],["graded","결과가 공개되면"],["result_pending","결과가 공개되면"]]) {
      active.overview.latest[0].state = state;
      await app.render(active);
      assert.match(card.textContent!, new RegExp(wording + ".*다시 제출할 필요는 없습니다"));
      assert.doesNotMatch(card.textContent!, /마감 전|8 \/ 10점|공식 제출하세요/);
      if (state === "graded" || state === "result_pending") assert.doesNotMatch(card.textContent!, /접수 후/);
    }
    for (const [publication_wait, hint] of [["manual", "교수자가 공개하면"], ["after_deadline", "과제 마감 후"]] as const) {
      active.overview.latest[0] = {...active.overview.latest[0], state:"graded", publication_wait};
      await app.render({...active,server_time:"2026-11-15T02:05:00Z"});
      assert.ok(card.textContent!.includes(hint));
      assert.match(card.textContent!,/내 점수.*공식 제출 이력/);
      assert.doesNotMatch(card.textContent!, /8 \/ 10점|접수 후|교수자에게 접수번호/);
    }
    delete active.overview.latest[0].publication_wait;
    active.overview.latest[0].state = "queued";
    await app.render({...active,server_time:"2026-11-15T02:02:00Z"});
    assert.match(card.textContent!,/접수 후 2분.*내 점수.*공식 제출 이력.*교수자에게 접수번호/);
    await app.render({...active,server_time:"2026-11-15T01:59:50Z"});
    assert.doesNotMatch(card.textContent!, /접수 후/);
  } finally { await app.dispose(); }
});

test("React: the deadline changes even expanded feedback to review, and unavailable releases have no retry link", async()=>{
  const active=data();
  active.overview.assignments[0].due_at="2026-11-15T02:00:01Z";
  const app=await mount("StudentScores",active,async()=>Response.json(feedback()));
  try {
    const card=app.document.querySelector('[data-score-assignment="a1"]')!;
    const retry=()=>card.querySelector('a[href*="assignment=a1"]');
    await app.click("평가 항목·수정 힌트 보기");
    assert.equal(retry()?.getAttribute("href"),"/app/student?course_key=come2201&assignment=a1");
    assert.match(card.textContent!,/수정하고 저장한 뒤 공식 제출/);
    await app.render({...active,server_time:"2026-11-15T02:00:01Z"});
    assert.match(card.textContent!,/제출이 마감되었습니다/);
    assert.match(card.textContent!,/마지막 개행을 추가하세요/);
    assert.doesNotMatch(card.textContent!,/공식 제출하세요|과제로 돌아가기/);
    assert.equal(retry(),null);
    await app.render({...active,overview:{...active.overview,assignments:[],assignments_truncated:true}});
    assert.match(card.textContent!,/제출 가능 여부를 확인할 수 없습니다/);
    assert.equal(retry(),null);
  }finally{await app.dispose();}
});

test("React: a perfect current submission gets a completion message without a resubmission instruction",async()=>{
  const perfect=data(), payload=feedback();
  perfect.overview.latest[0].score=10;
  payload.result.result.score=10;
  Object.assign(payload.result.result.rubric.output,{score:7,status:"passed",hint:"",feedback:"출력 통과"});
  const app=await mount("StudentScores",perfect,async()=>Response.json(payload));
  try {
    await app.click("평가 항목 보기");
    const card=app.document.querySelector('[data-score-assignment="a1"]')!;
    assert.match(card.textContent!,/자동채점 만점/);
    assert.doesNotMatch(card.textContent!,/공식 제출하세요|과제로 돌아가기/);
    assert.equal(card.querySelector('a[href*="assignment=a1"]'),null);
    const practice = perfect.overview.assignments[0];
    Object.assign(practice, {environment_package:"python-3.12", web_submission_revision:"1", practice_zip:true});
    await app.render(perfect);
    const review = () => card.querySelector('a[href*="assignment=a1"]');
    assert.equal(review()?.textContent,"복습하러 가기");
    assert.doesNotMatch(card.textContent!,/공식 제출하세요|과제로 돌아가기/);
    practice.due_at=stamp;
    await app.render(perfect);
    assert.equal(review(),null);
    await app.render({...perfect,overview:{...perfect.overview,assignments:[]}});
    assert.equal(review(),null);
  }finally{await app.dispose();}
});

test("React: interrupted grading exposes the receipt on the score card and clears the notice after recovery",async()=>{
  const value = data();
  value.overview.latest[0] = {...receipt, state:"infra_failed", grading_interrupted:true, score:null, published_at:null};
  value.overview.history = [];
  const app = await mount("StudentScores", value, async()=>{throw new Error("unexpected detail request");});
  try {
    const card = app.document.querySelector('[data-score-assignment="a1"]')!;
    assert.match(card.textContent!, /채점 중단 · 접수 유지.*점수 미확정.*9 \/ 10점.*접수번호 bsub_one.*교수자에게 접수번호/);
    assert.equal(card.querySelector('[aria-controls^="feedback-"]'), null);
    await app.render(data());
    assert.match(card.textContent!, /3 \/ 10점/);
    assert.doesNotMatch(card.textContent!, /채점 중단/);
  } finally {await app.dispose();}
});

test("React: score-only publication shows its scope without a feedback request", async () => {
  const value = data();
  value.overview.latest[0].feedback_policy = "score_only";
  const app = await mount("StudentScores", value, async () => { throw new Error("unexpected detail request"); });
  try {
    const card = app.document.querySelector('[data-score-assignment="a1"]')!;
    assert.match(card.textContent!, /총점만 공개/);
    assert.match(card.textContent!, /3 \/ 10점/);
    assert.equal(card.querySelector('button[aria-controls^="feedback-"]'), null);
  } finally { await app.dispose(); }
});

test("React: a late feedback response cannot replace a newly queued submission",async()=>{
  let finish!:(value:Response)=>void;
  const app=await mount("StudentScores",data(),()=>new Promise<Response>(resolve=>{finish=resolve;}));
  try{
    await app.click("평가 항목·수정 힌트 보기");
    const next=data();next.overview.latest[0]={...receipt,submission_id:"bsub_new",state:"queued",published_at:null,score:null,max_score:null,received_at:"2026-11-15T02:03:00Z",version:3};
    await app.render(next);
    await act(async()=>finish(Response.json(feedback())));
    assert.match(app.document.body.textContent!,/채점 대기/);assert.doesNotMatch(app.document.body.textContent!,/마지막 개행을 추가하세요|줄바꿈이 다릅니다/);
    assert.equal(app.document.querySelector('[id="feedback-bsub_one"]'),null);
  }finally{await app.dispose();}
});

test("React: changed login or source digest cannot reuse the same submission's previous feedback",async()=>{
  const response=feedback();
  const value=data();
  const app=await mount("StudentScores",value,async()=>Response.json(response));
  try {
    await app.click("평가 항목·수정 힌트 보기");
    assert.match(app.document.body.textContent!,/마지막 개행을 추가하세요/);
    await app.render({...value,csrf:"new-session"});
    assert.doesNotMatch(app.document.body.textContent!,/마지막 개행을 추가하세요/);
    Object.assign(response.result.result,{source_sha256:"e".repeat(64)});
    await app.click("평가 항목·수정 힌트 보기");
    assert.doesNotMatch(app.document.body.textContent!,/마지막 개행을 추가하세요/);
    assert.match(app.document.body.textContent!,/채점 결과가 갱신/);
  } finally {await app.dispose();}
});

test("React: changed published feedback asks for refresh instead of mixing two result versions",async()=>{
  const changed=feedback();changed.result.result.score=7;
  const app=await mount("StudentScores",data(),async()=>Response.json(changed));
  try{await app.click("평가 항목·수정 힌트 보기");assert.match(app.document.querySelector('[role="alert"]')!.textContent!,/채점 결과가 갱신되었습니다/);assert.equal(app.document.querySelector('details[data-status]'),null);}finally{await app.dispose();}
});

test("React: direct material row shows files, download errors stay inline, closed files remain disabled",async()=>{
  const value=data();value.materials!.items.push({...material(),id:"mat_closed",title:"지난 자료",availability:"closed",filename:null,size_bytes:null,download_path:null});
  let calls=0;const app=await mount("StudentMaterials",value,async()=>{calls++;return new Response("",{status:409});});
  try{assert.match(app.document.body.textContent!,/20260001.pdf/);assert.match(app.document.body.textContent!,/4 B/);assert.equal(app.document.querySelector('a[href*="/courses/"]'),null);
    const closed=app.document.querySelector('button[aria-label="지난 자료 PDF 다운로드"]') as HTMLButtonElement;assert.equal(closed.disabled,true);
    await app.click("다운로드");assert.equal(calls,1);assert.match(app.document.querySelector('[role="alert"]')!.textContent!,/자료가 수정되었습니다/);assert.equal(app.document.defaultView!.location.pathname,"/app/student");
  }finally{await app.dispose();}
});

test("React: material pages query the whole course, show matches, and clear the search", async()=>{
  const value = data();
  value.materials = {items:[material()], truncated:true, total:3, page:1, page_size:1};
  const queries: string[] = [];
  const app = await mount("StudentMaterials", value, async (path, init)=>{
    assert.equal(path, `/student/api/course/${course}/materials/search`);
    assert.equal(init?.method, "POST");
    const form = new URLSearchParams(String(init?.body));
    queries.push(form.toString());
    assert.equal(form.get("csrf"), value.csrf);
    const filtered = form.get("format") === "zip";
    return Response.json({ok:true,result:{course_key:course,student_key:student,
      page:Number(form.get("page")),page_size:1,total:filtered ? 0 : 3,truncated:!filtered,
      items:filtered ? [] : [{...material(),title:"다음 자료 제목"}]}});
  });
  const settle = async () => {await act(async()=>{await new Promise(resolve=>setTimeout(resolve,30));});};
  try {
    await app.click("다음 자료");
    await settle();
    assert.match(app.document.body.textContent!,/다음 자료 제목/);
    assert.match(app.document.body.textContent!,/3개 중 2–2번째/);
    assert.equal(new URLSearchParams(queries.at(-1)).get("page"), "2");
    const format = app.document.querySelector("select")!;
    await act(async()=>{format.value="zip";format.dispatchEvent(new app.document.defaultView!.Event("change",{bubbles:true}));});
    await settle();
    assert.match(app.document.body.textContent!,/검색 결과 0개/);
    assert.equal(new URLSearchParams(queries.at(-1)).get("page"), "1");
    await app.click("검색 조건 지우기");
    assert.match(app.document.body.textContent!,/개별 피드백/);
    assert.equal((app.document.querySelector("select") as HTMLSelectElement).value,"all");
  } finally {await app.dispose();}
});

const guidancePath = `/student/api/course/${course}/submissions/${receipt.submission_id}`;
const summary = {revision:1, updated_at:stamp, acknowledged_at:null};
function withGuidance() {
  const value = data();
  value.overview.latest[0] = {...receipt, feedback_policy:"details_allowed", instructor_guidance:{...summary}};
  return value;
}
function guidanceResponse(revision:number, message:string, acknowledged=false, patch={}) {
  return Response.json({ok:true,result:{...feedback().result,
    instructor_guidance:{...summary, revision, version:receipt.version, received_at:stamp,
      acknowledged_at:acknowledged ? stamp : null, message}, ...patch}});
}

test("React: only an explicit confirmation acknowledges the exact displayed comment, independently of the rubric",async()=>{
  const methods:string[] = [], message = "<img src=x onerror=alert(1)>\n반복문 끝값을 확인하세요.";
  const app = await mount("StudentScores",withGuidance(),async(path,init)=>{
    const post = init?.method === "POST";
    methods.push(String(init?.method));
    assert.equal(path,guidancePath + (post ? "/guidance/acknowledge" : ""));
    if (post) assert.deepEqual(Object.fromEntries(new URLSearchParams(String(init?.body))), {csrf:"proof",revision:"1"});
    return guidanceResponse(1,message,post);
  });
  try {
    assert.match(app.document.body.textContent!,/새 교수자 피드백/);
    assert.deepEqual(methods,[]);
    await app.click("평가 항목·수정 힌트 보기");
    assert.doesNotMatch(app.document.body.textContent!,/반복문 끝값/);
    await app.click("교수자 피드백 보기");
    assert.equal(app.document.querySelector("[data-guidance-message]")?.textContent,message);
    assert.equal(app.document.querySelector("img"),null);
    assert.equal(app.document.defaultView!.sessionStorage.length,0);
    assert.equal(app.document.defaultView!.localStorage.length,0);
    assert.deepEqual(methods,["GET","GET"]);
    await app.click("확인했어요");
    assert.deepEqual(methods,["GET","GET","POST"]);
    assert.ok(!app.document.querySelector("[data-guidance-ack]"));
    assert.match(app.document.body.textContent!,/교수자에게 확인을 알렸습니다/);
    assert.match(app.document.body.textContent!,/3 \/ 10점/);
    assert.match(app.document.body.textContent!,/9 \/ 10점/);
    const next = withGuidance(); next.csrf = "different-session";
    await app.render(next);
    assert.equal(app.document.querySelector("[data-guidance-message]"),null);
  } finally {await app.dispose();}
});

test("React: a concurrent edit reloads the same receipt, never confirms the new text without a second action", async()=>{
  const acknowledgements:string[] = [];
  const app = await mount("StudentScores",withGuidance(),async(path,init)=>{
    if (init?.method === "POST") {
      acknowledgements.push(new URLSearchParams(String(init.body)).get("revision")!);
      if (acknowledgements.length === 1) return Response.json({error:{code:"guidance_changed"}},{status:409});
      return guidanceResponse(2,"수정한 내용",true);
    }
    assert.equal(path,guidancePath);
    return acknowledgements.length ? guidanceResponse(2,"수정한 내용") : guidanceResponse(1,"수정 전 내용");
  });
  try {
    await app.click("교수자 피드백 보기");
    await app.click("확인했어요");
    assert.deepEqual(acknowledgements,["1"]);
    assert.equal(app.document.querySelector("[data-guidance-message]")?.textContent,"수정한 내용");
    assert.doesNotMatch(app.document.body.textContent!,/수정 전 내용/);
    assert.match(app.document.body.textContent!,/새 내용을 읽고/);
    const next = withGuidance(); next.overview.latest[0].instructor_guidance!.revision = 2;
    await app.render(next);
    await app.click("확인했어요");
    assert.deepEqual(acknowledgements,["1","2"]);
    next.overview.latest[0].instructor_guidance!.revision = 3;
    await app.render(next);
    assert.ok(!app.document.querySelector("[data-guidance-message], [data-guidance-ack]"));
  } finally {await app.dispose();}
});

test("React: pending comments on a past version remain available outside the 100-row history window",async()=>{
  const value = data();
  value.overview.history_truncated = true;
  value.overview.history = [];
  value.overview.latest[0] = {...receipt,version:103,submission_id:"bsub_last",state:"running",score:null,
    max_score:null,published_at:null,previous_guidance_pending:{count:2,submission_id:"bsub_one",revision:1}};
  const app = await mount("StudentScores",value,async(path,init)=>{
    assert.equal(path,guidancePath + (init?.method === "POST" ? "/guidance/acknowledge" : ""));
    return guidanceResponse(1,"이전 버전 피드백",init?.method === "POST");
  });
  try {
    assert.equal(app.document.querySelector("[data-guidance=current]"),null);
    assert.match(app.document.body.textContent!,/이전 제출의 미확인 피드백 2건/);
    await app.click("이전 피드백 보기");
    assert.match(app.document.querySelector("[data-guidance=previous]")!.textContent!, /버전 2 ·/);
    assert.match(app.document.body.textContent!,/점수 미확정/);
    await app.click("확인했어요");
    assert.ok(!app.document.querySelector("[data-guidance-ack]"));
    await app.render(data());
    assert.ok(!app.document.querySelector("[data-guidance-message]"));
  } finally {await app.dispose();}
});

test("React: score-only, pending, withdrawn, and wrong-owner guidance never exposes text or enables acknowledgment",async()=>{
  let reads=0, posts=0;
  const app=await mount("StudentScores",withGuidance(),async(path,init)=>{
    if(init?.method === "POST") {posts++;return Response.json({error:{code:"guidance_changed"}},{status:409});}
    reads++;
    if(reads === 1) return guidanceResponse(1,"다른 학생",false,{student_key:"another"});
    if(reads === 2) return guidanceResponse(1,"내 피드백");
    return Response.json(feedback());
  });
  try {
    await app.click("교수자 피드백 보기");
    assert.ok(!app.document.querySelector("[data-guidance-message],[data-guidance-ack]"));
    await app.click("피드백 다시 조회");
    await app.click("확인했어요");
    assert.equal(posts,1);
    assert.match(app.document.body.textContent!,/철회/);
    assert.doesNotMatch(app.document.body.textContent!,/내 피드백|다른 학생/);
    for (const patch of [{feedback_policy:"score_only"},{state:"graded"},{published_at:null}]) {
      const next = withGuidance(); Object.assign(next.overview.latest[0],patch);
      await app.render(next);
      assert.ok(!app.document.querySelector("[data-guidance]"));
    }
  } finally {await app.dispose();}
});

test("React: a delayed guidance response is discarded after a seat change",async()=>{
  let resolveRead!:(value:Response)=>void;
  const response = new Promise<Response>(resolve=>{resolveRead=resolve;});
  let firstRequest:AbortSignal|null|undefined;
  const app=await mount("StudentScores",withGuidance(),async(_path,init)=>{
    firstRequest = init?.signal;
    return response;
  });
  try {
    await app.click("교수자 피드백 보기");
    const next = withGuidance();
    next.student_key = "20269999"; next.csrf = "seat-two";
    await app.render(next);
    assert.equal(firstRequest?.aborted,true);
    await act(async()=>{resolveRead(guidanceResponse(1,"이전 사용자 내용"));});
    assert.ok(!app.document.querySelector("[data-guidance-message],[data-guidance-ack]"));
    assert.doesNotMatch(app.document.body.textContent!,/이전 사용자 내용/);
  } finally {await app.dispose();}
});

test("React: a lost confirmation is reconciled with a read instead of a second write",async()=>{
  const calls:string[] = [];
  const app=await mount("StudentScores",withGuidance(),async(_path,init)=>{
    calls.push(init?.method || "");
    if (init?.method === "POST") throw new Error("lost reply");
    return guidanceResponse(1,"제출한 코드를 다시 확인하세요.",calls.length>1);
  });
  try {
    await app.click("교수자 피드백 보기");
    await app.click("확인했어요");
    assert.equal(app.document.querySelector("[data-guidance-ack]"),null);
    await app.click("피드백 다시 조회");
    assert.deepEqual(calls,["GET","POST","GET"]);
    assert.match(app.document.body.textContent!,/교수자에게 확인을 알렸습니다/);
  } finally {await app.dispose();}
});
