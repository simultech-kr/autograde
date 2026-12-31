"""Real seat JSON grammar, clock, routing, permissions and privacy boundaries."""
from hashlib import sha256
from pathlib import Path
import json
import os
import subprocess
import sys

import pytest

from scripts.site55 import cli, receipt, probe
from scripts.site55.catalog import GUIDANCE, LABELS
from scripts.site55.versions import identify
from scripts.build_site55 import program

VISIT = "c0de" * 8
PORTAL = "https://portal.example.test"
API = "https://portal.example.test:20000"
NOW = 1800100000
OK = dict.fromkeys(LABELS, "ok")
BASE = ["--visit", VISIT, "--portal-url", PORTAL, "--api-url", API]


def seat(letter="A", *, visit=VISIT, api=API, now=NOW, **changed):
    return receipt.create(visit, letter, PORTAL, api, {**OK, **changed}, now)


def records(first, second):
    return receipt.compare(receipt.encode(first), receipt.encode(second),
                           visit=VISIT, portal=PORTAL, api=API, now=NOW)


@pytest.mark.parametrize("origin,out", [
    ("https://example.com/", "https://example.com"), ("HTTPS://PORTAL:443/", "https://portal"),
    ("HTTPS://LAB-12.X:65535", "https://lab-12.x:65535"), ("https://127.0.0.1:1", "https://127.0.0.1:1"),
    ("https://172.22.4.2:20010", "https://172.22.4.2:20010"),
])
def test_normalized_url(origin, out):
    assert receipt.canonical(origin) == out


@pytest.mark.parametrize("url", ["", "http://portal", "https://a:0", "https://a:080", "https://a:65536",
    "https://a.", "https://-a", "https://a-", "https://a..b", "https://a.b:3/login", "https://a/%20",
    "https://a?q=pass", "https://student:pass@portal", "https://portal#fragment", "https://a\t.foo",
    "https://[::1]", "https://a\n", "https://1.2", "https://0x10000", "https://한글.example",
    "https://01.02.3.4", "https://224.1.1.1", "https://0.0.0.0", "https://169.254.1.1",
    "https://123456789", "https://a.1:100:2", "https://app//", "https://" + "x" * 64])
def test_bad_url_is_rejected_before_network(url):
    with pytest.raises(receipt.Invalid, match="address"):
        receipt.canonical(url)


def test_precise_stable_shape():
    first, second = seat(), seat("B")
    assert first["run"] != second["run"] and first["target"] == second["target"]
    assert first["target"] == sha256((VISIT + "\n" + PORTAL + "\n" + API).encode()).hexdigest()
    assert receipt.fingerprint(VISIT, PORTAL.upper() + ":443/", API + "/") == first["target"]
    assert b"example.test" not in receipt.encode(first) and b"\r" not in receipt.encode(first)
    assert records(first, second) == {name: {"A": "ok", "B": "ok"} for name in LABELS}
    assert not first["production_approved"] and first["passed"]


@pytest.mark.parametrize("code", [code for code in GUIDANCE if code != "ok"])
def test_one_warning_is_never_a_passing_seat(code):
    row = seat("B", public_next=code)
    assert not row["passed"]
    assert records(seat(), row)["public_next"]["B"] == code
    with pytest.raises(receipt.Invalid):
        records(seat(), dict(row, passed=True))


@pytest.mark.parametrize("changes", [
    dict(run=VISIT.upper()), dict(seat="A"), dict(target="0"*64), dict(schema="other"),
    dict(visit="a"*32), dict(release="R10.49.54"), dict(checked_at=NOW+121), dict(checked_at=NOW-7201),
    dict(checked_at=float(NOW)), dict(checks={"unlisted": "ok"}), dict(checks=dict(OK,public_web="secret")),
    dict(checks=dict(reversed(list(OK.items())))),dict(checks=None),dict(checks=dict(OK,student_bootstrap=True)),
    dict(production_approved=True), dict(production_approved=0), dict(passed=1), dict(cookie="sensitive"),
])
def test_wrong_seat_pair_rejected(changes):
    with pytest.raises(receipt.Invalid):
        records(seat(), dict(seat("B"), **changes))


def test_compare_checks_duplicates_and_relative_age():
    first = seat()
    with pytest.raises(receipt.Invalid, match="duplicate"):
        records(first, dict(first, seat="B"))
    assert records(seat(now=NOW-7200), seat("B"))
    assert records(first, seat("B", now=NOW+120))
    with pytest.raises(receipt.Invalid, match="time"):
        records(seat(now=NOW-7200), seat("B", now=NOW+1))
    with pytest.raises(receipt.Invalid, match="target"):
        records(first, seat("B", api="https://api.example.test"))


def test_inexact_bytes_refused():
    raw = receipt.encode(seat())
    for bad in [raw[:-1], raw+b" ", raw.replace(b'"passed":true', b'"passed":false,"passed":true'),
                b"{", b"na", b"\xff", b"[" * 4000, b"x" * 4097, b"\xef\xbb\xbf"+raw]:
        with pytest.raises(receipt.Invalid):
            receipt.validate(bad, visit=VISIT, seat="A", target=seat()["target"], now=NOW)


