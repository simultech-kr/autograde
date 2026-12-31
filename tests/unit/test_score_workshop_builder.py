"""Check the private workshop and the precise boundary of every public download."""
from base64 import b64decode, b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
from zipfile import ZipFile

import pytest

from autograde.python_lab_export import practice_lesson

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
try:
    from scripts.score_workshop import build as builder, problems
    from scripts.score_workshop.archives import make_archives
finally:
    sys.path.pop(0)

VARIANTS = [(kind, value) for kind, choices in problems.PARAMETERS.items() for value in choices]


@pytest.fixture(scope="module")
def lab():
    configured = os.environ.get("AUTOGRADE_SCORE_LAB")
    path = Path(configured) if configured else ROOT.parent / "output/Autograde-Student-Bicycle-6eaa5c454d.zip"
    if not configured and not path.exists():
        pytest.skip("Set AUTOGRADE_SCORE_LAB to the reviewed bicycle student ZIP")
    assert sha256(path.read_bytes()).hexdigest() == builder.LAB_SHA256
    return path


@pytest.mark.parametrize("kind,value", VARIANTS)
def test_each_download_matches_the_exercise_without_the_private_rubric(kind, value):
    # These checks run even on a clean checkout without the external Python runtime.
    row = builder._row(kind, value)
    material = problems.lesson(kind, value)
    assert (row["kind"], row["value"]) == (kind, value)
    assert row["tests"] == material["tests.json"]["tests"]
    assert (row["solution"], row["negative"]) == (material["solution.py"], material["negative.py"])
    assert tuple(b64decode(row[name], validate=True) for name in ("instructor", "starter")) == make_archives(material)

    task = material["README.md"].strip()
    public = [test for test in row["tests"] if test["public"] and test.get("practice")]
    expected = practice_lesson(task.splitlines()[0].removeprefix("# "), task, material["starter.py"], public)
    assert len(public) == 3 and json.loads(row["studentJson"]) == [expected]
    assert "<" not in row["studentJson"]
    for test in row["tests"]:
        if not test["public"]:
            assert test["input"].strip() not in row["studentJson"]
    for name in ("solution", "negative", "instructor"):
        assert json.dumps(row[name], ensure_ascii=False)[1:-1] not in row["studentJson"]


def _pin(text):
    return "sha256-" + b64encode(sha256(text.encode()).digest()).decode()


def _check_policy(page, bridge):
    policy = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', page)[1]
    assert "default-src 'none'" in policy and "connect-src 'none'" in policy
    assert "'unsafe-inline'" not in policy and "'unsafe-eval'" not in policy
    for tag in ("script", "style"):
        body, = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.DOTALL)
        directive = re.search(tag + r"-src ([^;]+)", policy)[1]
        expected = {_pin(body)}
        if tag == "script":
            expected.add(_pin(re.fullmatch(r"<script>(.+)</script>", bridge, re.DOTALL)[1]))
        assert set(re.findall(r"'(sha256-[^']+)'", directive)) == expected


def _embedded_payload(html):
    marker = '<script id="workshopData" type="application/json">'
    assert html.count(marker) == 1
    start = html.index(marker) + len(marker)
    raw = html[start:html.index("</script>", start)]
    assert "<" not in raw
    return json.loads(raw)


def test_unsafe_text_in_a_lesson_is_inert_and_never_interpolated_into_the_ui():
    # Keep template and CSP coverage independent of the installed browser runtime.
    bridge = "<script>void 0;</script>"
    sample = "</script><script>@@SCRIPT@@</script>"
    payload = {"tail": ',"bridge":' + json.dumps(bridge) + "}", "rows": [{"starter": sample}]}
    html = builder.render(payload)
    _check_policy(html, bridge)
    assert sample not in html
    assert _embedded_payload(html) == payload


