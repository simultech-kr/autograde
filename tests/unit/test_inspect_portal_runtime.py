"""Use synthetic HTML and tiny blobs. No binary release or browser required."""
from base64 import b64encode, b64decode
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
import tarfile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import inspect_portal_runtime as runtime
finally:
    sys.path.pop(0)


pytestmark = pytest.mark.skipif(os.name != "posix", reason="Offline package inspection runs on macOS/Linux")
desk, kit = runtime.delivery, runtime.kit


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True).replace("<", r"\u003c").encode()


def b64(data):
    return b64encode(data).decode()


def pack(values):
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        for name, data in values.items():
            archive.writestr(name, data)
    return stream.getvalue()


def tar(values):
    stream = BytesIO()
    with tarfile.open(fileobj=stream, mode="w:gz") as archive:
        for name, data in values.items():
            member = tarfile.TarInfo("Autograde-Institution-Python/source/" + name)
            member.size = len(data)
            archive.addfile(member, BytesIO(data))
    return stream.getvalue()


def page(name, values):
    return f'<script type="application/json" id="{name}">'.encode() + encode(values) + b"</script>"


@pytest.fixture
def build(monkeypatch, tmp_path):
    """Pin the synthetic release independently of which failure is injected."""
    base = [dict(title=f"Notice {number}", text=f"Text </pre><script>blocked()</script> {number}",
                 url=f"https://example.org/notice/{number}") for number in range(9)]
    pins = tuple((f"k{i}", n["title"], f"fixture/{i}", runtime.digest(n["text"].encode())) for i, n in enumerate(base))
    extras = runtime.NOTICES["extra_notices"]()
    full = base + extras
    script = {"bridge": "bridge bytes", "worker": "worker bytes"}
    assets = {k: k.encode() for k in ("pyodide-lock.json", "pyodide.asm.wasm", "python_stdlib.zip")}
    common = dict(**script, assets={k: b64(v) for k, v in assets.items()}, version="3.12.7", pyodide="0.27.7")
    pins_module = runtime.NOTICES["verify_runtime"].__globals__
    monkeypatch.setitem(pins_module, "_ORIGINAL", runtime.canonical(base))
    monkeypatch.setitem(pins_module, "_ASSETS", {k: runtime.digest(v) for k, v in assets.items()})
    monkeypatch.setitem(pins_module, "_SCRIPTS", {k: runtime.digest(v.encode()) for k, v in script.items()})
    monkeypatch.setitem(runtime.BROWSER, "NOTICES", pins)
    monkeypatch.setattr(runtime, "FULL_DIGEST", runtime.canonical(full))
    root = tmp_path.resolve() / "desk"
    work = tmp_path.resolve() / "source"
    work.mkdir(mode=0o700)

    def handoff(fault=None, *, release=desk.CHECK_RELEASE):
        public = page("data", dict(common, notices=full, lessons=["private-sentinel-not-for-inventory"]))
        sample = pack({kit.PAGE: public})
        studio = dict(common, notices=full)
        if fault == "trimmed":
            studio["notices"] = base
        if fault == "worker":
            studio["worker"] += "changed"
        if fault == "asset":
            studio["assets"] = {**studio["assets"], "pyodide.asm.wasm": b64(b"other")}
        if fault == "altered":
            studio["notices"] = full[:-1] + [dict(full[-1], text="different")]
        lab = b64(public + (b" " if fault == "nested" else b""))
        preview = {"student/" + desk.RELEASES[release]["student"][0]: sample,
                   "MAKE-LESSON.html": page("runtime", studio),
                   "Autograde-Python-Teaching.html": page("exercise", dict(lab=lab))}
        if fault == "duplicate":
            preview["MAKE-LESSON.html"] *= 2
        monkeypatch.setitem(desk.PREVIEWS, release, set(preview))
        stock = page("data", dict(common, notices=base if fault != "stock" else full))
        stock_zip = pack({kit.PAGE: stock})
        monkeypatch.setattr(kit, "LAB_SHA256", runtime.digest(stock_zip))
        monkeypatch.setattr(kit, "PAGE_SHA256", runtime.digest(stock))
        raw = encode(extras[:4] if fault == "supplement" else extras)
        whl = pack({runtime.STUDIO_NOTICES: raw if fault != "wheel" else raw + b"\n"})
        server = tar({kit.LAB: stock_zip, "src/" + runtime.STUDIO_NOTICES: raw, runtime.WHEEL: whl})
        files, links, rows = {}, {}, []
        for (key, title, location, pin), entry in zip(pins, base, strict=True):
            name = f"notices/browser/{key}.txt"
            files[name] = entry["text"].encode()
            links[name] = pin
            rows.append(dict(group="학생 실습실", name=title, sha256=kit.PAGE_SHA256, notices=[name],
                             location="https://raw.githubusercontent.com/" + location))
        if fault == "indexed":
            files[name] = b"changed"
        server_name = desk.RELEASES[release]["institution"][0]
        files[runtime.KIT_NAME] = server
        report_release = fault.removeprefix("report:") if fault and fault.startswith("report:") else release
        files["review.json"] = encode(dict(release=report_release, host="macOS-arm64", kit_sha256=runtime.digest(server),
                                           student_sample_sha256=runtime.digest(sample), components=rows, files=links))
        install = pack({server_name[:-4] + "/" + key: value for key, value in files.items()})
        packages = dict(instructor=pack(preview), student=sample, institution=install)
        bundles = {key: (desk.RELEASES[release][key][0], len(data), runtime.digest(data))
                   for key, data in packages.items()}
        monkeypatch.setitem(desk.RELEASES, release, bundles)
        for key in ("instructor", "institution"):
            (work / bundles[key][0]).write_bytes(packages[key])
        desk.build(work / bundles["instructor"][0], work / server_name, root)
        return root

    return handoff