def test_no_credential_leaks_or_unexpected_network(tmp_path, monkeypatch):
    folder = tmp_path.resolve()
    seen = []
    def observe(web, api):
        seen.append((web,api))
        return OK
    monkeypatch.setattr(probe, "observe", observe)
    args = [*BASE, "--seat", "A", "--report", str(folder / "a.json")]
    for malformed in [args + ["--visit", VISIT], args + ["--api-url=https://bad"], args + ["--compare","a","b"],
                      args + ["--student", "secret"], args[:-1] + [str(folder / "other.txt")]]:
        with pytest.raises(receipt.Invalid):
            cli.execute(malformed)
    assert not seen
    original = cli.execute(args)
    assert original["passed"] and receipt.read(args[-1]) == receipt.encode(original)
    if os.name != "nt":
        assert not (folder / "a.json").stat().st_mode & 0o077
    with pytest.raises(receipt.Invalid, match="exists"):
        cli.execute(args)
    assert len(seen) == 1
    b = folder / "b.json"
    cli.execute([*BASE, "--seat", "B", "--report", str(b)])
    report = cli.execute(BASE+["--compare",args[-1],str(b)])
    assert len(seen) == 2 and report["passed"] and not report["production_approved"]
    text = cli.describe(report)
    assert PORTAL not in text and API not in text and VISIT not in text


def test_link_and_hardlink_input_cannot_be_compared(tmp_path):
    folder = tmp_path.resolve()
    source = folder/"a.json"
    receipt.write(source, seat())
    if os.name != "nt":
        alias = folder/"alias.json"
        alias.symlink_to(source)
        with pytest.raises(receipt.Invalid):
            receipt.read(alias)
        with pytest.raises(receipt.Invalid):
            receipt.write(alias, seat())
    os.link(source, folder/"b.json")
    with pytest.raises(receipt.Invalid):
        receipt.read(source)


@pytest.mark.parametrize("number", [55, 56, 57])
@pytest.mark.skipif(sys.version_info[:2] != (3,12) or getattr(os,"getuid",lambda:1)() == 0,
                    reason="A non-admin seat running Python 3.12 is required")
def test_actual_pyz_no_queries_or_raw_error_output(tmp_path, monkeypatch, number):
    version, application = identify(number)
    monkeypatch.setattr(receipt, "VERSION", version)
    exe = tmp_path.resolve()/application
    exe.write_bytes(program(release=number))
    def run(*args):
        child = subprocess.run([sys.executable,"-ISB",exe,*args,"--json"],capture_output=True,timeout=5)
        assert not child.stderr and b"secret" not in child.stdout and b"example.test" not in child.stdout
        return child.returncode,json.loads(child.stdout)
    rc, result = run("--new-visit")
    assert not rc and len(result["visit"]) == 32
    rc, result = run(*BASE, "--extra", "sensitive-secret")
    assert rc == 1 and result["error"] == "arguments"
    a,b = tmp_path.resolve()/"a.json", tmp_path.resolve()/"b.json"
    now = int(cli.time.time())
    receipt.write(a,seat(now=now))
    receipt.write(b,seat("B", now=now, student_portal="wrong_page"))
    rc,result = run(*BASE,"--compare",a,b)
    assert rc == 2 and not result["passed"] and result["checks"]["student_portal"]["B"]=="wrong_page"
    b.unlink()
    receipt.write(b,seat("B", now=now))
    rc,result = run(*BASE,"--compare",a,b)
    assert rc == 0 and result["passed"] and not result["production_approved"]
    assert result["release"] == version
    mixed = tmp_path.resolve() / "other-version.json"
    other, _ = identify(55 if number == 56 else 56)
    receipt.write(mixed,dict(seat("B", now=now),release=other))
    rc,result = run(*BASE,"--compare",a,mixed)
    assert rc == 1 and result["error"] == "release"


@pytest.mark.parametrize("value", ["https://lab.example.edu", "https://LAB.Example.EDU:20010/",
                                   "https://lab:18080", "https://lab:18081", "https://lab:18082"])
def test_setup_template_and_internal_ports_are_never_probed(value):
    with pytest.raises(receipt.Invalid, match="address"):
        receipt.canonical(value)


def test_two_origins_required_even_with_default_port_aliases(tmp_path, monkeypatch):
    monkeypatch.setattr(probe, "observe", lambda *args: pytest.fail("Invalid pair reached transport"))
    with pytest.raises(receipt.Invalid, match="separate"):
        cli.execute(["--portal-url",PORTAL,"--api-url",PORTAL.upper()+":443/","--visit",VISIT,
                     "--seat","A","--report",str(tmp_path/"a.json")])
    assert not (tmp_path/"a.json").exists()
    assert receipt.fingerprint(VISIT, PORTAL, "https://api.example.test:443/") == receipt.fingerprint(
        VISIT, PORTAL, "https://api.example.test")
