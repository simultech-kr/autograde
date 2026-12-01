import assert from "node:assert/strict";
import { execFile, type ExecFileOptionsWithStringEncoding } from "node:child_process";
import { mkdtemp, readdir, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import * as path from "node:path";
import test from "node:test";
import { findNativeCompiler, runNativePractice } from "../nativePractice";

test("local C17 and C++17 compile, include a saved header, accept stdin and leave the assignment clean", async t => {
  const root = await mkdtemp(path.join(tmpdir(), "native practice 과정-"));
  t.after(() => rm(root, { recursive: true, force: true }));
  await writeFile(path.join(root, "answer.h"), "#define FACTOR 2\n");
  for (const [entry, source] of [
    ["A & B.c", '#include "answer.h"\n#include <stdio.h>\nint main(void){int n; if(scanf("%d", &n)!=1)return 2; printf("%d\\n", n*FACTOR); return 0;}'],
    ["학습.cpp", '#include "answer.h"\n#include <iostream>\nint main(){int n; std::cin >> n; std::cout << n * FACTOR << "\\n";}'],
  ] as const) {
    await writeFile(path.join(root, entry), source);
    const signal = new AbortController().signal;
    let output = "";
    const steps: string[] = [];
    let build = "";
    // Native CI hosts without a C toolchain still exercise the unavailable path.
    const status = await runNativePractice(root, entry, signal, () => {}, async step => {
      steps.push(step.phase);
      if (step.phase === "compile") build = step.cwd;
      return new Promise<number>((resolve, reject) => {
        const options: ExecFileOptionsWithStringEncoding = { cwd: step.cwd, encoding: "utf8", timeout: 15000 };
        const child = execFile(step.program, step.args, options, (error, stdout, stderr) => {
          if (error) reject(new Error(stderr || error.message));
          else { if (step.phase === "run") output = stdout; resolve(0); }
        });
        child.stdin?.end(step.phase === "run" ? "21\n" : "");
      });
    }).catch((error: Error) => {
      if (/설치.*(요청|다시)|MSVC를 찾지/.test(error.message)) return "missing toolchain";
      throw error;
    });
    if (status === "missing toolchain") {
      assert.deepEqual(steps, []);
      t.skip("This machine has no supported system C/C++ toolchain.");
      return;
    }
    assert.match(status, /종료 코드 0/);
    assert.deepEqual(steps, ["compile", "run"]);
    assert.equal(output.trim(), "42");
    await assert.rejects(readdir(build), {code: "ENOENT"});
  }
  assert.deepEqual((await readdir(root)).sort(), ["A & B.c", "answer.h", "학습.cpp"].sort());
});

test("a Windows machine without MSVC gets installation guidance before a task is started", async () => {
  await assert.rejects(findNativeCompiler(false, "win32", {AUTOGRADE_NATIVE_TOOLCHAIN: "remote"}),
    /MSVC.*Windows SDK/);
});
