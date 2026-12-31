"""Synthetic UI checks only. The guest page must not inherit faculty recordings."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import runpy
from zipfile import ZipFile

import pytest

from scripts import build_ubuntu_field_4927 as field, field_briefing as viewer, ubuntu_arm_field


sample = runpy.run_path(str(Path(__file__).with_name("test_performance_field_briefing.py")))["sample"]


def payload(html, key):
    return json.loads(html.split(f'id="{key}">'.encode())[1].split(b'</script>')[0])


def check_policy(html):
    assert b"@@" not in html and b"default-src 'none'" in html
    for tag in (b"script", b"style"):
        body, = re.findall(rb"<" + tag + rb">(.*?)</" + tag + rb">", html, re.S)
        assert tag + b"-src 'sha256-" + b64encode(sha256(body).digest()) + b"'" in html


@pytest.mark.parametrize("arch,start_hash,series_hash", [
    ("amd64", "5ba22f804e0ab39d3b45d827a6b653e7b0ce92ebe190c07b49b4f271ca1f4557",
     "61e9affc834f173e61b9de671a476320a21d682e05806139fb88b0d05ff22e3c"),
    ("arm64", "bba601ee3f65e5b6060b5209cd0f815a83c37b24e51e5c8709da783bc4c0ed78",
     "dd800faff535af08e03a5e35c33768436b11cded24eddc48f4aedbd1a6d3566c"),
])
def test_previous_guest_and_comparison_views_are_byte_identical(arch, start_hash, series_hash):
    pins = ubuntu_arm_field.BUNDLES if arch == "arm64" else None
    assert sha256(viewer.render(target=39, ubuntu_arm_bundles=pins)).hexdigest() == start_hash
    # Canonicalize the synthetic fixture's set-derived mappings before pinning the HTML.
    old, current = json.loads(json.dumps([sample(target=i, arch=arch) for i in (38, 39)], sort_keys=True))
    series = viewer.render([current], target=39, ubuntu_arm_bundles=pins, baseline=[old])
    assert sha256(series).hexdigest() == series_hash


@pytest.mark.parametrize("arch", ["amd64", "arm64"])
def test_packaged_guest_displays_only_its_own_record(arch):
    pins = ubuntu_arm_field.BUNDLES if arch == "arm64" else None
    with ZipFile(BytesIO(field.preparation(40, arch=arch))) as app:
        start = app.read("START.html")
        renderer = {}
        exec(compile(app.read("field_result.py"), "field_result.py", "exec"), renderer)
    assert start == viewer.render(target=40, ubuntu_arm_bundles=pins)
    assert payload(start, "examples") == []
    config = payload(start, "config")
    assert config["servers"] == field.RELEASES[40] and "baseline" not in config
    assert config["ubuntu_bundle"] == f"ubuntu-{arch}.zip"
    assert config["transfers"] == (pins or field.prep.BUNDLES)
    assert b"R10.49.40" in start and b"R10.49.39" not in start and b'id="series"' not in start
    assert b"field-40" in start and b"autograde-test-40-" in start
    check_policy(start)
    for edition, workers in (("standard", 4), ("google", 8)):
        row = sample(edition, workers, target=40, arch=arch)
        result = renderer["page"](start, row)
        assert result == viewer.render([row], target=40, ubuntu_arm_bundles=pins)
        assert payload(result, "examples") == [row]
        for invalid in (sample(edition, workers, target=39, arch=arch),
                        dict(row, arch="x86_64" if pins else "aarch64"), dict(row, runner_sha256=field.prep.RUNNER)):
            with pytest.raises(ValueError):
                renderer["page"](start, invalid)


def test_series_keeps_only_matched_prior_maxima_and_current_scorecards():
    records = [sample(target=40, minute=1, longest=18), sample(target=40, longest=34),
               sample("google", target=40, longest=25)]
    baseline = [sample(minute=1, longest=24), sample(longest=33), sample("google", longest=29),
                sample(workers=8, longest=77)]
    html = viewer.render(records, target=40, ubuntu_arm_bundles=ubuntu_arm_field.BUNDLES, baseline=baseline)
    assert payload(html, "examples") == [records[1], records[2], records[0]]
    assert payload(html, "config")["baseline"] == {"standard-4": [[2, 33], [2, 24]], "google-4": [[2, 29]]}
    assert b"R10.49.38" not in html and b'id="trialChoice"' in html
    assert "R10.49.39의".encode() in html and "R10.49.40을".encode() in html
    assert all(pin.encode() not in html for pin in viewer.servers(39).values())
    check_policy(html)


@pytest.mark.parametrize("problem", [
    "missing", "older", "prior_as_current", "new_as_prior", "duplicate", "cpu", "edition", "workers",
    "python", "ubuntu", "unexpected_field",
])
def test_mismatched_comparison_is_rejected(problem):
    rows = [sample(target=40)]
    prior = [sample()]
    if problem == "missing":
        rows.clear()
    elif problem == "older":
        prior = [sample(target=38)]
    elif problem == "prior_as_current":
        rows = prior
    elif problem == "new_as_prior":
        prior = rows
    elif problem == "duplicate":
        prior.append(sample())
    elif problem == "cpu":
        prior = [sample(arch="amd64")]
    elif problem == "edition":
        prior = [sample("google")]
    elif problem == "workers":
        prior = [sample(workers=8)]
    elif problem == "python":
        prior[0]["python"] = "3.12.8"
    elif problem == "ubuntu":
        prior[0]["os"] = "Ubuntu 24.04.5 LTS"
    else:
        rows[0]["student"] = "PRIVATE"
    with pytest.raises(ValueError):
        viewer.render(rows, target=40, ubuntu_arm_bundles=ubuntu_arm_field.BUNDLES, baseline=prior)
