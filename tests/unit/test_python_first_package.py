"""Verify the café handoff without a browser, an embedded interpreter or a server."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import sys
from zipfile import ZipFile, ZipInfo

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_python_first_class as pack
    from scripts.portal_trial import trial_storage
finally:
    sys.path.pop(0)


KEYS = ("01-functions", "02-validation", "03-receipt")
FIRST = KEYS[0]
browser = pack.browser


def _zip(files):
    data = BytesIO()
    with ZipFile(data, "w") as archive:
        for name, content in files.items():
            archive.writestr(ZipInfo(name), content)
    return data.getvalue()


def _members(data):
    with ZipFile(BytesIO(data)) as archive:
        assert len(set(archive.namelist())) == len(archive.namelist())
        return {name: archive.read(name) for name in archive.namelist()}


def _pin(body):
    return b"sha256-" + b64encode(sha256(body).digest())


def _lessons(page):
    script = page.split(b"<script>")[1].split(b"</script>")[0]
    assert page.count(_pin(script)) == 1
    block = page.split(browser._PREFIX)[1].split(browser._SUFFIX)[0]
    assert b"<" not in block
    return json.loads(block)


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    # Only replace the large embedded interpreter and the teacher's HTML shell.
    # Exercise the actual template verification, CSP pinning and lesson renderer.
    script = """const assigned = data.lessons.length === 1 && data.lessons[0].id === "assigned";
