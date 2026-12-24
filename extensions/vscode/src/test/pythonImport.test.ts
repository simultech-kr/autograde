import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { renameSync, writeFileSync } from "node:fs";
import { link, mkdir, mkdtemp, readFile, rename, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import * as path from "node:path";
import test, { type TestContext } from "node:test";
import { writeWorkspaceMarker } from "../bundle";
import type { LearningCheckpointScope } from "../learningCheckpoint";
import { readPythonImport, readPythonTarget } from "../pythonImport";
import { symlinkDirectory, symlinkFileOrSkip } from "./filesystemFixtures";

const digest = (text: string) => createHash("sha256").update(text).digest("hex");
const current = () => {};
const sourceText = "\uFEFF# 실습\r\nprint('답')\r\n";
const sourceLf = "# 실습\nprint('답')\n";

async function setup(t: TestContext) {
  const parent = await mkdtemp(path.join(tmpdir(), "ag-private-import-"));
  t.after(() => rm(parent, { recursive: true, force: true }));
  const rootPath = path.join(parent, "내 과제");
  const scope: LearningCheckpointScope = {
    rootPath, baseUrl: "https://example.edu", assignmentId: "lab-a", generation: 1, scheme: "file", authority: "",
  };
  await mkdir(rootPath);
  await writeWorkspaceMarker(rootPath, { schemaVersion: 1, serviceBaseUrl: scope.baseUrl, assignmentId: scope.assignmentId });
  const source = path.join(parent, "연습 main (1).py"), target = path.join(rootPath, "main.py");
  await writeFile(source, sourceText);
  await writeFile(target, "");
  return { parent, scope, source, target, marker: path.join(rootPath, ".autograde", "assignment.json") };
}

test("a selected Unicode .py and an empty main.py yield independent raw digests without writing", async t => {
  const { source, target, scope } = await setup(t);
  assert.deepEqual(await readPythonImport(source), { text: sourceLf, digest: digest(sourceText) });
  assert.deepEqual(await readPythonTarget(scope, current), { text: "", digest: digest("") });
  assert.equal(await readFile(source, "utf8"), sourceText);
  assert.equal(await readFile(target, "utf8"), "");
  await writeFile(target, sourceText);
  assert.deepEqual(await readPythonTarget({ ...scope, scheme: "vscode-remote", authority: "wsl+Ubuntu-24.04" }, current),
    { text: sourceLf, digest: digest(sourceText) });
  await writeFile(target, sourceLf);
  assert.deepEqual(await readPythonTarget(scope, current), { text: sourceLf, digest: digest(sourceLf) });
});

test("the 512 KiB ceiling counts raw bytes, including the BOM and CRLF", async t => {
  const { source, target, scope } = await setup(t);
  const exact = sourceText + "#".repeat(512 * 1024 - Buffer.byteLength(sourceText));
  await writeFile(source, exact);
  assert.equal((await readPythonImport(source)).digest, digest(exact));
  await writeFile(source, exact + "x");
  await writeFile(target, exact + "x");
  await assert.rejects(readPythonImport(source), /512 KiB/);
  await assert.rejects(readPythonTarget(scope, current), /512 KiB/);
});

test("invalid or empty imports are rejected with Korean guidance and no path or code disclosure", async t => {
  const { parent, source, target, scope } = await setup(t);
  const safe = (error: Error) => {
    assert.match(error.message, /[가-힣]/);
    assert.doesNotMatch(error.message, /ag-private-import|연습 main|PRIVATE-CODE|ENOENT|EISDIR/);
    return true;
  };
  for (const name of ["sample.py", path.join(parent, "PRIVATE-CODE.py"), path.join(parent, "main.py.txt"),
    parent + path.sep + ".." + path.sep + "test.py"]) {
    await assert.rejects(readPythonImport(name), safe);
  }
  for (const data of ["", "\uFEFF \r\n", "PRIVATE-CODE\0", "PRIVATE-CODE\x01", Buffer.from([0xc3, 0x28])]) {
    await writeFile(source, data);
    await assert.rejects(readPythonImport(source), safe);
  }
  await writeFile(target, "PRIVATE-CODE\0");
  await assert.rejects(readPythonTarget(scope, current), safe);
  await assert.rejects(readPythonTarget(scope, () => { throw new Error(parent + "/PRIVATE-CODE"); }), safe);
});

test("a different course, authority, server or marker never selects an unrelated main.py", async t => {
  const { parent, scope, target, marker } = await setup(t);
  for (const patch of [{ assignmentId: "lab-b" }, { baseUrl: "https://other.edu" }, { rootPath: parent },
    { scheme: "untitled" }, { scheme: "vscode-remote", authority: "ssh-remote+other" }, { authority: "foreign" }]) {
    await assert.rejects(readPythonTarget({ ...scope, ...patch }, current), /과제/);
  }
  const nested = path.join(scope.rootPath, "src");
  await mkdir(nested);
  await rename(target, path.join(nested, "main.py"));
  await writeFile(path.join(scope.rootPath, "Main.py"), "# wrong case");
  await assert.rejects(readPythonTarget(scope, current), /최상위/);
  await writeFile(marker, "{}");
  await assert.rejects(readPythonTarget(scope, current), /과제 정보/);
});

test("hard links and directory aliases, including Windows junctions, cannot redirect either side", async t => {
  const { parent, scope, target, source, marker } = await setup(t);
  const alias = path.join(parent, "alias");
  await symlinkDirectory(scope.rootPath, alias);
  await writeFile(target, "print(1)");
  await assert.rejects(readPythonImport(path.join(alias, "main.py")), /링크/);
  await assert.rejects(readPythonTarget({ ...scope, rootPath: alias }, current), /과제 정보/);
  await rm(target);
  await link(source, target);
  await assert.rejects(readPythonImport(source), /링크/);
  await assert.rejects(readPythonTarget(scope, current), /링크/);
  await rm(target);
  await writeFile(target, "");
  await link(marker, path.join(parent, "marker-copy"));
  await assert.rejects(readPythonTarget(scope, current), /과제 정보/);
});

test("source and target file symlinks are rejected before reading", async t => {
  const { scope, source, target } = await setup(t);
  await rm(target);
  if (!await symlinkFileOrSkip(t, source, target)) return;
  await assert.rejects(readPythonImport(target), /링크/);
  await assert.rejects(readPythonTarget(scope, current), /링크/);
});

test("a replaced file of the same size or a changed marker interrupts a read", async t => {
  const { scope, target, marker } = await setup(t);
  await writeFile(target, "print(0)");
  let calls = 0;
  await assert.rejects(readPythonTarget(scope, () => {
    if (++calls === 2) {
      renameSync(target, target + ".old");
      writeFileSync(target, "print(1)");
    }
  }), /변경/);
  calls = 0;
  await assert.rejects(readPythonTarget(scope, () => {
    if (++calls === 3) writeFileSync(marker, "{}");
  }), /과제 정보/);
  assert.equal(await readFile(target, "utf8"), "print(1)");
});
