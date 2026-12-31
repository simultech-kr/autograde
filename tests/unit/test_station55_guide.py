"""Release-specific paths, offline policy, diagnostics and exact account receipt pins."""
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys

import pytest

from scripts import station55_guide as guide, station55_receipts as receipts, station_one_guide as shared
from scripts.station55_diagnostics import GUIDANCE
from scripts.station_one_entry import ERRORS

ARM = Path(__file__).resolve().parents[2] / "docs/testing/assets/portal55/ubuntu-install"
HELP = ERRORS | GUIDANCE


def _rows():
    return [dict(edition=e, cpu=c, file=f"Autograde-Practice-R10.49.55-{e}-ubuntu-{c}.pyz",
                 sha256=sha256((e + c).encode()).hexdigest(), size=len(e + c)) for e, c in shared.PROFILES]


def _profiles(page):
    return json.loads(re.search(r"^const profiles=(.+);$", page, re.M)[1])


def test_release_specific_guide_is_offline_and_deterministic():
    rows, pins = _rows(), receipts.result_pins()
    raw = guide.render(rows, pins, HELP)
    assert raw == guide.render(rows[::-1], pins, dict(reversed(HELP.items())))
    page = raw.decode()
    assert page.count("<details><summary><code>") == len(HELP)
    for tag in ("style", "script"):
        value, = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
        assert tag + "-src 'sha256-" + b64encode(sha256(value.encode()).digest()).decode() + "'" in page
    assert "default-src 'none'; base-uri 'none'; form-action 'none'" in page
    for forbidden in ("https:", "http:", "innerHTML", "onclick=", "localStorage", "sessionStorage", "eval(",
                      "R10.49.54", "media54", "practice54", *shared.RESULT_PINS.values()):
        assert forbidden not in page
    for phrase in ("합성 계정", "운영 전환", "로그인 쿠키", "HTTP 403", "SameSite=Strict", "Google 계정",
                   "오류 코드별 해결 방법", "~/media55", "RESULT.html", "rehearsal.json", *HELP.values()):
        assert phrase in page
    profiles = _profiles(page)
    assert len(profiles) == 4
    for row in rows:
        ed, cpu = row["edition"], row["cpu"]
        profile = profiles[ed + "/" + cpu]
        assert profile["file"] == row["file"] and profile["expected"] == pins[ed, cpu]
        for n, run in profile["runs"].items():
            assert run["path"] == f"~/practice55-{ed}-{cpu}-{n}"
            for name, args in (("verify", "--verify-only"), ("preflight", "--preflight"),
                               ("rehearse", "--rehearse"), ("install", "--rehearse")):
                block = profile.get(name) or run[name]
                assert f'KIT="$HOME/media55/{row["file"]}"' in block
                assert block.index(row["sha256"]) < block.index("sha256sum -c -") < block.index("python3.12")
                assert f'python3.12 -ISB "$KIT" {args}' in block
                assert ("--install-grader" in block) == (name == "install")
                assert ("$HOME/" + run["path"][2:] in block) == (args == "--rehearse")


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_verified_ubuntu_arm64_account_receipts(edition):
    raw = (ARM / (edition + ".json")).read_bytes()
    signed_off = json.loads((ARM / "verified.json").read_bytes())
    assert sha256(raw).hexdigest() == signed_off["receipts"][edition + ".json"]
    record = json.loads(raw)
    receipts.validate(record, edition, "ubuntu-arm64")
    assert raw == receipts.encode(record)
    fingerprint = sha256(receipts.encode(dict(record, elapsed_seconds=0))).hexdigest()
    page = guide.render(_rows(), receipts.result_pins(), HELP).decode()
    assert _profiles(page)[edition + "/arm64"]["expected"] == fingerprint


@pytest.mark.parametrize("bad", [None, [], {}, {"": "a"}, {"x": " "}, {"x": "a\nb"},
                                 {"x": 1}, {"</summary>": "x"}, {"receipt": "\u202e"}])
def test_reject_bad_diagnostics(bad):
    with pytest.raises(ValueError):
        guide.render(_rows(), receipts.result_pins(), bad)


def test_diagnostics_are_inert_and_outside_commands():
    attack = '</p><script>alert("이력")</script><p>'
    html = guide.render(_rows(), receipts.result_pins(), {"message": attack}).decode()
    assert attack not in html and "&lt;script&gt;" in html and html.count("<script>") == 1
    assert "alert" not in str(_profiles(html))


def test_reject_cross_release_or_missing_input():
    rows, pins = _rows(), receipts.result_pins()
    first, second = shared.PROFILES[:2]
    for wrong in (None, [], {}, shared.RESULT_PINS, {**pins, first: pins[second]}, {**pins, second: "F"*64},
                  {**pins, first: []}, {**pins, "unknown": "f"*64}):
        with pytest.raises(ValueError):
            guide.render(rows, wrong, HELP)
    rows[0]["file"] = rows[0]["file"].replace(guide.VERSION, shared.VERSION)
    with pytest.raises(ValueError):
        guide.render(rows, pins, HELP)


@pytest.mark.skipif(sys.platform not in ("linux", "darwin"), reason="Bash rehearsal command")
@pytest.mark.parametrize("bad_file", [False, True])
def test_rehearsal_uses_exact_kit_and_private_output(tmp_path, bad_file):
    # Stub the interpreter, never run a package, grader or installer.
    tools = tmp_path / "tools"
    tools.mkdir()
    for name, text in {"uname": "echo Linux", "dpkg": "echo amd64",
                       "python3.12": 'printf "%s\\n" "$@" > "$HOME/args"'}.items():
        tool = tools / name
        tool.write_text("#!/bin/sh\n" + text + "\n")
        tool.chmod(0o700)
    home = tmp_path / "사용자 홈"
    profile = _profiles(guide.render(_rows(), receipts.result_pins(), HELP).decode())["google/amd64"]
    kit = home / "media55" / profile["file"]
    kit.parent.mkdir(parents=True)
    kit.write_bytes(b"bad" if bad_file else b"googleamd64")
    cmd = profile["runs"]["02"]["install"].encode()
    proc = subprocess.run(["/bin/bash", "--noprofile", "--norc"], env={"HOME": str(home),
                          "PATH": f"{tools}:/usr/bin:/bin:/sbin"}, input=cmd, cwd=home, capture_output=True, timeout=5)
    args = home / "args"
    assert (proc.returncode == 0) == args.exists() == (not bad_file)
    if not bad_file:
        assert args.read_text().splitlines() == ["-ISB", str(kit), "--rehearse",
                                                str(home / "practice55-google-amd64-02"), "--install-grader"]