const symbols = ["for","if","[ ]","{ }"];
$("lessons").hidden = assigned;
...(assigned ? [] : data.lessons).map
(assigned ? "이 과제의 " : "네 실습의 ")
(assigned ? "" : "같은 주제를 고른 뒤 ")
""".encode() + b"\n".join(old.encode() for old, _ in browser._COURSE_GUIDANCE)
    script += b"\nreset();\n})();"
    page = (_pin(script) +
            b'<textarea id="source" spellcheck="false"></textarea><button class="solid" id="run"></button>' +
            browser._PREFIX + b"[]" + browser._SUFFIX +
            b'"tiny","notices":[1,2,3,4,5,6,7,8,9],"version":1}</script><script>' + script + b"</script>")
    template = tmp_path.resolve() / browser.PACKAGE
    template.write_bytes(_zip({browser.PAGE: page}))
    monkeypatch.setattr(browser, "PACKAGE_SHA256", sha256(template.read_bytes()).hexdigest())
    monkeypatch.setattr(browser, "PAGE_SHA256", sha256(page).hexdigest())
    rendered = _members(browser._render_zip(page, {}, course=True))[browser.PAGE]
    shell = rendered.replace(browser._PREFIX + b"[{}]" + browser._SUFFIX, browser._PREFIX + browser._SUFFIX)
    monkeypatch.setattr(pack, "SHELL_SHA256", sha256(shell).hexdigest())
    read = pack.read

    def read_source(folder, name):
        if name == "python_first_class.html":
            return ("@@style@@ @@script@@<style>body{}</style><template>@@lessons@@</template>"
                    "<script>void 0</script>")
        return read(folder, name)

    monkeypatch.setattr(pack, "read", read_source)
    yield template
    browser._verified_bytes.cache_clear()


def test_public_handouts_only_contain_practice_and_teacher_archives_roundtrip(runtime):
    root = runtime.parent / "class"
    pack.build(runtime, root)
    teacher = (root / "START.html").read_bytes()
    assert _pin(b"body{}") in teacher and _pin(b"void 0") in teacher
    notes = json.loads(teacher.split(b"<template>")[1].split(b"</template>")[0])
    collection = (root / pack.TERM).read_bytes()
    drafts = trial_storage._records(BytesIO(collection), len(collection))
    room = (root / pack.ROOM).read_bytes()
    assert b'$("lessons").hidden = false;' in room and b'...data.lessons.map' in room
    assert len(drafts) == len(notes) == len(KEYS)
    expected = []
    for key, (doc, uploads, _, slot), note in zip(KEYS, drafts, notes, strict=True):
        assert slot is None and doc["opens_at"] is None and doc["due_at"] is None
        path = pack.SOURCE / key
        tests = json.loads((path / "tests.json").read_bytes())
        code = {role: (path / f"{role}.py").read_text(encoding="utf-8") for role in pack.ROLES}
        assert doc["description"] == (path / "README.md").read_text(encoding="utf-8").strip()
        assert doc["tests"] == tests["tests"] and doc["negative_score"] == 60
        assert note == dict(key=key, topic=pack.TOPICS[key], title=doc["title"], tests=doc["tests"],
                            solution=code["solution"], partial=code["negative"])
        single = (root / f"instructor/Cafe-{key}-Instructor-Only.zip").read_bytes()
        assert pack.admin._read_assignment_archive(single) == (doc, uploads)
        grading = _members(_members(single)["grading.zip"])
        assert json.loads(grading.pop("tests.json")) == tests
        assert grading == {f"{role}/main.py": code[role].encode() for role in ("solution", "negative")}
        assert _members(uploads["starter"]) == {"main.py": code["starter"].encode(),
                                               "README.md": pack.starter_readme(doc).encode()}
        public = dict(title=doc["title"], task=doc["description"], starter=code["starter"],
                      cases=[dict(name=t["title"], input=t["input"], output=t["output"])
                             for t in tests["tests"][:2]])
        handout = _members((root / f"student/Autograde-{key}.zip").read_bytes())
        assert set(handout) == {browser.PAGE}
        assert _lessons(handout[browser.PAGE]) == [dict(public, id="assigned", topic="수업 과제")]
        expected.append(dict(public, id=key, topic=pack.TOPICS[key]))
    assert _lessons(room) == expected
    files = _members(collection)
    files["0/solution.zip"] = files["1/solution.zip"]
    corrupt = _zip(files)
    with pytest.raises(trial_storage.LibraryError):
        trial_storage._records(BytesIO(corrupt), len(corrupt))


def test_reproducible_bundle_matches_only_the_expected_files_and_checksums(runtime):
    bundles = []
    for name in ("one", "two"):
        out, bundle = runtime.parent / name, runtime.parent / f"{name}.zip"
        pack.build(runtime, out, bundle=bundle)
        paths = [p for p in out.rglob("*") if p.is_file()]
        if os.name == "posix":
            assert all(p.stat().st_mode & 0o077 == 0 for p in [out, bundle, *paths])
        data = {p.relative_to(out).as_posix(): p.read_bytes() for p in paths}
        bundles.append(bundle.read_bytes())
        assert _members(bundles[-1]) == {"Campus-Cafe/" + k: v for k, v in data.items()}
        checksums = data.pop("SHA256SUMS")
        assert set(data) == {"START.html", pack.ROOM, pack.TERM,
                             *(f"student/Autograde-{key}.zip" for key in KEYS),
                             *(f"instructor/Cafe-{key}-Instructor-Only.zip" for key in KEYS)}
        assert checksums == "".join(f"{sha256(data[k]).hexdigest()}  {k}\n" for k in sorted(data)).encode()
    assert bundles[0] == bundles[1]


def test_teacher_and_student_text_cannot_end_the_data_block(runtime):
    # Source code and problem descriptions can contain literal HTML examples.
    marker = "</script><script>lesson</script>"
    teacher = pack.instructor_page([{"solution": marker}])
    assert marker.encode() not in teacher
    assert json.loads(teacher.split(b"<template>")[1].split(b"</template>")[0]) == [{"solution": marker}]
    lessons = [pack.material(key)[2] for key in KEYS]
    lessons[-1]["task"] += marker
    page = browser.read_template(runtime, packaged=True)
    handout = browser._render_zip(page, lessons[0], course=True)
    room = pack.classroom(handout, lessons)
    assert marker.encode() not in room
    assert _lessons(room)[-1]["task"] == lessons[-1]["task"]


@pytest.fixture
def source(tmp_path, monkeypatch):
    folder = tmp_path.resolve() / "lessons" / FIRST
    shutil.copytree(pack.SOURCE / FIRST, folder)
    monkeypatch.setattr(pack, "SOURCE", folder.parent)
    return folder


@pytest.mark.parametrize("leak", ["answer", "private"])
def test_private_copies_are_rejected_before_writing_any_handout(runtime, source, leak):
    output = runtime.parent / "output"
    bundle = runtime.parent / "private.zip"
    if leak == "answer":
        answer = (source / "solution.py").read_text(encoding="utf-8")
        (source / "starter.py").write_text("\n".join("# " + s for s in answer.splitlines()), encoding="utf-8")
        reason = "정답 코드"
    else:
        case = json.loads((source / "tests.json").read_bytes())["tests"][2]
        with (source / "README.md").open("a", encoding="utf-8") as readme:
            readme.write("\n" + case["input"])
        reason = "비공개 테스트 입력"
    with pytest.raises(ValueError, match=reason):
        pack.build(runtime, output, bundle=bundle)
    assert not output.exists() and not bundle.exists()


@pytest.mark.parametrize("edit", [{"public": True, "practice": True}, {"hint": ""}, {"weight": 19}])
def test_unsafe_test_edits_block_packaging(source, edit):
    path = source / "tests.json"
    grading = json.loads(path.read_bytes())
    grading["tests"][2].update(edit)
    path.write_text(json.dumps(grading, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError):
        pack.material(FIRST)


def test_missing_and_oversized_source_and_unknown_key_fail_closed(source):
    with pytest.raises(ValueError):
        pack.material("../01-functions")
    solution = source / "solution.py"
    solution.unlink()
    with pytest.raises(ValueError):
        pack.material(FIRST)
    solution.write_bytes(b"x" * (64 << 10))
    with pytest.raises(ValueError):
        pack.material(FIRST)


def test_unreviewed_runtime_and_incompatible_editor_cannot_be_distributed(runtime, monkeypatch):
    output = runtime.parent / "class"
    monkeypatch.setattr(pack, "SHELL_SHA256", "0" * 64)
    with pytest.raises(ValueError):
        pack.build(runtime, output)
    runtime.write_bytes(runtime.read_bytes() + b"changed")
    with pytest.raises(browser.LabUnavailable):
        pack.build(runtime, output)
    assert not output.exists()


def test_no_overwrite_or_nested_bundle(runtime):
    root = runtime.parent
    existing = root / "old"
    existing.mkdir()
    original = existing / "teacher.txt"
    original.write_bytes(b"notes")
    target = root / "new"
    bundle = root / "old.zip"
    bundle.write_bytes(b"archive")
    for folder, archive in [(existing, None), (target, bundle), (target, existing / "new.zip"),
                            (target, root / "new.pdf"), (root / "new.zip", root / "NEW.zip")]:
        with pytest.raises(ValueError):
            pack.build(runtime, folder, bundle=archive)
    assert original.read_bytes() == b"notes" and bundle.read_bytes() == b"archive"
    assert not target.exists() and not (existing / "new.zip").exists()


@pytest.mark.parametrize("replaced", [False, True])
def test_publish_failure_rolls_back_only_our_bundle(runtime, monkeypatch, replaced):
    output = runtime.parent / "class"
    bundle = runtime.parent / "private.zip"
    rename = Path.rename

    def unavailable(path, target):
        if target != output:
            return rename(path, target)
        assert bundle.is_file()
        if replaced:
            bundle.unlink()
            bundle.write_bytes(b"someone else's file")
        raise PermissionError("cannot publish folder")

    monkeypatch.setattr(Path, "rename", unavailable)
    with pytest.raises(PermissionError, match="cannot publish folder"):
        pack.build(runtime, output, bundle=bundle)
    if replaced:
        assert bundle.read_bytes() == b"someone else's file"
    else:
        assert not bundle.exists()
    assert not output.exists()
