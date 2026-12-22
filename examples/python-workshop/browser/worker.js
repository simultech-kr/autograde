// Return results on a private, one-use channel. Ignore general worker messages.
self.addEventListener("message", async event => {
  const reply = event.ports[0].postMessage.bind(event.ports[0]);
  const {payload, code, inputs} = event.data;
  try {
    reply(await runPythonBatch(payload, code, inputs));
  } catch {
    reply(null);
  }
}, {once: true});
