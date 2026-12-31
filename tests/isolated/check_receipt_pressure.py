"""Measure synthetic student POST admission and end-to-end status in the local HTTPS classroom.

Run with python3.12 -IB and the same dependencies as check_portal_latency.
Report only aggregate timings, failure classes, and synthetic results.
"""
from argparse import ArgumentParser
import asyncio
from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar
from hashlib import sha256
import http.client
import json
import os
from pathlib import Path
import sys
from threading import Lock
import time
import traceback
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]
import check_portal_latency as probe
from autograde import asgi_server as transport
from scripts.maintenance.qa_run import attempt
from scripts.qa_files import _cli_path, _require


def _submission(method, path):
    return method == "POST" and path.startswith("/student/api/course/") and path.endswith("/submissions")


@contextmanager
def measurements(*, delay_burst=False):
    inbound = ContextVar("timing", default=None)
    client, application, admission = Counter(), Counter(), Counter()
    waits, processing = [], []
    delayed = []
    diagnostics = {}
    guard = Lock()
    dispatch = transport._ProxyHTTP._dispatch
    admit = transport.ASGIServer._admit

    connection = http.client.HTTPSConnection
    request, getresponse = connection.request, connection.getresponse

    def watch_request(self, method, url, *args, **kwargs):
        self.measuring = _submission(method, url)
        return request(self, method, url, *args, **kwargs)

    def watch_response(self):
        response = getresponse(self)
        if getattr(self, "measuring", False):
            with guard:
                client[str(response.status)] += 1
        return response

    async def observe(server, scope, receive, send):
        if not _submission(scope["method"], scope["path"]):
            return await dispatch(server, scope, receive, send)
        mark = {}
        token = inbound.set(mark)

        async def response(event):
            if event["type"] == "http.response.start" and mark.get("admitted"):
                application[str(event["status"])] += 1
                processing.append(time.monotonic() - mark["at"])
            await send(event)

        try:
            return await dispatch(server, scope, receive, response)
        finally:
            inbound.reset(token)
            diagnostics.update(server.listener.http_activity.snapshot().get("submission_requests", {}))

    async def measure_admission(server, *args, **kwargs):
        mark = inbound.get()
        if mark is None:
            return await admit(server, *args, **kwargs)
        start = time.monotonic()
        ok = await admit(server, *args, **kwargs)
        mark.update(at=time.monotonic(), admitted=ok)
        elapsed = mark["at"] - start
        waits.append(elapsed)
        admission["accepted" if ok else "rejected"] += 1
        # Hold only the initial wave of handler slots. Do not sleep in the
        # event loop, change a deadline or alter the queue's own timeout.
        if ok and delay_burst and len(delayed) < 32:
            _require(server.max_concurrent_requests == 32 and server.max_pending_requests == 32,
                     "Unexpected class admission limits")
            delayed.append(True)
            await asyncio.sleep(3.5)
        return ok

    with (patch.multiple(connection, request=watch_request, getresponse=watch_response),
          patch.object(transport._ProxyHTTP, "_dispatch", observe),
          patch.object(transport.ASGIServer, "_admit", measure_admission)):
        yield client, application, admission, waits, processing, delayed, diagnostics


def summarize(series, metrics):
    client, app, admission, waits, processing, delayed, diagnostics = series
    _require(client["202"] >= metrics["submissions"] + metrics["replays"] and
             len(waits) == sum(admission.values()) and
             admission["accepted"] == sum(app.values()) == len(processing), "Incomplete POST observations")
    _require(sum(client.values()) == len(waits) and
             diagnostics.get("expired", 0) + diagnostics.get("full", 0) == admission["rejected"] and
             diagnostics.get("busy", 0) == app["503"], "POST diagnostics disagree")
    if delayed:
        _require(diagnostics.get("waited", 0) > 0 and not admission["rejected"] and
                 not any(client[str(code)] for code in (502, 503, 504)), "Unrecovered classroom burst")
    return dict(https=dict(client), admitted_http=dict(app), admissions=dict(admission), held_slots=len(delayed),
                submission_requests=diagnostics,
                held_seconds=3.5 if delayed else 0,
                admission_seconds=probe.clients._seconds(waits), handler_seconds=probe.clients._seconds(processing))


def main():
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("--lab", type=_cli_path, required=True)
    parser.add_argument("--output", type=_cli_path, required=True)
    parser.add_argument("--students", type=int, choices=(20, 40, 48), default=40)
    parser.add_argument("--delay-burst", action="store_true", help="Hold the first 32 handler slots for 3.5 s")
    options = parser.parse_args()
    if options.delay_burst and options.students != 40:
        parser.error("Use 40 seats for a controlled admission comparison")
    _require(__debug__ and sys.flags.isolated and sys.dont_write_bytecode and
             sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0, "Use python3.12 -IB")
    _require(options.lab.resolve(strict=True) == options.lab and options.lab.is_relative_to(ROOT), "Use the reviewed lab")
    os.umask(0o077)
    options.policy, options.compare_workers, options.workers = "candidate", None, 4
    target = probe.capacity.install.host()
    env = dict(PATH=os.environ["PATH"], DOCKER_HOST=probe.capacity.install.local_docker(),
               AUTOGRADE_CAPACITY_TIMING="1", LANG="en_US.UTF-8", NEXT_TELEMETRY_DISABLED="1")
    digest = sha256(Path(transport.__file__).read_bytes()).hexdigest()
    with (attempt(options.output, options.lab.parent) as (work, result),
          measurements(delay_burst=options.delay_burst) as observed):
        report = probe._trial(work, target, env, options)
        post = summarize(observed, report["metrics"])
        _require(post["held_slots"] == (32 if options.delay_burst else 0), "Incomplete delay experiment")
        result.update(passed=True, production_approved=False, classroom=report,
                      post=post, asgi_sha256=digest)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        trace = [(Path(f.filename).name, f.lineno) for f in traceback.extract_tb(exc.__traceback__)]
        print(json.dumps(dict(ok=False, error=type(exc).__name__, locations=trace)), file=sys.stderr)
        raise SystemExit(1)
