import assert from "node:assert/strict";
import { copyFile, mkdir, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import * as path from "node:path";
import test from "node:test";

import {
  MAX_LOCAL_PRACTICE_OUTPUT_BYTES,
  MAX_LOCAL_PRACTICE_STDIN_BYTES,
  runLocalPractice,
} from "../localPractice";

const script = (content: string) => ({
  entrypoint: "main.py", stdin: "", files: [{ path: "main.py", content }],
});

test("bundled CPython executes a Unicode entrypoint, sibling and package imports, stdin and stderr", async () => {
  const result = await runLocalPractice({
    entrypoint: "과제/연습.py",
    stdin: "3\n한글\n",
    files: [
      { path: "과제/연습.py", content: [
        "import sys",
        "from collections import Counter",
        "from 답 import 제곱",
        "from lib.constants import n",
        "print(sys.version_info[:2], __name__, __file__ == sys.argv[0])",
        "print(제곱(int(input())) + n, Counter(input())['한'])",
        "print('진단', file=sys.stderr)",
      ].join("\n") },
      { path: "과제/답.py", content: "def 제곱(x): return x ** 2" },
      { path: "lib/__init__.py", content: "" },
      { path: "lib/constants.py", content: "n = 2" },
    ],
  });
  assert.deepEqual(result, {
    status: "completed", exitCode: 0, stdout: "(3, 12) __main__ True\n11 1\n", stderr: "진단\n",
  });
});

test("Python reports syntax errors with the source filename and preserves explicit exit codes", async () => {
  const invalid = await runLocalPractice(script("if (:\n"));
  assert.equal(invalid.status, "runtime_error");
  assert.match(invalid.stderr, /File "\/main\.py", line 1/);
  assert.match(invalid.stderr, /SyntaxError/);
  const exit = await runLocalPractice(script("print('done', end=''); raise SystemExit(42)"));
  assert.deepEqual(exit, { status: "runtime_error", stdout: "done", stderr: "", exitCode: 42 });
});

test("only the supplied sources, guest environment and in-memory descriptors are available", async t => {
  const directory = await mkdtemp(path.join(tmpdir(), "autograde-practice-private-"));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const hostFile = path.join(directory, "host-only.txt");
  await writeFile(hostFile, "private fixture");
  const result = await runLocalPractice(script([
    "from pathlib import Path",
    "import os, importlib.util, socket, subprocess",
    `assert not Path(${JSON.stringify(hostFile)}).exists()`,
    "assert set(os.environ) == {'PYTHONHOME', 'PYTHONPATH', 'PYTHONUTF8'}",
    "assert importlib.util.find_spec('js') is None",
    "for action in (socket.socket, lambda: subprocess.run(['python', '--version'])):",
    "    try: action()",
    "    except OSError: pass",
    "    else: raise AssertionError('host capability available')",
    "p = Path('/tmp/note.txt'); p.write_text('practice'); print(p.read_text())",
  ].join("\n")));
  assert.equal(result.status, "completed", result.stderr);
  assert.equal(result.stdout, "practice\n");
  assert.equal(await readFile(hostFile, "utf8"), "private fixture");
  const next = await runLocalPractice(script("from pathlib import Path; print(Path('/tmp/note.txt').exists())"));
  assert.equal(next.stdout, "False\n");
});

test("guest memory, virtual file growth and combined stdout/stderr have separate limits", async () => {
  const memory = await runLocalPractice(script("bytearray(160 * 1024 * 1024)"));
  assert.equal(memory.status, "runtime_error");
  assert.match(memory.stderr, /MemoryError/);
  const disk = await runLocalPractice(script("open('scratch', 'wb').truncate(128 * 1024 * 1024)"));
  assert.equal(disk.status, "runtime_error");
  assert.match(disk.stderr, /No space left/);
  const output = await runLocalPractice(script([
    "import sys",
    "sys.stdout.write('a' * 32000)",
    "sys.stderr.write('b' * 50000)",
  ].join("\n")));
  assert.equal(output.status, "output_limit");
  assert.equal(output.stdout, "a".repeat(32000));
  assert.equal(output.stderr, "b".repeat(MAX_LOCAL_PRACTICE_OUTPUT_BYTES - 32000));
});

test("infinite Python loops time out and are cancellable while executing", async () => {
  const input = script("print('started');\nwhile True: pass");
  const controller = new AbortController();
  const cancelled = runLocalPractice(input, controller.signal);
  const abort = setTimeout(() => controller.abort(), 650);
  try {
    const [cancelledResult, timedOutResult] = await Promise.all([cancelled, runLocalPractice(input)]);
    assert.equal(cancelledResult.status, "cancelled");
    assert.equal(timedOutResult.status, "timeout");
    assert.equal(timedOutResult.stdout, "started\n");
    assert.equal(timedOutResult.exitCode, null);
    assert.equal((await runLocalPractice(input, controller.signal)).status, "cancelled");
  } finally {
    clearTimeout(abort);
  }
});

test("input limits and relative snapshot paths are enforced before execution", async () => {
  const safe = script("print('never')");
  for (const name of ["../secret.py", "/absolute.py", "C:\\temp\\private.py", ".config/settings.py"]) {
    const result = await runLocalPractice({ ...safe, files: [{ path: name, content: "" }], entrypoint: name });
    assert.equal(result.status, "unavailable");
  }
  const large = await runLocalPractice({ ...safe, stdin: "X".repeat(MAX_LOCAL_PRACTICE_STDIN_BYTES + 1) });
  assert.equal(large.status, "unavailable");
  assert.equal((await runLocalPractice({ ...safe, entrypoint: "absent.py" })).status, "unavailable");
});

test("an incomplete installation fails closed without starting a host Python interpreter", async t => {
  const directory = await mkdtemp(path.join(tmpdir(), "autograde-practice-install-"));
  t.after(() => rm(directory, { recursive: true, force: true }));
  await mkdir(path.join(directory, "out"));
  await mkdir(path.join(directory, "resources"));
  const runner = path.join(directory, "out", "localPractice.js");
  await copyFile(require.resolve("../localPractice"), runner);
  await copyFile(path.resolve(__dirname, "../../resources/local-practice-worker.mjs"),
    path.join(directory, "resources", "local-practice-worker.mjs"));
  const incomplete: typeof import("../localPractice") = require(runner);
  const result = await incomplete.runLocalPractice(script("print('must not execute')"));
  assert.equal(result.status, "unavailable");
  assert.equal(result.stdout, "");
  assert.match(result.stderr, /런타임/);
});