def test_only_the_lesson_array_changes_in_the_pinned_public_runtime(lab):
    payload = builder.collect(lab)
    assert len(payload["rows"]) == len(VARIANTS) == 22
    assert payload["rows"] == [builder._row(*variant) for variant in VARIANTS]
    with ZipFile(lab) as bundle:
        original = bundle.read("Autograde-Python-Lab.html")
    # Compare the common 18 MB runtime once. Any private content before or after
    # the public lesson would otherwise leak into all 22 student files.
    opening = b'<script type="application/json" id="data">{"lessons":'
    start = original.index(opening) + len(opening)
    end = original.index(b',"worker":', start)
    close = original.index(b"</script>", end)
    assert payload["before"].encode() == original[:start]
    assert payload["tail"].encode() == original[end:close]
    assert payload["footer"].encode() == original[close:]
    bridge = json.loads('{"lessons":[]' + payload["tail"])["bridge"]
    _check_policy(original.decode(), bridge)
    del original

    html = builder.render(payload)
    _check_policy(html, bridge)
    assert _embedded_payload(html) == payload


def test_rebuilding_is_reproducible_and_never_overwrites_a_file(lab, tmp_path):
    first = tmp_path.resolve() / "교수자용.html"
    second = first.with_name("copy.html")
    digest = builder.build(lab, first)
    assert digest == sha256(first.read_bytes()).hexdigest()
    if os.name == "posix":
        assert not first.stat().st_mode & 0o077
    first.write_bytes(b"preserve")
    with pytest.raises(FileExistsError):
        builder.build(lab, first)
    assert first.read_bytes() == b"preserve"
    assert builder.build(lab, second) == digest == sha256(second.read_bytes()).hexdigest()


def test_reject_changed_runtime_before_building(lab, tmp_path):
    source = tmp_path.resolve() / "changed.zip"
    # Still readable as a ZIP. Only the original, byte-pinned input is accepted.
    source.write_bytes(lab.read_bytes() + b"changed")
    output = source.with_suffix(".html")
    with pytest.raises(ValueError, match="SHA256"):
        builder.build(source, output)
    assert not output.exists()
    with pytest.raises(ValueError):
        builder.build(lab, source)


def test_reject_linked_input_and_dangling_output(lab, tmp_path):
    directory = tmp_path.resolve()
    alias, output = directory / "alias.zip", directory / "workshop.html"
    target = directory / "must-not-exist.html"
    try:
        alias.symlink_to(lab.absolute())
        output.symlink_to(target)
    except OSError as exc:
        if os.name == "nt" and exc.winerror == 1314:
            pytest.skip("Windows user lacks symbolic-link permission")
        raise
    with pytest.raises(ValueError, match="regular file"):
        builder.collect(alias)
    with pytest.raises(FileExistsError):
        builder.build(lab, output)
    assert output.is_symlink() and not target.exists()


def test_three_default_handouts_and_reproducible_private_mac_inputs(lab, tmp_path):
    from scripts.score_workshop.samples import DEFAULTS, samples

    folder, inputs = [tmp_path.resolve() / part for part in ("exercise", "internal")]
    manifest = samples(lab, folder, inputs)
    assert len(manifest) == 9
    assert sorted(manifest) == sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*.zip"))
    for name, digest in manifest.items():
        assert sha256((folder / name).read_bytes()).hexdigest() == digest
    assert len(list((folder / "student").iterdir())) == 6
    assert len(list((folder / "instructor").iterdir())) == 3
    data = builder.collect(lab)
    for order, (kind, value) in enumerate(DEFAULTS.items(), 1):
        row, = [item for item in data["rows"] if item["kind"] == kind and item["value"] == value]
        name = f"{kind}-{value}"
        prefix = f"{order:02d}-{name}-"
        case = inputs / name
        for area, key in (("instructor", "instructor"), ("student", "starter")):
            assert (folder / area / (prefix + key + ".zip")).read_bytes() == (
                case / (key + ".zip")).read_bytes() == b64decode(row[key])
        for role in ("negative", "solution"):
            assert (case / (role + ".py")).read_text(encoding="utf-8") == row[role]
        with ZipFile(folder / "student" / (prefix + "practice.zip")) as package:
            assert package.namelist() == ["Autograde-Python-Lab.html"]
            assert package.read(package.namelist()[0]) == (
                data["before"] + row["studentJson"] + data["tail"] + data["footer"]).encode()
    with pytest.raises(FileExistsError):
        samples(lab, folder)
    alias = tmp_path.resolve() / "same"
    with pytest.raises(ValueError):
        samples(lab, alias, alias)
