"""Disposable HTTPS-only classroom clients; never emit credentials or student-level data."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
import re
import secrets
import ssl
import tempfile
import threading
import time
from types import SimpleNamespace
from urllib.parse import urlsplit

from autograde.platform_bundle import BundleStore
import demo_python_class as demo
import institution_capacity as clients
from python_class_load import _seconds, _setup_seats, _timestamp


_COUNT = 40
_KEYS = tuple(f"{12701+i:07d}" for i in range(_COUNT))
_READ = "x, y = map(int, input().split())\n"
_STARTER = {"main.py": ("# 계산식을 완성하세요.\n" + _READ).encode()}
_PRINT = {100: "print(x + y)", 60: "print(abs(x + y))", 0: "print(0)"}
_COUNTERS = ("retries_429", "retries_busy", "result_retries", "catalog_retries")


def _origins(session, course):
    if not __debug__ or not re.fullmatch(r"[a-z0-9_-]{1,96}", course):
        raise ValueError("Use the private HTTPS course with assertions enabled")
    assert session.paths.root == session.proxy.ca_path.parent / "data"
    assert re.fullmatch(r"tls-class-[a-z0-9_]{8}", session.paths.root.parent.name)
    assert session.paths.root.resolve(strict=True) == session.paths.root
    assert session.state.database == session.paths.database
    assert session.tls_context.check_hostname and session.tls_context.verify_mode == ssl.CERT_REQUIRED
    assert session.origin != session.api_origin
    servers = []
    for url in (session.origin, session.api_origin):
        assert re.fullmatch(r"https://127\.0\.0\.1:[1-9]\d{3,4}", url)
        assert 1024 <= urlsplit(url).port <= 65535
        servers.append(SimpleNamespace(public_base_url=url, demo_tls_context=session.tls_context))
    return servers


class _Teacher:
    """Use the logged-in page; no session cookies copied out of Chromium."""

    def __init__(self, page, url, course):
        self.page = page
        self.url = url
        self.path = f"/courses/{course}/instructor/registrations/code"

    def request(self, path, *, form):
        assert path == self.path and self.page.url.startswith(self.url + "/")
        assert form["purpose"] == "activate" and form["student_key"] in _KEYS
        receipt = self.page.evaluate("""async ([path, form]) => {
            const response = await fetch(path, {
                method:'POST', mode:'same-origin', credentials:'same-origin',
                cache:'no-store', redirect:'error', signal:AbortSignal.timeout(20000),
                body:new URLSearchParams(form)
            });
            if (!response.ok) throw Error('Enrollment HTTP '+response.status);
            return response.text();
        }""", [path, form])
        return receipt.encode()


def enroll(session, teacher, course, count=_COUNT):
    web, _ = _origins(session, course)
    assert count == _COUNT and teacher.url.startswith(session.origin + "/")
    base = f"/courses/{course}/instructor"
    assert teacher.goto(base + "/students").ok
    csrf = teacher.locator('input[name="csrf"]').first.input_value()
    assert csrf
    issuer = _Teacher(teacher, session.origin, course)
    pins = {student: secrets.token_urlsafe(20) for student in _KEYS}
    assert len(set(pins.values())) == count
    for student, password in pins.items():
        clients._activate_member(vars(demo), issuer, web, course, student, password, csrf)
    assert teacher.goto(base).ok
    return pins


def _counters(seats):
    return {k: sum(getattr(client, k) for seat in seats for client in (seat.portal, seat.client))
            for k in _COUNTERS}


def connect(session, course, assignment, pins):
    web, api = _origins(session, course)
    assert tuple(pins) == _KEYS and re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", assignment)
    seats, times = _setup_seats(lambda *args: clients._connect(vars(demo), _STARTER, *args),
                                web, api, course, assignment, pins, True)
    assert len(seats) == len({s.client.authorization for s in seats}) == _COUNT
    assert all(s.client.authorization and s.portal.cookie for s in seats)
    return list(seats), dict(students=_COUNT, login_to_starter_seconds=times, **_counters(seats))


def _answers(second):
    with tempfile.TemporaryDirectory() as clean:
        store = BundleStore(Path(clean) / "archives")
        folder = Path(clean) / "workspace"
        folder.mkdir()
        answers = []
        for i in range(_COUNT):
            score = (0 if second else 100) if i < _COUNT // 2 else (100 if second else 60)
            content = (_READ + _PRINT[score] + "\n# " + secrets.token_hex(12) + "\n").encode()
            (folder / "main.py").write_bytes(content)
            artifact = store.create_from_directory(folder, kind="submission")
            data = artifact.path.read_bytes()
            assert "sha256:" + sha256(data).hexdigest() == artifact.digest
            answers.append((score, data, artifact.digest, content, secrets.token_hex(16)))
    assert len({a[2] for a in answers}) == _COUNT
    return answers


def wave(session, course, assignment, seats, roster, second):
    """Run outside the Playwright thread. Keep roster order, never completion order."""
    web, api = _origins(session, course)
    assert tuple(roster) == _KEYS and len(seats) == _COUNT and type(second) is bool
    assert all(len(seq) == int(second) for seq in roster.values())
    assert all(s.portal.server.public_base_url == web.public_base_url
               and s.client.server.public_base_url == api.public_base_url for s in seats)
    assert re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", assignment)
    old = _counters(seats)
    source = _answers(second)
    route = f"/v1/assignments/{assignment}/submissions"
    gate = threading.Barrier(_COUNT, timeout=30)

    def submit(i):
        who, seat = _KEYS[i], seats[i]
        score, data, digest, content, key = source[i]
        gate.wait()
        start = time.monotonic()
        reply = seat.client.request(route, archive=data, idempotency_key=key, expected=(202,))
        elapsed = time.monotonic() - start
        assert not reply["replayed"] and reply["submission"]["source_sha256"] == digest
        sid = reply["submission"]["submission_id"]
        replayed = i % 5 == 0
        if replayed:
            retry = seat.client.request(route, archive=data, idempotency_key=key, expected=(202,))
            assert retry["replayed"] and retry["submission"]["submission_id"] == sid
            assert retry["submission"]["source_sha256"] == digest
        result = clients._wait(seat.client, sid, i / _COUNT)
        seen = time.monotonic() - start
        prior = roster[who][0] if second else None
        clients._verify(seat, course, assignment, sid, digest, score, prior, result, who)
        receipt = session.state.get_bundle_receipt(sid)
        assert receipt.source_digest == digest
        delay = (_timestamp(result["published_at"]) - _timestamp(receipt.accepted_at)).total_seconds()
        return (sid, score, digest, content), elapsed, delay, seen, replayed

    with ThreadPoolExecutor(max_workers=_COUNT) as pool:
        results = list(pool.map(submit, range(_COUNT)))
    all_rows = [r for seq in roster.values() for r in seq] + [item[0] for item in results]
    assert len({r[0] for r in all_rows}) == len({r[2] for r in all_rows}) == len(all_rows)
    for seq, row in zip(roster.values(), results, strict=True):
        seq.append(row[0])
    counts = dict(Counter(str(r[0][1]) for r in results))
    retries = {k: n-old[k] for k, n in _counters(seats).items()}
    return dict(students=_COUNT, submissions=len(results), replayed=sum(r[4] for r in results),
                score_counts=counts, receipt_seconds=_seconds([r[1] for r in results]),
                receipt_to_publication_seconds=_seconds([r[2] for r in results]),
                request_to_score_seconds=_seconds([r[3] for r in results]), **retries)


def logout(seats):
    assert len(seats) == _COUNT
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(clients._logout, seats))
    return len(seats)
