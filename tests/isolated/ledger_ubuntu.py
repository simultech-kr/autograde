"""Exchange three bounded, signed status replies with an isolated Mac or Ubuntu trial."""
from base64 import b64decode, b64encode
from contextlib import contextmanager
import json
import os
import secrets
from select import select
import subprocess
from time import monotonic

from check_offline_order_ubuntu import SETUP
from prepare_installed_ubuntu50 import APT, BASE, Engine
from scripts.delivery_signature.verify import _require, _unique

# Give tar exactly the archive bytes. stdin stays open for the subsequent JSON lines.
_TAR = "tar --no-same-owner --no-same-permissions -xf -"
_GUEST = SETUP.replace(_TAR, 'set -o pipefail\nhead -c "$3" | ' + _TAR + " --ignore-zeros").replace(
    "python3.12 -ISB trial.py", "python3.12 -u -ISB trial.py")
_FAIL = "Unexpected school exchange."


def _send(pipe, data, deadline):
    pending = memoryview(data)
    while pending:
        _require(select([], [pipe], [], max(0, deadline - monotonic()))[1], "Trial input timed out.")
        try:
            size = os.write(pipe.fileno(), pending)
        except BlockingIOError:
            continue
        _require(size > 0, _FAIL)
        pending = pending[size:]


def _messages(pipe, deadline):
    pending = bytearray()
    while True:
        _require(select([pipe], [], [], max(0, deadline - monotonic()))[0], "Trial output timed out.")
        data = os.read(pipe.fileno(), 8192)
        if not data:
            _require(not pending, _FAIL)
            return
        pending.extend(data)
        _require(len(pending) <= 256 << 10, _FAIL)
        while b"\n" in pending:
            line, _, pending = pending.partition(b"\n")
            message = json.loads(line, object_pairs_hook=_unique)
            _require(type(message) is dict, _FAIL)
            yield message


def _exchange(process, answer, stream=None, length=0):
    deadline = monotonic() + 900
    try:
        os.set_blocking(process.stdin.fileno(), False)
        while length:
            chunk = stream.read(min(1 << 20, length))
            _require(0 < len(chunk) <= length, "Incomplete trial archive.")
            _send(process.stdin, chunk, deadline)
            length -= len(chunk)
        messages = _messages(process.stdout, deadline)
        requests = set()
        for state in ("active", "cancelled", "replaced"):
            message = next(messages, {})
            _require(message.keys() == {"ask", "request"} and message["ask"] == state, _FAIL)
            text = message["request"]
            _require(isinstance(text, str) and 0 < len(text) <= 1368, _FAIL)
            query = b64decode(text, validate=True)
            _require(0 < len(query) <= 1024 and query not in requests, _FAIL)
            requests.add(query)
            response, signature = answer(query, state)
            _require(0 < len(response) <= 1024 and 0 < len(signature) <= 4096, _FAIL)
            payload = dict(response=b64encode(response).decode("ascii"), signature=b64encode(signature).decode("ascii"))
            _send(process.stdin, json.dumps(payload).encode("ascii") + b"\n", deadline)
        process.stdin.close()
        result = next(messages, {})
        _require(result.keys() == {"result"} and type(result["result"]) is dict, _FAIL)
        _require(next(messages, None) is None, "Extra trial output.")
        _require(process.wait(timeout=max(0, deadline - monotonic())) == 0, "Trial failed.")
        return result["result"]
    except subprocess.TimeoutExpired:
        raise ValueError("Trial shutdown timed out.") from None
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=10)
        process.stdin.close()
        process.stdout.close()


def talk(process, answer):
    """Run the same exchange against a local trial with stdin and stdout pipes."""
    return _exchange(process, answer)


@contextmanager
def prepared(arch):
    """Only a blank Ubuntu fixture accesses APT. All delivery containers are offline and disposable."""
    _require(arch in ("arm64", "amd64") and SETUP.count(_TAR) == 1, "Unexpected trial configuration.")
    engine = Engine(secrets.token_hex(16), arch)
    _require(engine.docker("image", "inspect", "--platform", engine.platform, "--format",
                           "{{.Os}}/{{.Architecture}}", BASE) == engine.platform, "Missing pinned Ubuntu base.")
    packages = APT.replace("python3.12-venv git libatomic1", "python3.12 openssh-client").replace(
        "dpkg-query -W python3.12 python3.12-venv", "dpkg-query -W python3.12 openssh-client")
    if arch == "amd64":
        packages = packages.replace("ports.ubuntu.com/ubuntu-ports/", "archive.ubuntu.com/ubuntu/")
    images = []

    def execute(stream, target, edition, answer):
        _require(target == "ubuntu-" + arch and edition in ("standard", "google"), "Wrong trial profile.")
        length = os.fstat(stream.fileno()).st_size
        _require(stream.tell() == 0 and 0 < length <= 512 << 20 and length % 512 == 0, "Wrong trial archive.")
        with engine.container(images[0], "bash", "-ec", _GUEST, "trial", target, edition, str(length)) as guest:
            with subprocess.Popen([*engine.command, "start", "-ai", guest], env=engine.env, stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0) as process:
                return _exchange(process, answer, stream, length)

    try:
        with engine.container(BASE, "bash", "-ec", packages, online=True) as apt:
            engine.docker("start", "-a", apt)
            images.append(engine.commit(apt))
        yield execute
    finally:
        engine.clean(images)
