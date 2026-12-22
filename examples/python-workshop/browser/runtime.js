// Run in a disposable dedicated Worker, inside the practice page's opaque frame.
// The caller owns wall time, cleanup and validation of untrusted messages.
async function runPythonBatch({assets, trace}, code, inputs) {
  if (typeof code !== "string" || code.length > 65536 || !Array.isArray(inputs) ||
      !inputs.length || inputs.length > 32 ||
      inputs.some(value => typeof value !== "string" || value.length > 65536)) {
    throw new Error("코드와 입력의 길이를 확인하세요.");
  }
  const base = "https://pyodide.invalid/";
  const unavailable = () => { throw new Error("오프라인 실습에서는 외부 파일을 읽을 수 없습니다."); };
  // The unmodified loader expects URL-shaped keys. Resolve exactly three local
  // byte arrays without ever passing a URL to native fetch, even on failure.
  self.fetch = async key => {
    const url = String(key);
    const name = url.slice(base.length);
    if (!url.startsWith(base) || !Object.hasOwn(assets, name)) return unavailable();
    const encoded = assets[name];
    let bytes;
    if (Uint8Array.fromBase64) {
      bytes = Uint8Array.fromBase64(encoded);
    } else {
      const data = atob(encoded);
      bytes = new Uint8Array(data.length);
      for (let i = 0; i < bytes.length; i++) bytes[i] = data.charCodeAt(i);
    }
    const type = name.endsWith(".wasm") ? "application/wasm" : "application/octet-stream";
    return new Response(bytes, {headers: {"Content-Type": type}});
  };
  let python;
  try {
    python = await loadPyodide({
      indexURL: base,
      jsglobals: Object.create(null),
      stdin: () => null,
      stdout: () => {},
      stderr: () => {},
    });
  } finally {
    self.fetch = unavailable;
  }
  // No string interpolation of student source into either JS or our Python
  // wrapper. Python globals and streams are fresh per input. The interpreter
  // is shared within a batch, so these results are never official grades.
  python.globals.set("_batch", JSON.stringify({code, inputs, trace: trace === true}));
  return JSON.parse(python.runPython(PYTHON_EXERCISE));
}

