// One interpreter per input, even when two inputs are identical. The bridge
// destroys its worker on reply. Keep only two opaque frames live at once.
async function runBatch(source, inputs, signal, progress) {
  const cancellation = new AbortController();
  const stop = () => cancellation.abort();
  const values = Array.from(inputs);
  const rows = new Array(values.length);
  let next = 0, completed = 0;
  async function consume() {
    while (next < values.length) {
      cancellation.signal.throwIfAborted();
      const index = next++;
      const [row] = await runOneInput(source, [values[index]], cancellation.signal);
      cancellation.signal.throwIfAborted();
      rows[index] = row;
      completed++;
      if (progress) progress(completed, rows.length);
    }
  }
  signal.throwIfAborted();
  signal.addEventListener("abort", stop, {once:true});
  try {
    await Promise.all([consume(), consume()]);
    return rows;
  } finally {
    signal.removeEventListener("abort", stop);
    stop();
  }
}

function simulate(source, tests, signal, progress) {
  return runBatch(source, tests.map(test => test.input), signal, progress);
}
