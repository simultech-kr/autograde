"""Synthetic source, wheel and release checks for the offline Python notice supplement."""
from base64 import urlsafe_b64encode
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
import tarfile
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import receipt_python_notices as notices
finally:
    sys.path.pop(0)


def tar(entries):
    raw = BytesIO()
    with tarfile.open(fileobj=raw, mode="w:gz") as target:
        for path, body in entries:
            info = tarfile.TarInfo(path)
            if body is None:
                info.type = tarfile.SYMTYPE
                info.linkname = "/other"
            else:
                info.size = len(body)
            target.addfile(info, BytesIO(body or b""))
    return raw.getvalue()


def test_source_keeps_exact_bytes_but_rejects_shadowed_missing_and_linked_members():
    source = ("src/LICENSE", b"Example\r\n")
    assert notices._source(tar([source]), "src", {"LICENSE"}) == {"LICENSE": source[1]}
    for entries in ([source, source], [("other/LICENSE", b"copy")], [("src/LICENSE", None)], [("LICENSE", b"x")]):
        with pytest.raises(ValueError):
            notices._source(tar(entries), "src", {"LICENSE"})


def test_source_must_match_before_opening_it(tmp_path, capsys):
    notices.main(["--inputs"])
    hashes = json.loads(capsys.readouterr().out)
    assert set(hashes) == {"ci.yaml", "libffi-3.4.6.tar.gz", "cffi-2.1.1.tar.gz"}
    assert notices.COMMIT in hashes["ci.yaml"]["url"]
    path = tmp_path / "ci.yaml"
    path.write_bytes(b"changed")
    with pytest.raises(ValueError, match="SHA-256"):
        notices.checked(path, hashes["ci.yaml"]["sha256"])


def wheel_files():
    prefix = "example_tool-1.0.dist-info/"
    files = {prefix + "METADATA": b"Metadata-Version: 2.4\nName: example-tool\nVersion: 1.0\nLicense-File: LICENSE\n",
             prefix + "licenses/LICENSE": b"example\r\n", "example.py": b"raise RuntimeError('not imported')"}
    records = []
    for path, body in files.items():
        pin = urlsafe_b64encode(sha256(body).digest()).decode().rstrip("=")
        records.append(f"{path},sha256={pin},{len(body)}")
    files[prefix + "RECORD"] = ("\n".join([*records, prefix + "RECORD,,", ""])).encode()
    return files


def test_all_wheel_members_and_consistent_installation_role_required():
    name = "example_tool-1.0-py3-none-any.whl"
    source = wheel_files()
    raw = notices._archive(source)
    known, files = {}, {}
    pin = notices._wheel(name, raw, "standard/macos-arm64", "server", known, files)
    notices._wheel(name, raw, "google/macos-arm64", "server", known, files)
    assert known[pin]["wheel"]["record_files"] == 3
    assert known[pin]["targets"] == ["standard/macos-arm64", "google/macos-arm64"]
    assert list(files.values()) == [b"example\r\n"]
    with pytest.raises(ValueError, match="wheel"):
        notices._wheel(name, raw, "standard/ubuntu-amd64", "qa", known, files)
    for key in ("example.py", "example_tool-1.0.dist-info/licenses/LICENSE"):
        bad = notices._archive({**source, key: b"changed"})
        with pytest.raises(ValueError, match="RECORD"):
            notices._wheel(name, bad, "test", "server", {}, {})


def test_pending_native_rows_must_match_platform_and_status():
    known, pending, native = {}, [], {"cffi": {}, "cryptography": {}}
    for name in native:
        for platform in notices.SYSTEMS:
            pin = name + platform
            item = dict(evidence=pin, name=name, group="python", version="1", origin="path")
            targets = [f"google/{platform}", f"standard/{platform}"]
            known[pin] = dict(wheel=item, targets=targets)
            pending.append(dict(item, review_required=True, status="pending", targets=targets))
    for patch in ({"targets": pending[0]["targets"][:1]}, {"status": "approved"}, {"review_required": False},
                  {"origin": "renamed"}, {"evidence": "different"}):
        index = {"components": [dict(pending[0], **patch), *pending[1:]]}
        with pytest.raises(ValueError, match="Python 검토"):
            notices._native(index, known, {}, native, {})


