import test from "node:test";
import assert from "node:assert/strict";
import {parseWebReceipt, readPythonFile} from "../src/features/student/webSubmission.ts";
import {StudentContractError} from "../src/features/student/model.ts";
import {allowedStudentPath, studentRequest} from "../src/features/student/client.ts";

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
