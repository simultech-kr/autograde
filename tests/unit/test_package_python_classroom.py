"""Test recipient boundaries without the Mac bundle or a publisher key."""
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile

import pytest


@pytest.fixture
def example(tmp_path,monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    import package_python_classroom as package

    root = tmp_path.resolve()
    zip_path = root / package.ARCHIVE
    report = root / package.REPORT
    report.write_bytes(b"reviewed evidence")
    lessons = []
    for name in package.STUDENTS:
        key = name.removeprefix("Autograde-Python-").removesuffix(".zip")
        handout = dict(name=name, start=b64encode(key.encode()).decode(), end="",
                       digest=sha256(key.encode()+b"public").hexdigest())
        lessons.append(dict(key=key, handout=handout, solution="fake private solution"))
    payload = dict(lessons=lessons,publicBody=b64encode(b"public").decode())
    page = b'<script type="application/json" id="data">'+json.dumps(payload).encode()+b"</script>"
    with ZipFile(zip_path, "x") as z:
        z.writestr("교수자용-수업시작.html",page)
    monkeypatch.setattr(package,"ZIP_PIN",sha256(zip_path.read_bytes()).hexdigest())
    monkeypatch.setattr(package,"PAGE_PIN",sha256(page).hexdigest())
    monkeypatch.setattr(package.mac,"DELIVERY_PIN",sha256(report.read_bytes()).hexdigest())
    return package,root / "delivery",zip_path,report


def test_only_handout_bytes_reach_each_student(example):
    package,out,source,evidence = example
    result = package.build(out,source,evidence)
    assert result == package.check(out)
    assert result["artifacts"] == 13 and result["production_approved"] is False
    for name in package.STUDENTS:
        assert (out/"student"/name).read_bytes() == name.removeprefix("Autograde-Python-").removesuffix(".zip").encode()+b"public"
    assert len(list((out/"student").iterdir())) == 10
    with pytest.raises(ValueError):
        package.build(out,source,evidence)
    assert package.check(out)==result


@pytest.mark.parametrize("edit",["teacher","handout","other","report","verifier","extra","missing"])
def test_wrong_files_are_refused_even_when_names_look_valid(example,edit):
    p,out,source,evidence = example
    p.build(out,source,evidence)
    target = out/"student"/p.STUDENTS[1]
    teacher = out/"instructor"/p.START
    if edit=="teacher":
        teacher.write_bytes(target.read_bytes())
    elif edit=="handout":
        target.write_bytes(teacher.read_bytes())
    elif edit=="other":
        target.write_bytes((out/"student"/p.STUDENTS[2]).read_bytes())
    elif edit=="report":
        (out/"institution"/p.REPORT).write_bytes(b"replacement")
    elif edit=="verifier":
        (out/"verification"/"delivery.json").write_bytes(b"{}")
    elif edit=="extra":
        (out/"student"/"solution.py").write_bytes(b"private")
    else:
        target.unlink()
    with pytest.raises(ValueError):
        p.check(out)


def test_damaged_archive_is_rejected_before_zip_parsing(example):
    package,out,source,evidence = example
    source.write_bytes(b"not a ZIP")
    with pytest.raises(ValueError):
        package.build(out,source,evidence)
    assert not out.exists()