@pytest.mark.parametrize("release,teacher", [
    ("R10.39", "Autograde-Python-Demo-R10.39.zip"),
    ("R10.40", "Autograde-Python-Classroom-R10.39.zip"),
    ("R10.41", "Autograde-Python-Classroom-R10.39.zip"),
])
def test_mixed_scope_verified_reproducible_and_exportable(tmp_path, build, release, teacher):
    source, out = build(release=release), tmp_path.resolve() / "evidence"
    info = runtime.run(source, out)
    assert info == runtime.run(source, out, check=True)
    assert info == runtime.run(source, out.with_name("second"))
    inventory = json.loads((out / "inventory.json").read_bytes())
    assert info["release"] == inventory["release"] == release
    artifacts = {item["role"]: item["name"] for item in inventory["artifacts"]}
    assert artifacts["instructor"] == teacher
    assert artifacts["institution"] == f"Autograde-Portal-{release}-macos-arm64.zip"
    assert [item["notices"] for item in inventory["pages"]] == [9, 14, 14, 14]
    assert not inventory["production_approved"] and not inventory["publisher_verified"]
    assert not inventory["license_review_complete"]
    assert len(inventory["components"]) == 5 and info["files"] == 17
    assert inventory["notices_sha256"] == runtime.FULL_DIGEST
    assert inventory["supplemental_sha256"] == runtime.canonical(runtime.NOTICES["extra_notices"]())
    assert sum(row["supplemental"] for row in inventory["notices"]) == 5
    for record in inventory["notices"]:
        assert runtime.digest((out / record["path"]).read_bytes()) == record["sha256"]
    html = (out / "START.html").read_text(encoding="utf-8")
    assert f"기관 검토용 · {release}" in html and f"Autograde {release}</title>" in html
    assert f'download="Autograde-Browser-Notices-{release}.zip"' in html
    assert ("Classroom R10.39" in html) == (release != "R10.39")
    assert ("--course-zip" in html) == (release == "R10.41")
    assert "고지 9건" in html and "고지 14건" in html and "default-src 'none'" in html
    assert "<script" not in html and "&lt;script&gt;" in html
    for entry in out.rglob("*"):
        if entry.is_file():
            data = entry.read_bytes()
            assert b"private-sentinel" not in data and str(tmp_path).encode() not in data
    downloads = re.findall(r'href="data:application/octet-stream;base64,([^"]+)" download="([^"]+)"', html)
    assert len(downloads) == 16
    for raw, name in downloads:
        data = b64decode(raw, validate=True)
        if name.endswith(".zip"):
            with ZipFile(BytesIO(data)) as bundle:
                assert set(bundle.namelist()) == {"inventory.json", *(r["path"] for r in inventory["notices"])}
                for key in bundle.namelist():
                    assert bundle.read(key) == (out / key).read_bytes()
        else:
            assert data == (out / ("notices" if name.endswith(".txt") else "") / name).read_bytes()


@pytest.mark.parametrize("release,report", [("R10.39", "R10.40"), ("R10.40", "R10.39"), ("R10.41", "R10.40")])
def test_institution_review_must_match_verified_server_not_teacher(tmp_path, build, release, report):
    root = build("report:" + report, release=release)
    output = tmp_path.resolve() / "review"
    with pytest.raises(ValueError, match="대조 기록"):
        runtime.run(root, output)
    assert not output.exists()


def test_earlier_mac_handoff_is_outside_runtime_review(tmp_path, build):
    root = build(release="R10.38")
    output = tmp_path.resolve() / "review"
    with pytest.raises(ValueError, match="Apple Silicon Mac"):
        runtime.run(root, output)
    assert not output.exists()


