import assert from "node:assert/strict";
import fs = require("node:fs/promises");
import { tmpdir } from "node:os";
import * as path from "node:path";
import test, { type TestContext } from "node:test";
import { createSubmissionBundle, extractSubmissionBundle, writeWorkspaceMarker } from "../bundle";
import { findSafeStarterPreview } from "../bundleWorkspace";
import { isPythonDownloadCopy, reviewPythonDownloads } from "../pythonSubmission";
import { saveAssignmentDocuments } from "../submissionPreflight";

async function fixture(t: TestContext) {
  const parent = await fs.mkdtemp(path.join(tmpdir(), "ag-python-download-"));
  t.after(() => fs.rm(parent, { recursive: true, force: true }));
  const root = path.join(parent, "selected");
  await fs.mkdir(root);
  await writeWorkspaceMarker(root, { schemaVersion: 1, serviceBaseUrl: "https://example.org", assignmentId: "lesson" });
  return { root, parent };
}

test("only numbered browser downloads at the root qualify", () => {
  for (const name of ["main (1).py", "main(12).py", "MAIN (13).PY", "main-2.py", "main 2.py"]) {
    assert.ok(isPythonDownloadCopy(name), name);
  }
  for (const name of ["main.py", "main1.py", "main_2.py", "main (test).py", "main (3).py.txt",
    "src/main (2).py", "src\\main (3).py", "main (1).cpp", "exercise (1).py"]) {
    assert.ok(!isPythonDownloadCopy(name), name);
  }
});

test("Python submission skips reads of browser copies and sends the exact ordinary bundle without them", async t => {
  const { root, parent } = await fixture(t);
  await fs.mkdir(path.join(root, "helpers"));
  for (const name of ["main.py", "README.md", "main2.py", "helpers/main (1).py"]) {
    await fs.writeFile(path.join(root, name), "print('답안')\n");
  }
  const expected = await createSubmissionBundle(root);
  const copies = ["main (1).py", "main (20).py", "main-3.py"];
  for (const name of copies) await fs.writeFile(path.join(root, name), "private copy");
  const reads = t.mock.method(fs, "readFile");
  const captured = await createSubmissionBundle(root, { excludePythonDownloads: true });
  const paths = reads.mock.calls.map(call => path.relative(root, String(call.arguments[0]))).sort();
  reads.mock.restore();
  assert.deepEqual(paths, expected.filePaths!.map(p => path.normalize(p)).sort());
  assert.equal(captured.excludedPythonDownloads, copies.length);
  assert.deepEqual(captured.archive, expected.archive);
  assert.equal(captured.sha256, expected.sha256);
  assert.deepEqual(captured.filePaths, expected.filePaths);
  const unpacked = path.join(parent, "sent");
  await extractSubmissionBundle(captured.archive, unpacked);
  assert.equal(await fs.readFile(path.join(unpacked, "main.py"), "utf8"), "print('답안')\n");
  // Neither checkpoints nor submissions for other languages opt into this rule.
  const complete = await createSubmissionBundle(root);
  assert.equal(complete.fileCount, expected.fileCount + copies.length);
  for (const name of copies) {
    assert.ok(complete.filePaths?.includes(name));
    assert.equal(await fs.readFile(path.join(root, name), "utf8"), "private copy");
  }
});

test("only explicit continue passes the warning, review and dismissal always stop", async () => {
  const bundle = { filePaths: ["main.py"], excludedPythonDownloads: 2 };
  let opened = 0;
  const open = async () => { opened++; };
  for (const decision of ["review", "cancel", "other", "continue"]) {
    const proceed = await reviewPythonDownloads(bundle, async (message, detail, review, submit) => {
      assert.match(message, /2개/);
      assert.match(detail, /main\.py만 채점/);
      assert.match(review, /열고 확인/);
      assert.match(submit, /사본 제외/);
      return decision === "review" ? review : decision === "continue" ? submit : decision === "cancel" ? undefined : "제출";
    }, open, () => true);
    assert.equal(proceed, decision === "continue");
  }
  assert.equal(opened, 1);
  let current = true;
  assert.equal(await reviewPythonDownloads(bundle, async (_, __, ___, submit) => {
    current = false;
    return submit;
  }, open, () => current), false);
  assert.equal(await reviewPythonDownloads({}, async () => assert.fail(), open, () => true), true);
});

test("only an exact root main.py may be reviewed or submitted alongside numbered copies", async t => {
  const { root } = await fixture(t);
  await fs.writeFile(path.join(root, "README.md"), "notes");
  await fs.writeFile(path.join(root, "main (1).py"), "print(2)");
  const bundle = await createSubmissionBundle(root, { excludePythonDownloads: true });
  await assert.rejects(reviewPythonDownloads(bundle, async () => assert.fail(), async () => assert.fail(), () => true),
    /최상위 main\.py가 없어/);
  assert.equal(await findSafeStarterPreview(root, "main.py"), undefined);
  await fs.writeFile(path.join(root, "main.cpp"), "other language");
  await fs.writeFile(path.join(root, "main.py"), "print(1)");
  assert.equal(await findSafeStarterPreview(root, "main.py"), path.join(root, "main.py"));
});

test("the save step leaves dirty browser copies alone and still saves nested helpers", async () => {
  const root = path.resolve("course", "lesson");
  const saved: string[] = [];
  const documents = ["main (1).py", "main.py", "utils/main (1).py"].map(name => ({
    uri: { scheme: "file", fsPath: path.join(root, name) },
    get isDirty() { return !saved.includes(name); },
    save: async () => { saved.push(name); return true; },
  }));
  assert.equal(await saveAssignmentDocuments(root, () => documents, async names => {
    assert.deepEqual(names, ["main.py", path.join("utils", "main (1).py")]);
    return true;
  }, () => true, { scheme: "file" }, isPythonDownloadCopy), true);
  assert.deepEqual(saved, ["main.py", "utils/main (1).py"]);
});
