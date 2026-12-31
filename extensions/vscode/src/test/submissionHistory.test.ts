import assert from "node:assert/strict";
import test from "node:test";
import { mkdtemp, writeFile, readFile, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import * as path from "node:path";
import { createSubmissionBundle, extractSubmissionBundle, extractStarterBundle, sha256Hex } from "../bundle";
import { historyPath, parseSubmissionHistory, verifySubmissionSource } from "../submissionHistory";

const bytes = Buffer.from("submitted archive");
const row = { submission_id: "bsub_test", assignment_id: "asn_test", state: "queued",
  received_at: "2026-09-10T12:00:00Z", source_sha256: `sha256:${sha256Hex(bytes)}`, source_size_bytes: bytes.length };

test("history normalizes digest and validates exact downloaded source", () => {
  const history = parseSubmissionHistory({ submissions: [row], has_more: false }, "asn_test");
  const version = history.submissions[0];
  assert.ok(version);
  assert.equal(version.sourceDigest, sha256Hex(bytes));
  verifySubmissionSource(bytes, version);
  assert.throws(() => verifySubmissionSource(Buffer.from("other content"), version));
  assert.throws(() => verifySubmissionSource(Buffer.alloc(bytes.length), version));
});

test("history rejects other assignments, duplicate IDs and malformed metadata", () => {
  for (const patch of [{ assignment_id: "other" }, { submission_id: "../secret" }, { received_at: "bad date" },
    { source_sha256: "bad" }, { source_size_bytes: -1 }, { source_size_bytes: 26 * 1024 * 1024 }]) {
    assert.throws(() => parseSubmissionHistory({ submissions: [{ ...row, ...patch }], has_more: false }, "asn_test"));
  }
  assert.throws(() => parseSubmissionHistory({ submissions: [row, row], has_more: false }, "asn_test"));
  assert.throws(() => parseSubmissionHistory({ submissions: Array(101).fill(row), has_more: true }, "asn_test"));
  assert.throws(() => parseSubmissionHistory({ submissions: [row] }, "asn_test"));
});

test("version numbers follow the snapshot even for equally timed receipts", () => {
  const first = {limit:100, page:1, total:101, version:"f".repeat(64), has_more:true,
    submissions:Array.from({length:100},(_,i)=>({...row,submission_id:"bsub_"+(101-i)}))};
  const initial = parseSubmissionHistory(first, "asn_test");
  assert.equal(initial.submissions[0]?.ordinal,101);
  assert.equal(initial.submissions[99]?.ordinal,2);
  const cursor = {...initial.pagination!,page:2};
  const last = {...first,page:2,submissions:[row],has_more:false};
  assert.equal(parseSubmissionHistory(last,"asn_test",cursor).submissions[0]?.ordinal,1);
  assert.equal(historyPath("asn_test",cursor),"/v1/assignments/asn_test/history?page=2&version="+cursor.version);
  assert.equal(parseSubmissionHistory({submissions:[row],has_more:true},"asn_test").submissions[0]?.ordinal,undefined);
  for (const patch of [{page:1},{page:2.5},{total:100},{total:102},{version:"d".repeat(64)},
    {has_more:true},{limit:50},{submissions:[]},{submissions:[row,{...row,submission_id:"bsub_another"}]}]) {
    assert.throws(()=>parseSubmissionHistory({...last,...patch},"asn_test",cursor));
  }
  assert.throws(()=>parseSubmissionHistory(last,"asn_test"));
  assert.throws(()=>parseSubmissionHistory({submissions:[row],has_more:false},"asn_test",cursor));
  for (const patch of [{page:-1},{page:1e9},{page:3},{version:"a".repeat(64)+"&extra=1"},{total:Infinity}]) {
    assert.throws(()=>historyPath("asn_test",{...cursor,...patch}));
  }
});

test("submission restoration preserves original code and never overwrites current work", async () => {
  const root = await mkdtemp(path.join(tmpdir(), "autograde-history-"));
  const target = `${root}-restore`;
  try {
    await writeFile(path.join(root, "main.cpp"), "int main(){return 0;}\n");
    const snapshot = await createSubmissionBundle(root);
    await writeFile(path.join(root, "main.cpp"), "new work");
    await assert.rejects(extractStarterBundle(snapshot.archive, target), /manifest/);
    await extractSubmissionBundle(snapshot.archive, target);
    assert.equal(await readFile(path.join(target, "main.cpp"), "utf8"), "int main(){return 0;}\n");
    assert.equal(await readFile(path.join(root, "main.cpp"), "utf8"), "new work");
    await assert.rejects(extractSubmissionBundle(snapshot.archive, target), /존재/);
  } finally {
    await rm(root, { recursive: true, force: true });
    await rm(target, { recursive: true, force: true });
  }
});
