"""One explicitly requested classmate in the disposable, loopback-only Mac lesson."""
from __future__ import annotations

from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re
import ssl
import tempfile
import threading
import time

_CLASSMATE = "990001"
# The two approved instructor examples are never supplied by the browser.
_ANSWERS = (
    ("partial.py", "b33e4bdeed80d7cfc354081c41e2c64fd617cee7dd6e380f356edc7c35e3755d", 60),
    ("solution.py", "e535bba9015f24849c9fa98b565a36a09a1e6051309063579c874abed01ade89", 100),
)
_STARTER = "sha256:f3f761ae109333a11a5bf8ee8362772f591964bdc121dc38cafdd35d6ef2c5d7"


def _require(condition):
    if not condition:
        raise ValueError("모의 수업의 학생과 제출 기록을 확인하세요.")


def _local(server):
    match = re.fullmatch(r"https://127\.0\.0\.1:([1-9][0-9]{0,4})", server.public_base_url)
    _require(match and int(match[1]) < 65536 and server.server_address[0] == "127.0.0.1"
             and server.demo_tls_context.check_hostname
             and server.demo_tls_context.verify_mode == ssl.CERT_REQUIRED)


class DemoCohort:
    """Keep the worker and one-shot guard with the room across Chrome restarts."""

    def __init__(self, demo, web, api, course, pins, assignment, bundles, samples):
        self._demo, self._web, self._api = demo, web, api
        self._course, self._assignment = course, assignment
        self._bundles, self._samples = bundles, samples
        # Do not keep any other learner's password in this worker.
        self._pin = pins.get(_CLASSMATE) if set(pins) == {_CLASSMATE, "990002", "990003"} else None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._stage = "idle"
        self._thread = None

    def start(self):
        with self._lock:
            if self._stage != "idle" or self._stop.is_set():
                return False
            self._stage = "running"
            worker = threading.Thread(target=self._run, name="trial-classmate", daemon=True)
            try:
                worker.start()
            except RuntimeError:
                self._stage = "failed"
                return False
            self._thread = worker
            return True

    def snapshot(self):
        with self._lock:
            return {"stage": self._stage}

    def close(self):
        with self._lock:
            self._stop.set()
            self._pin = None
            worker = self._thread
        if worker:
            # Never hold up application exit for an unresponsive local listener.
            worker.join(timeout=2)

    def _active(self):
        _require(not self._stop.is_set())
        _local(self._web)
        _local(self._api)
        _require(self._web.public_base_url != self._api.public_base_url
                 and self._web.demo_tls_context is self._api.demo_tls_context)

    def _sources(self):
        self._active()
        store = self._bundles.root
        _require(store.is_dir() and store.resolve() == store and store.parts[-2:] == ("data", "bundles")
                 and store.parent.parent.name.startswith("autograde-python-demo-")
                 and store.parent.parent.parent == Path(tempfile.gettempdir()).resolve())
        _require(self._pin and re.fullmatch(r"[0-9a-f]{24}", self._pin)
                 and re.fullmatch(r"py101-[0-9]{4}-[12]-[a-f0-9]{8}", self._course)
                 and re.fullmatch(r"basn_[a-zA-Z0-9_-]{1,123}", self._assignment))
        expected = Path(self._demo.__file__).resolve().parents[1] / "src/autograde/workshops/python_bicycle/instructor"
        _require(self._samples == expected == expected.resolve())
        answers = []
        for name, digest, score in _ANSWERS:
            path = expected / name
            _require(path.is_file() and not path.is_symlink() and path.stat().st_size <= 1024)
            raw = path.read_bytes()
            _require(sha256(raw).hexdigest() == digest)
            answers.append((raw, score))
        return answers

    def _accept(self, client):
        pin = self._pin
        self._active()
        code = self._demo.claim(self._web, self._course, _CLASSMATE, pin, self._assignment)
        self._active()
        record = self._demo._authorize_claim(client, code, self._assignment)
        _require(record["assignment_id"] == self._assignment and record["course_key"] == self._course
                 and record["delivery_mode"] == "bundle" and record["environment_package"] == "python-3.12"
                 and record["remote_practice_enabled"] is False)
        self._active()
        archive = client.request(f"/v1/assignments/{self._assignment}/starter")
        starter = record["starter"]
        _require(len(archive) == starter["size_bytes"] and starter["sha256"] == "sha256:" + sha256(archive).hexdigest())
        artifact = self._bundles.ingest(BytesIO(archive), expected_kind="starter", expected_sha256=starter["sha256"])
        files = {item.path: item.sha256 for item in artifact.metadata.files}
        _require(set(files) == {"main.py", "README.md"} and files["main.py"] == _STARTER)

    def _submit(self, client, raw, score, previous):
        self._active()
        bundle = self._demo._submission_bundle(self._bundles, raw)
        # One key per fixed source and assignment, including transport retries.
        key = sha256(f"trial-classmate/{self._assignment}/{bundle.digest}".encode()).hexdigest()
        self._active()
        receipt = client.request(f"/v1/assignments/{self._assignment}/submissions",
                                 archive=bundle.path.read_bytes(), expected=(202,), idempotency_key=key)["submission"]
        sid = receipt["submission_id"]
        _require(re.fullmatch(r"bsub_[a-zA-Z0-9_-]{1,123}", sid) and sid != previous)
        path = f"/v1/submissions/{sid}"
        deadline = time.monotonic() + 150
        while True:
            self._active()
            _require(receipt["assignment_id"] == self._assignment and receipt["submission_id"] == sid
                     and receipt["source_sha256"] == bundle.digest)
            if receipt["state"] == "published":
                break
            _require(receipt["state"] in ("received", "accepted", "queued", "running", "graded")
                     and time.monotonic() < deadline and not self._stop.wait(.25))
            receipt = client.request(path)["submission"]
        result = client.request(path + "/result")["result"]
        _require(result["state"] == "published" and result["submission_id"] == sid
                 and result["source_sha256"] == bundle.digest and result["score"] == score
                 and result["max_score"] == 100)
        best = result.get("previous_best")
        _require((previous is None and best is None) or
                 (previous is not None and best["submission_id"] == previous and best["score"] == 60))
        return sid

    def _run(self):
        stage = "failed"
        try:
            sources = self._sources()
            client = self._demo.Browser(self._api)
            try:
                self._accept(client)
                previous = None
                for raw, score in sources:
                    previous = self._submit(client, raw, score, previous)
                    if score == 60:
                        with self._lock:
                            self._stage = "partial"
            finally:
                if client.authorization:
                    _local(self._api)
                    client.request("/v1/sessions/current", method="DELETE", expected=(204,))
            stage = "done"
        except Exception:
            # An interrupted POST may already have a receipt. Do not replay it,
            # launch a second worker or disclose raw errors to the guide.
            pass
        finally:
            with self._lock:
                self._pin = None
                self._stage = stage
