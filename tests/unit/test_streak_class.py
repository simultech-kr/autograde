"""Verify the distribution boundary and the public exercise embedded in the HTML."""
from base64 import b64decode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
from zipfile import ZipFile

import pytest

from scripts.streak_class import build, package


@pytest.fixture(scope="module")
def issued():
    root = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", build.ROOT.parent / "output"))
    server = root / "Autograde-Python-Institution-R10.49.45/server/standard.tar.gz"
    if not server.exists() and "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("Requires the issued .45 pair")
    return server


def test_private_guide_uses_only_recorded_screens_and_two_verified_programs():
    page = package.faculty().decode()
    expected = build._row("streak", 70)
    data = page.split('id="samples">',1)[1].split("</script>",1)[0]
    assert json.loads(data) == {"attempt":expected["negative"], "revision":expected["solution"]}
    assert page.count("<figure>") == len(package.CAPTIONS)
    assert re.findall('href="([^"]+)"',page)==[
        "student/"+build.STUDENT, "faculty/instructor.zip", "student/starter.zip"]
    assert "@@" not in page
    assert "default-src 'none'" in page
    for tag in ("script","style"):
        content = page.split(f"<{tag}>",1)[1].split(f"</{tag}>",1)[0]
        assert build.integrity(content) in page[:1000]


def test_public_practice_runs_only_the_reviewed_runtime_and_public_examples(issued):
    files = build.resources(issued)
    row = build._row("streak",70)
    source = files["student/" + build.STUDENT]
    assert files["faculty/instructor.zip"] == b64decode(row["instructor"])
    assert "faculty/" not in source.decode()
    for key in ("negative","solution","instructor"):
        assert row[key].encode() not in source
    for case in row["tests"]:
        if case["public"]:
            continue
        assert case["input"].strip().encode() not in source
        assert case["title"].encode() not in source
    page = source.decode()
    assert "connect-src 'none'" in page[:1000] and "unsafe-inline" not in page[:1000]
    for tag in ("script","style"):
        content = page.split(f"<{tag}>",1)[1].split(f"</{tag}>",1)[0]
        assert build.integrity(content) in page[:1000]

    def decode(html):
        return json.loads(html.split('id="data">',1)[1].split('</script>',1)[0])
    actual = decode(page)
    original = decode(build.read_server(issued).decode())
    for key in ("worker","assets","version","pyodide"):
        assert actual[key] == original[key]
    assert actual["notices"][:9] == original["notices"] and len(actual["notices"])==14
    assert actual["lessons"] == json.loads(row["studentJson"])
    task, = actual["lessons"]
    assert len(task["cases"])==3
    with ZipFile(BytesIO(files["student/starter.zip"])) as z:
        assert sorted(z.namelist()) == ["README.md","main.py"]
        assert z.read("main.py")==task["starter"].encode()


def test_handout_zip_is_independent_and_repeatable(issued,tmp_path):
    first = tmp_path.resolve()/package.NAME
    results = package.pack(issued,first)
    with pytest.raises(ValueError):
        package.pack(issued,first)
    other = first.parent/"second"
    other.mkdir()
    assert package.pack(issued,other/package.NAME) == results
    with ZipFile(first/(package.PUBLIC+".zip")) as z:
        assert sorted(z.namelist()) == [package.PUBLIC+"/"+name for name in [build.STUDENT,"starter.zip"]]
        for path in z.namelist():
            assert z.read(path)==(first/"student"/Path(path).name).read_bytes()
    for key,digest in results.items():
        assert sha256((first/key).read_bytes()).hexdigest()==digest


def test_bad_authoring_input_cannot_replace_or_create_output(tmp_path):
    bad = tmp_path.resolve()/"standard.tar.gz"
    bad.write_bytes(b"changed")
    target = bad.parent/package.NAME
    with pytest.raises(ValueError,match="지문"):
        package.pack(bad,target)
    assert not os.path.lexists(target)
    target.mkdir()
    (target/"my.py").write_text("keep")
    with pytest.raises(ValueError):
        package.pack(bad,target)
    assert (target/"my.py").read_text()=="keep"


def test_meeting_package_only_contains_the_verified_public_zip_for_sharing(tmp_path):
    root = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", build.ROOT.parent / "output"))
    server = root / "Autograde-Python-Institution-R10.49.46/server/standard.tar.gz"
    if not server.exists() and "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("Requires .46 institutional media")
    folder, public, private = package.names(46)
    target = tmp_path.resolve()/folder
    digests = package.pack(server, target, version=46)
    again = tmp_path.resolve()/"isolated"
    again.mkdir()
    assert package.pack(server, again/folder, version=46) == digests
    assert digests[public+".zip"] == package.HANDOUT46
    html = (target/"START.html").read_text()
    assert "R10.49.46" in html and "R10.49.45" not in html
    assert "@@" not in html and "공유 전 ZIP 확인" in html
    assert re.findall('href="([^"]+)"',html)==[
        "student/"+build.STUDENT, "faculty/instructor.zip", public+".zip"]
    for tag in ("script","style"):
        source = html.split(f"<{tag}>",1)[1].split(f"</{tag}>",1)[0]
        assert build.integrity(source) in html[:1000]
    assert "default-src 'none'" in html and "unsafe-inline" not in html
    with ZipFile(target/(private+".zip")) as z:
        payload = z.read(private + "/" + public + ".zip")
        assert payload == (target/(public+".zip")).read_bytes()
    with ZipFile(BytesIO(payload)) as z:
        assert sorted(z.namelist()) == [public+"/"+n for n in (build.STUDENT,"starter.zip")]
        assert sha256(z.read(public+"/starter.zip")).hexdigest() == build.STARTER
        page = z.read(public + "/" + build.STUDENT)
        assert sha256(page).hexdigest() == "cd65dd721b422df8d01ba26d7867876a28983cd620bd304327e3be18e2a6418d"
        assert build._row("streak",70)["solution"].encode() not in page
    with pytest.raises(ValueError):
        package.pack(server, again/package.NAME)
    with pytest.raises(ValueError):
        package.pack(server, target, version=46)


def test_unreviewed_classroom_versions_are_refused():
    with pytest.raises(ValueError):
        package.names(99)