@pytest.mark.parametrize("fault", ["trimmed", "altered", "worker", "asset", "stock", "wheel", "supplement",
                                   "nested", "duplicate", "indexed"])
@pytest.mark.parametrize("release", ["R10.39", "R10.40", "R10.41"])
def test_inspect_valid_archives_reject_bad_internal_evidence(tmp_path, build, fault, release):
    root, output = build(fault, release=release), tmp_path.resolve() / "review"
    with pytest.raises(ValueError):
        runtime.run(root, output)
    assert not output.exists()


@pytest.mark.parametrize("fault", ["student", "institution", "instructor", "preview", "extra", "output", "alias"])
def test_fail_closed_before_inspector_views_contents(tmp_path, monkeypatch, build, fault):
    root, output = build(), tmp_path.resolve() / "review"
    if fault == "extra":
        (root / "notes.txt").write_bytes(b"oops")
    elif fault == "alias":
        (tmp_path / "alias").symlink_to(root, target_is_directory=True)
        root = tmp_path.resolve() / "alias"
    elif fault == "output":
        output = root / "review"
    else:
        path = next((root / fault).iterdir()) if fault != "preview" else root / "preview" / "MAKE-LESSON.html"
        raw = path.read_bytes()
        path.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
    monkeypatch.setattr(runtime, "block", lambda *_: pytest.fail("read an unverified payload"))
    with pytest.raises(ValueError):
        runtime.run(root, output)
    assert not output.exists()


def test_do_not_overlay_and_reject_modified_result(tmp_path, build):
    root, output = build(), tmp_path.resolve() / "review"
    runtime.run(root, output)
    item = output / "notices" / "hacl.txt"
    item.write_text("changed", encoding="utf-8")
    with pytest.raises(ValueError):
        runtime.run(root, output)
    assert item.read_text(encoding="utf-8") == "changed"
    with pytest.raises(ValueError):
        runtime.run(root, output, check=True)


def test_course_zip_matches_only_the_reviewed_shell_and_redacts_all_lesson_data(build, monkeypatch):
    root = build(release="R10.41")
    path = root.parent / "private-sentinel.zip"
    public = next((root / "student").iterdir())
    with ZipFile(public) as z:
        data = runtime.block(z.read(kit.PAGE), "data")
    head = b'<script type="application/json" id="data">{"lessons":'
    data.pop("lessons")
    worker = data.pop("worker")

    def tail():
        return b',"worker":' + encode(worker) + b"," + encode(data)[1:] + b"</script>"

    def packed(body):
        buf = BytesIO()
        entry = ZipInfo(kit.PAGE)
        entry.create_system = 3
        entry.external_attr = 0o100644 << 16
        entry.compress_type = ZIP_DEFLATED
        with ZipFile(buf, "w") as z:
            z.writestr(entry, body)
        return buf.getvalue()

    lesson = dict(id="assigned", topic="수업 과제", title="private-sentinel", task="task", starter="code",
                  cases=[dict(name="case", input="", output="")])
    raw = json.dumps([lesson], ensure_ascii=False).encode()
    suffix = tail()
    monkeypatch.setattr(runtime, "COURSE_SHELL", runtime.digest(head + suffix))
    good = packed(head + raw + suffix)
    path.write_bytes(good)
    report = runtime.verify_course(root, path)
    assert report["runtime_match"] and report["components"] == 5 and report["notices"] == 14
    assert "private-sentinel" not in str(report) and runtime.digest(good) not in str(report)
    assert not report["license_review_complete"] and not report["production_approved"]
    for bad in (good + b"extra", good[:-5], packed(b"!" + head + raw + suffix),
                packed(head + raw + suffix + b"!"), packed(head + b"[]" + suffix),
                packed(head + raw.replace(b"code", b"</script>") + suffix),
                packed(head + raw.replace(b"code", b"changed") + suffix.replace(b"worker bytes", b"other"))):
        path.write_bytes(bad)
        with pytest.raises(ValueError, match="공개 연습 ZIP") as error:
            runtime.verify_course(root, path)
        assert "private-sentinel" not in str(error.value)
    # A changed shell pin alone cannot authorize a nine-notice runtime.
    data["notices"] = data["notices"][:9]
    monkeypatch.setattr(runtime, "COURSE_SHELL", runtime.digest(head + tail()))
    path.write_bytes(packed(head + raw + tail()))
    with pytest.raises(ValueError, match="공개 연습 ZIP"):
        runtime.verify_course(root, path)


def test_course_zip_requires_new_handoff(build):
    root = build(release="R10.40")
    with pytest.raises(ValueError, match="R10.41"):
        runtime.verify_course(root, root.parent / "unused.zip")