def test_html_keeps_private_html_as_text_and_does_not_expose_build_paths():
    wheel = dict(name="<script>", version="1", declared="A & B", notices=["notices/sample.txt"])
    report = dict(wheels={"pin": dict(wheel=wheel)}, cffi={"upstream_members": []},
                  targets={"google/macos-arm64": dict(matched_files=1, application=["pin"], qa_only=[])})
    raw = notices.page(report, {notices.crypto.RECEIPT: b'{"components": []}'}).decode()
    assert "<script>" not in raw and "&lt;script&gt;" in raw and "A &amp; B" in raw
    assert "재배포 승인서가 아닙니다" in raw and 'href="notices/sample.txt"' in raw


def test_rebuild_is_reproducible_read_only_and_refuses_stale_output(tmp_path, monkeypatch):
    def fixture(*_):
        return (dict(wheels={}, cffi={"upstream_members": []}, targets={}, redistribution_approved=False),
                {notices.crypto.RECEIPT: b'{"components": []}'})

    monkeypatch.setattr(notices, "collect", fixture)
    out = tmp_path / "test.zip"
    args = [s for opt in ("operations", "offline", "crypto", "sources") for s in ("--" + opt, str(tmp_path))]
    args += ["--output", str(out)]
    notices.main(args)
    with ZipFile(out) as z:
        assert z.read("SHA256SUMS") == notices.checksums({k: z.read(k) for k in z.namelist() if k != "SHA256SUMS"})
        assert json.loads(z.read("report.json"))["redistribution_approved"] is False
    notices.main([*args, "--check"])
    out.write_bytes(b"changed")
    for options in (args, [*args, "--check"]):
        with pytest.raises(SystemExit):
            notices.main(options)
    assert out.read_bytes() == b"changed"


def test_libffi_preserves_member_and_notice_hashes_without_copying_source():
    head = b"/* Copyright Example\nPermission is hereby granted */"
    source = {name: head + b"\nimplementation" for name in notices.HEADERS}
    source.update({"LICENSE": b"Example", "LICENSE-BUILDTOOLS": b"Other",
                   "src/dlmalloc.c": b"Doug Lea\nVersion 2.8.3\n   Note: implementation",
                   "src/x86/win64.S": b"implementation", "configure.host": b"ffi64.c unix64.S ffiw64.c win64.S",
                   "Makefile.am": "\n".join(notices.HEADERS).encode()})

    def collect(files):
        return notices._libffi(tar([("libffi-3.4.6/" + key, value) for key, value in source.items()]), files)

    files = {}
    rows = collect(files)
    assert len(rows) == 21 and len(files) == 18
    for row in rows:
        assert row["sha256"] == notices.digest(source[row["member"]])
        if "notice" in row:
            assert row["notice_sha256"] == notices.digest(files[row["notice"]])
            assert b"implementation" not in files[row["notice"]]
    source["src/x86/ffiw64.c"] = b"/* implementation */"
    with pytest.raises(ValueError, match="머리말"):
        collect({})


def test_cffi_workflow_and_defined_symbol_are_both_required(monkeypatch):
    script = [""] * 238
    for line, text in [(77, "cp312-manylinux_x86_64"), (167, "-Dffi_call=cffistatic_ffi_call"),
                       (173, "https://github.com/libffi/libffi/archive/v3.4.6.tar.gz"),
                       (177, "--enable-shared=no"), (182, "manylinux2014"), (238, "cp312-macosx_arm64")]:
        script[line - 1] = text
    data = {"cffi/__init__.py": b"pass", "cffi-2.1.1.dist-info/licenses/LICENSE": b"Example",
            "module.so": b"cffistatic_ffi_call\0ffi64.c\0ffiw64.c\0"}
    monkeypatch.setattr(notices.lineage, "_contents", lambda raw, prefix: data)
    inputs = {"ci.yaml": "\n".join(script).encode()}
    monkeypatch.setattr(notices.lineage, "_elf", lambda raw, samples: {"defined_ffi_samples": []})
    with pytest.raises(ValueError, match="정적 빌드"):
        notices._cffi({"ubuntu-amd64": b"x"}, inputs, {})
    inputs["ci.yaml"] = inputs["ci.yaml"].replace(b"3.4.6", b"3.4.7")
    with pytest.raises(ValueError, match="빌드 정의"):
        notices._cffi({"ubuntu-amd64": b"x"}, inputs, {})