const PYTHON_EXERCISE = `
import io
import json
import sys
import types

class _Buffer(io.RawIOBase):
    def __init__(self):
        super().__init__()
        self.data = bytearray()
        self.overflow = False

    def writable(self):
        return True

    def write(self, data):
        size = memoryview(data).nbytes
        if len(self.data) + size > 8192:
            self.overflow = True
            raise ValueError("출력은 8,192바이트까지 확인할 수 있습니다.")
        self.data.extend(bytes(data))
        return size

def _signal_probe(source, text, program):
    # Only the short, single-loop classroom example supports this view.
    import ast
    if len(source) > 2048 or len(text) > 100 or sys.gettrace() is not None:
        return None
    tokens = text.split()
    if not 2 <= len(tokens) <= 11 or any(not t.isdecimal() for t in tokens):
        return None
    count, *expected = map(int, tokens)
    if count != len(expected) or max(expected) > 100:
        return None
    tree = ast.parse(source)
    if len(tree.body) != 4 or not isinstance(tree.body[0], ast.FunctionDef):
        return None
    fn = tree.body[0]
    if (fn.name != "longest_run" or fn.decorator_list or len(fn.body) != 4
            or ast.unparse(fn.args) != "readings" or fn.returns is not None
            or ast.unparse(fn.body[3]) != "return best"
            or [ast.unparse(stmt) for stmt in tree.body[1:]] != [
                "n = int(input())", "readings = list(map(int, input().split()))",
                "print(longest_run(readings))"]):
        return None
    loop = fn.body[2]
    if not (isinstance(loop, ast.For) and not loop.orelse and isinstance(fn.body[3], ast.Return)
            and isinstance(loop.target, ast.Name) and loop.target.id == "signal"
            and isinstance(loop.iter, ast.Name) and loop.iter.id == "readings"):
        return None
    for node in ast.walk(fn):
        if node is fn or node is loop or node is fn.body[3]:
            continue
        if isinstance(node, ast.stmt) and not isinstance(node, (ast.Assign, ast.AugAssign, ast.If, ast.Pass)):
            return None
        if isinstance(node, ast.expr) and not isinstance(node, (
                ast.Name, ast.Constant, ast.Compare, ast.BinOp, ast.UnaryOp, ast.BoolOp, ast.Call)):
            return None
        if isinstance(node, ast.Call) and not (isinstance(node.func, ast.Name) and node.func.id == "max"):
            return None
    target = next((c for c in program.co_consts if isinstance(c, types.CodeType)
                   and c.co_name == fn.name), None)
    rows = []
    # The loop header is revisited after the body, including the last item.
    started = False
    def observe(frame, event, arg):
        nonlocal started
        if frame.f_code is not target:
            return None
        if event == "call":
            if started:
                rows.clear()
                return None
            started = True
        if event == "line" and frame.f_lineno == loop.lineno:
            values = frame.f_locals
            if "signal" in values:
                row = {key: values.get(key) for key in ("signal", "current", "best")}
                if (len(rows) >= count or any(type(n) is not int or not 0 <= n <= 100 for n in row.values())
                        or row["signal"] != expected[len(rows)]):
                    rows.clear()
                    frame.f_trace = None
                    return None
                rows.append(row)
        return observe
    return observe, rows, count

def _one(source, text, trace=False):
    output, diagnostic = _Buffer(), _Buffer()
    streams = (sys.stdin, sys.stdout, sys.stderr, sys.argv, sys.modules["__main__"])
    main = types.ModuleType("__main__")
    main.__file__ = "main.py"
    error, line = "", None
    probe = None
    try:
        sys.modules["__main__"] = main
        sys.argv = ["main.py"]
        sys.stdin = io.TextIOWrapper(io.BytesIO(text.encode()), encoding="utf-8")
        sys.stdout = io.TextIOWrapper(output, encoding="utf-8", write_through=True)
        sys.stderr = io.TextIOWrapper(diagnostic, encoding="utf-8", write_through=True)
        program = compile(source, main.__file__, "exec", dont_inherit=True)
        if trace:
            try:
                probe = _signal_probe(source, text, program)
                if probe:
                    sys.settrace(probe[0])
            except Exception:
                probe = None
        try:
            exec(program, vars(main))
        finally:
            if probe:
                sys.settrace(None)
    except BaseException as exc:
        if not (isinstance(exc, SystemExit) and (exc.code is None or exc.code == 0)):
            error = f"{type(exc).__name__}: {str(exc)[:450]}"
            trace = exc.__traceback__
            while trace:
                if trace.tb_frame.f_code.co_filename == "main.py":
                    line = trace.tb_lineno
                trace = trace.tb_next
            if isinstance(exc, SyntaxError) and exc.filename == "main.py":
                line = exc.lineno
                error = f"{type(exc).__name__}: {exc.msg[:450]}"
    finally:
        if output.overflow or diagnostic.overflow:
            error = "출력이 8,192바이트를 넘었습니다. 반복문과 print() 위치를 확인하세요."
        stdout = output.data[:8192].decode("utf-8", "replace")
        sys.stdin, sys.stdout, sys.stderr, sys.argv, sys.modules["__main__"] = streams
    result = {"stdout": stdout, "error": error[:512], "line": line}
    if probe and not error and len(probe[1]) == probe[2] and stdout.strip() == str(probe[1][-1]["best"]):
        result["trace"] = probe[1]
    return result

_request = json.loads(_batch)
json.dumps({
    "version": sys.version.split()[0],
    "results": [_one(_request["code"], text, _request.get("trace") is True) for text in _request["inputs"]],
})
`;
