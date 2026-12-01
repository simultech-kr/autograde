// This program runs in a fresh local process. Only the memory-backed WASI
// descriptors below are imported by CPython. Node paths and IPC stay on this side.
import { readFileSync, writeSync } from "node:fs";
import { isMainThread, parentPort, Worker, workerData } from "node:worker_threads";

if (isMainThread) {
  // The supervisor remains responsive even while Python is in an infinite loop.
  process.once("disconnect", () => process.exit(0));
  process.once("message", job => {
    const worker = new Worker(new URL(import.meta.url), {
      workerData: job,
      resourceLimits: { maxOldGenerationSizeMb: 64, maxYoungGenerationSizeMb: 16 },
    });
    let finished = false;
    let started = false;
    function finish(result) {
      if (finished) return;
      finished = true;
      process.send(result, () => process.exit(0));
    }
    worker.on("message", message => {
      if (message.status === "started") {
        started = true;
        process.send(message);
      } else {
        finish(message);
      }
    });
    worker.on("error", () => finish({ status: started ? "runtime_error" : "unavailable" }));
    worker.on("exit", () => finish({ status: started ? "runtime_error" : "unavailable" }));
  });
} else {
  parentPort.postMessage(await execute(workerData));
}

async function execute({ input, outputLimit }) {
  const { WASI, File, OpenFile, Directory, ConsoleStdout, PreopenDirectory, wasi: errno } =
    await import("./local-python/shim/dist/index.js");
  const binary = readFileSync(new URL("./local-python/python.wasm", import.meta.url));
  const stdlib = readFileSync(new URL("./local-python/python312.zip", import.meta.url));
  const root = new Map([
    [".runtime", new Directory([["lib", new Directory([
      ["python312.zip", new File(stdlib, { readonly: true })],
    ])]])],
    ["tmp", new Directory([])],
  ]);
  for (const source of input.files) {
    const parts = source.path.split("/");
    const name = parts.pop();
    let directory = root;
    for (const part of parts) {
      if (!directory.has(part)) directory.set(part, new Directory([]));
      directory = directory.get(part).contents;
    }
    directory.set(name, new File(Buffer.from(source.content)));
  }

  let written = 0;
  const outputLimitReached = new Error("output limit");
  function output(fd, bytes) {
    const size = Math.min(bytes.length, outputLimit - written);
    let offset = 0;
    while (offset < size) {
      offset += writeSync(fd, bytes, offset, size - offset);
    }
    written += size;
    if (size < bytes.length) throw outputLimitReached;
  }
  const args = ["python", "-B", "-S", "-u", "/" + input.entrypoint];
  const env = ["PYTHONHOME=/.runtime", "PYTHONUTF8=1", "PYTHONPATH=/"];
  const stdin = new OpenFile(new File(Buffer.from(input.stdin), { readonly: true }));
  const sandbox = new WASI(args, env, [
    stdin,
    new ConsoleStdout(bytes => output(1, bytes)),
    new ConsoleStdout(bytes => output(2, bytes)),
    new PreopenDirectory("/", root),
  ], { debug: false });
  const imports = sandbox.wasiImport;

  // The pinned shim sizes argv using JS string lengths. WASI argv uses UTF-8.
  imports.args_sizes_get = (count, size) => {
    const memory = new DataView(sandbox.inst.exports.memory.buffer);
    memory.setUint32(count, args.length, true);
    memory.setUint32(size, args.reduce((n, arg) => n + Buffer.byteLength(arg) + 1, 0), true);
    return errno.ERRNO_SUCCESS;
  };
  for (const name of ["sock_accept", "sock_recv", "sock_send", "sock_shutdown"]) {
    imports[name] = () => errno.ERRNO_NOTSUP;
  }

  // The shim stores writable file bytes outside the guest's linear memory.
  // Charge growth, including sparse offsets and explicit truncation, before
  // the shim allocates. Unlinking a file may leave an open descriptor to it.
  let space = 8n * 1024n * 1024n;
  function restrictFile(fd) {
    function reserve(end) {
      if (fd.file.readonly) return errno.ERRNO_ROFS;
      if (end < 0n) return errno.ERRNO_INVAL;
      const growth = end - fd.file.size;
      if (growth > space) return errno.ERRNO_NOSPC;
      if (growth > 0n) space -= growth;
      return errno.ERRNO_SUCCESS;
    }
    const changeSize = fd.fd_filestat_set_size.bind(fd);
    const write = fd.fd_write.bind(fd);
    const pwrite = fd.fd_pwrite.bind(fd);
    fd.fd_allocate = () => errno.ERRNO_NOTSUP;
    fd.fd_filestat_set_size = size => reserve(size) || changeSize(size);
    fd.fd_write = data => {
      const ret = reserve(fd.file_pos + BigInt(data.byteLength));
      return ret ? { ret, nwritten: 0 } : write(data);
    };
    fd.fd_pwrite = (data, offset) => {
      const ret = reserve(offset + BigInt(data.byteLength));
      return ret ? { ret, nwritten: 0 } : pwrite(data, offset);
    };
  }
  restrictFile(stdin);
  const open = imports.path_open;
  imports.path_open = (...params) => {
    // The shim appends new descriptors, even when a previous one was closed.
    if (sandbox.fds.length >= 8192) return errno.ERRNO_MFILE;
    const error = open(...params);
    if (!error) {
      const fd = sandbox.fds.at(-1);
      if (fd instanceof OpenFile) restrictFile(fd);
    }
    return error;
  };

  const { instance } = await WebAssembly.instantiate(binary, { wasi_snapshot_preview1: imports });
  parentPort.postMessage({ status: "started" });
  try {
    const exitCode = sandbox.start(instance);
    return { status: exitCode === 0 ? "completed" : "runtime_error", exitCode };
  } catch (error) {
    return { status: error === outputLimitReached ? "output_limit" : "runtime_error" };
  }
}
