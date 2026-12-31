import test from "node:test";
import assert from "node:assert/strict";
import {parseRestoredSource, parseWebReceipt, readPythonFile} from "../src/features/student/webSubmission.ts";
import {StudentContractError} from "../src/features/student/model.ts";
import {allowedStudentPath, studentRequest} from "../src/features/student/client.ts";
import {requestDraft} from "../src/features/student/practiceDraft.ts";

test("Server draft operations are same-origin POSTs and validate the complete saved version before restore",async t=>{
  const scope = {student:"s1",course:"py",assignment:"a1",csrf:"test",revision:"1".repeat(64)};
  const path="/student/api/course/py/assignments/a1/practice-draft";
  const head={version:"e".repeat(32),saved_at:"2026-12-22T18:45:09.000001Z"};
  const source=Buffer.from("print('🙂')\n").toString("base64url");
  const result={schema_version:1,student_key:"s1",course_key:"py",assignment_id:"a1",revision:scope.revision,
    practice_draft:head,source};
  let patch:object={}, status=200, requests=0;
  t.mock.method(globalThis,"fetch",async (url:string,options:RequestInit)=>{
    requests++;
    assert.equal(url,path);
    assert.equal(options.mode,"same-origin");
    assert.equal(options.cache,"no-store");
    assert.equal(options.method,"POST");
    assert.equal(new URLSearchParams(String(options.body)).has("source"),false);
    return Response.json({ok:true,result:{...result,...patch}},{status});
  });
  for (const unsafe of [path+"?version=x",path+"/",path.replace("a1","../a1"),path.replace("py","Py")])
    assert.equal(allowedStudentPath(unsafe),false);
  await assert.rejects(studentRequest(path),StudentContractError);
  assert.equal(requests,0);
  const signal=new AbortController().signal;
  const restore=()=>requestDraft(scope,"restore",head,signal);
  assert.deepEqual(await restore(),{head,code:"print('🙂')\n"});
  await assert.rejects(requestDraft(scope,"status",head,signal),StudentContractError); // unexpected code
  for (patch of [{student_key:"s2"},{course_key:"other"},{assignment_id:"other"},{revision:"2".repeat(64)},
    {schema_version:2},{source:source+"="},{source:"_w"},{practice_draft:null},{practice_draft:{...head,version:"b".repeat(32)}},
    {practice_draft:{...head,saved_at:"2026-12-22T18:45:09.000002Z"}}]) await assert.rejects(restore(),StudentContractError);
  patch={}; status=202;
  await assert.rejects(restore(),StudentContractError);
});

test("web answer preserves Python bytes and rejects invalid uploads before sending", async () => {
  const code = "print('한글🙂')\r\n#\t함수\n";
  const parsed = await readPythonFile(new File([code], "개인 답안.py"));
  assert.equal(parsed.preview,code);
  assert.equal(parsed.source,Buffer.from(code).toString("base64url"));
  assert.equal((await readPythonFile(new File(["1".repeat(32768)], "main.py"))).size,32768);
  for (const invalid of [new File(["1"],"main.py.txt"), new File(["1"],"answer.zip"),
    ...["\ufeffprint(1)", "", " \t\r\n", "한".repeat(11000), "1\x00", "2\x1b", "#\u0080", new Uint8Array([255])].map(text=>new File([text],"a.py"))])
    await assert.rejects(readPythonFile(invalid));
});

test("submission scope, id, timestamp, replay and response status must be exact", async () => {
  const receipt = {schema_version:1,student_key:"20260001",course_key:"py",assignment_id:"a1",submission_id:"bsub_01",received_at:"2026-12-12T00:00:00Z",replayed:false};
  const parse = (patch:object) => parseWebReceipt({ok:true,result:{...receipt,...patch}},"20260001","py","a1");
  assert.equal(parse({}).submission_id,"bsub_01");
  for(const patch of [{schema_version:2},{student_key:"20269999"},{course_key:"other"},{assignment_id:"other"},
    {submission_id:"bsub_../secret"},{submission_id:"claim"},{received_at:"2026"},{replayed:0}]) assert.throws(()=>parse(patch),StudentContractError);
  const path="/student/api/course/py/assignments/a1/submissions";
  assert.ok(allowedStudentPath(path));
  for(const wrong of [path+"?",path+"/",path.replace("a1","../a1"),path.replace("assignments","submissions")]) assert.equal(allowedStudentPath(wrong),false);
  let calls=0;
  const send=async()=>{calls++;return Response.json({ok:true,result:receipt});};
  await assert.rejects(studentRequest(path,undefined,undefined,send),StudentContractError);
  await assert.rejects(studentRequest(path,{csrf:"proof"},undefined,send),StudentContractError);
  assert.equal(calls,1);
});

test("restored main.py must match the exact account, assignment revision, receipt and upload constraints", async () => {
  const revision = "e".repeat(64);
  const code = "# 한글\r\nprint('가🙂')\r\n";
  const source = Buffer.from(code).toString("base64url");
  const reply = {schema_version:1, student_key:"1", course_key:"py", assignment_id:"a1", submission_id:"bsub_02", revision, source};
  const read = (patch: object) => parseRestoredSource({ok:true, result:{...reply, ...patch}}, "1","py","a1","bsub_02",revision);
  assert.equal(read({}), code);
  for (const patch of [{schema_version:2}, {student_key:"2"}, {course_key:"other"}, {assignment_id:"a2"},
    {submission_id:"bsub_03"}, {revision:"a".repeat(64)}, {source:null}, {source:source+"="}, {source:"YQ="},
    {source:"YR"}, {source:"_w"}, {source:"AA"}, {source:"A"}, {source:""},
    ...["\ufeffhello","  \t\r\n","a".repeat(32769)].map(code=>({source:Buffer.from(code).toString("base64url")}))])
    assert.throws(()=>read(patch), StudentContractError);
  const max = "x".repeat(32768);
  assert.equal(read({source:Buffer.from(max).toString("base64url")}), max);
  const fields = {csrf:"test",action:"restore",submission_id:reply.submission_id,revision};
  let count = 0;
  for (const status of [200,202,503]) {
    const call=studentRequest("/student/api/course/py/assignments/a1/submissions",fields,undefined,async (_,init)=>{
      count++;
      assert.equal(init?.cache,"no-store");
      assert.equal(init?.method,"POST");
      assert.equal(new URLSearchParams(String(init?.body)).has("source"),false);
      return Response.json({ok:true,result:reply},{status});
    });
    if(status===200) assert.deepEqual(await call,{ok:true,result:reply});
    else await assert.rejects(call);
  }
  assert.equal(count,3);
});
