// Disposable opaque-origin frame. The parent owns its lifetime and timeout.
"use strict";
addEventListener("message", event => {
  if (event.source !== parent || event.ports.length !== 1) return;
  const port = event.ports[0];
  const {worker, payload, code, inputs} = event.data;
  try {
    const url = URL.createObjectURL(new Blob([worker], {type: "text/javascript"}));
    const job = new Worker(url);
    job.onerror = () => port.postMessage(null);
    const channel = new MessageChannel();
    channel.port1.onmessage = result => {
      job.terminate();
      URL.revokeObjectURL(url);
      port.postMessage(result.data);
    };
    job.postMessage({payload, code, inputs}, [channel.port2]);
  } catch {
    port.postMessage(null);
  }
}, {once: true});
