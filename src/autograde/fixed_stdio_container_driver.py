"""Unprivileged, disposable OCI adapter; receives no expected outputs or grades.

This file is mounted read-only with one source and one current input. Its
response is *untrusted execution evidence*, never an authoritative score.
"""
import sys

ROOT = "/workspace/submission"


def check_python_syntax():
    """Run only in the separate, time-limited Python compiler process."""
    try:
        with open(f"{ROOT}/main.py", "rb") as source:
            compile(source.read(), "main.py", "exec")
    except SyntaxError as error:
        # Emit a closed category and a source position, never source or the
        # compiler message (which can contain submitted identifiers and text).
        if isinstance(error, TabError):
            category = "TabError"
        elif isinstance(error, IndentationError):
            category = "IndentationError"
        elif error.msg == "expected ':'":
            category = "MissingColon"
        elif error.msg.endswith("was never closed"):
            category = "UnclosedBracket"
        elif "unterminated string literal" in error.msg:
            category = "UnclosedString"
        else:
            category = "SyntaxError"
        column = f":{error.offset}" if error.offset and error.offset > 0 else ""
        print(f"main.py:{error.lineno}{column}: error: {category}", file=sys.stderr)
        return 1
    return 0


# A submission's first Python input gets a separate, timed syntax process.
# That process needs none of the supervisor or protocol modules.
if __name__ == "__main__" and sys.argv[1:] == ["--check-python"]:
    raise SystemExit(check_python_syntax())

import binascii
import json
import os
import selectors
import signal
import subprocess
import time

LIMIT = 65536


def execute(argv, seconds, stdin_path):
    with open(stdin_path, "rb") as incoming:
        process = subprocess.Popen(argv, stdin=incoming, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, cwd="/tmp", start_new_session=True,
            env={"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": "/tmp", "TMPDIR": "/tmp", "LANG": "C.UTF-8"})
    output = {"stdout": bytearray(), "stderr": bytearray()}
    deadline, failure = time.monotonic() + seconds, None
    with selectors.DefaultSelector() as selector:
        for stream, name in ((process.stdout, "stdout"), (process.stderr, "stderr")):
            os.set_blocking(stream.fileno(), False)
            selector.register(stream, selectors.EVENT_READ, name)
        try:
            while selector.get_map():
                if time.monotonic() >= deadline:
                    failure = "time_limit"
                    break
                for key, _ in selector.select(.02):
                    block = os.read(key.fileobj.fileno(), 4096)
                    if not block:
                        selector.unregister(key.fileobj)
                    else:
                        remaining = LIMIT - sum(map(len, output.values()))
                        output[key.data].extend(block[:max(remaining, 0)])
                        if len(block) > remaining:
                            failure = "output_limit"
                            break
                if failure:
                    break
            if failure is None:
                try:
                    process.wait(timeout=max(.01, deadline - time.monotonic()))
                except subprocess.TimeoutExpired:
                    failure = "time_limit"
        finally:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait(timeout=2)
            process.stdout.close()
            process.stderr.close()
    return {"status": process.returncode, "failure": failure,
            "stdout": binascii.b2a_base64(output["stdout"], newline=False).decode("ascii"),
            "stderr": binascii.b2a_base64(output["stderr"], newline=False).decode("ascii")}


def main():
    with open(f"{ROOT}/request.json", encoding="utf-8") as stream:
        request = json.load(stream)
    empty = f"{ROOT}/empty.in"
    language, stage = request["language"], request["stage"]
    first = (language, stage) == ("python", "python_first")
    if language not in {"c", "cpp", "python"} or (not first and stage not in {"compile", "run"}):
        raise ValueError("unsupported fixed execution request")
    if language == "python":
        if sys.version_info[:2] != (3, 12):
            raise RuntimeError("python_3_12_required")
        interpreter = [sys.executable, "-I", "-B", "-X", "utf8"]
        check = [*interpreter, __file__, "--check-python"]
        run = [*interpreter, f"{ROOT}/main.py"]
        if stage == "run":
            # Later cases still start an isolated interpreter for the same
            # source bytes. Report only what this container actually did.
            return {"compile": None, "run": execute(run, min(2, request["seconds"]), f"{ROOT}/stdin.in")}
        if first:
            # Use a separate process for the known-good probe. Never execute
            # student code if the interpreter cannot compile a trusted literal.
            probe = execute([*interpreter, "-c", "compile(b'pass\\n', 'main.py', 'exec')"],
                            15, empty)
            if probe["status"] or probe["failure"] or probe["stdout"] or probe["stderr"]:
                raise RuntimeError("python_toolchain_unavailable")
    else:
        source = f"{ROOT}/main.c" if language == "c" else f"{ROOT}/main.cpp"
        check = ["/usr/bin/gcc" if language == "c" else "/usr/bin/g++",
            "-std=c17" if language == "c" else "-std=c++17", source, "-o", "/tmp/answer"]
        run = ["/tmp/answer"]
    compiled = execute(check, min(15, request["seconds"]) if stage == "compile" else 15, empty)
    result = {"compile": compiled, "run": None}
    if stage != "compile" and not compiled["status"] and not compiled["failure"]:
        result["run"] = execute(run, min(2, request["seconds"]), f"{ROOT}/stdin.in")
    return result


if __name__ == "__main__":
    print(json.dumps(main()), flush=True)
