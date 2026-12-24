// The only programs evaluated here are these two fixed, public probes.
// A module attribute survives a new __main__ within one interpreter. Reusing
// that interpreter for the second batch would produce the wrong answer.
const examplesCode = `import sys
sys._autograde_desk_probe = True
n = int(input())
print((max(0, n - 30) + 9) // 10 * 500)`;
const isolationCode = `import sys
print("이전 실행" if hasattr(sys, "_autograde_desk_probe") else input())
print(input())`;
async function probe(source, inputs, expected, signal) {
  if (!window.Worker || !window.WebAssembly || !window.MessageChannel || !signal) return "unsupported";
  try {
    const rows = await runBatch(source, inputs, signal);
    if (rows.some(row => row.error)) return "runtime";
    return rows.every((row, i) => row.stdout === expected[i]) ? "ok" : "mismatch";
  } catch (error) {
    return error.message?.includes("12초") ? "timeout" : "runtime";
  }
}

async function runChecks(signal, phase) {
  phase("examples");
  const examples = await probe(examplesCode, ["30\n", "31\n", "41\n"], ["0\n", "500\n", "1000\n"], signal);
  let isolation = "skipped";
  if (examples === "ok" && !signal.aborted) {
    phase("isolation");
    isolation = await probe(isolationCode, ["파이썬\n실습\n"], ["파이썬\n실습\n"], signal);
  }
  return {examples, isolation};
}
