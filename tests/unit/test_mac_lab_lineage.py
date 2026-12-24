"""Synthetic, offline coverage for the exact Mac lab provenance review."""
from base64 import b64encode
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import mac_lab_lineage as lineage
finally:
    sys.path.pop(0)

lab = lineage.lab


@pytest.fixture
def sample(monkeypatch):
    def fixture(defect):
        wasm = (lineage.CLANG if defect != "compiler" else "0"*40).encode()
        if defect != "source":
            wasm += b"system/lib/compiler-rt/lib/builtins/a.c"
        marker = b"StackFrame$$fromString"
        assets = {
            "pyodide.asm.wasm": wasm,
            "pyodide-lock.json": json.dumps({"info": {"version": "0.27.7", "platform":
                                           "wrong" if defect == "lock" else lineage.PLATFORM}}).encode(),
            "python_stdlib.zip": b"stdlib",
        }
        asm = marker.ljust(1_255_688)
        js = (b"changed" if defect == "worker" else marker).ljust(14_913)
        members = {**assets, "pyodide.asm.js": asm, "pyodide.js": js}
        monkeypatch.setattr(lab, "FILES", {k: lab._digest(v) for k, v in members.items()})
        notices = []
        for name, (_, refs, _) in lab.SOURCES.items():
            key = refs[-1]
            monkeypatch.setitem(lab.REFS, key, (lab.REFS[key][0], lab._digest(name.encode())))
            notices.append({"title": name, "text": name if defect != "notice" else "altered"})
        if defect == "duplicate":
            notices.append(notices[-1])
        data = dict(pyodide="0.27.7", worker=(asm+b"\n"+js).decode(), notices=notices,
                    assets={k: b64encode(v).decode() for k, v in assets.items()})
        out = BytesIO()
        with ZipFile(out, "w") as z:
            z.writestr(lab.HTML, '<script id="data">' + json.dumps(data) + '</script>')
            if defect == "unexpected":
                z.writestr("extra", b"unexpected")
        raw = out.getvalue()
        monkeypatch.setattr(lab, "LAB_PIN", lab._digest(raw))
        return raw + (b"modified" if defect == "outer" else b"")

    return fixture


def test_inspect_is_offline_and_binds_input_without_claiming_versions(monkeypatch, sample):
    monkeypatch.setattr(lab, "_fetch", lambda url: pytest.fail("unexpected connection"))
    raw = sample("")
    rows = lineage.inspect_lab(raw)
    assert lineage.inspect_lab(raw) == json.loads(json.dumps(rows))
    assert {k: r["reference_version"] for k, r in rows.items()} == {
        "Stackframe": "1.3.4", "musl": "1.2.5", "LLVM compiler-rt": "17.0.4"}
    for row in rows.values():
        assert row["lab_sha256"] == lab._digest(raw)
        assert row["version_confirmed"] is False and "version" not in row
        assert row["summary"] and row["references"]
        assert all(ref["url"].startswith("https://") and len(ref["sha256"]) == 64
                   for ref in row["references"])
    assert rows["musl"]["clang_revision"] == lineage.CLANG
    assert rows["LLVM compiler-rt"]["wasm_sha256"] == lab.FILES["pyodide.asm.wasm"]
    assert rows["Stackframe"]["source_sha256"] == lab.REFS["port"][1]


@pytest.mark.parametrize("defect", ["outer", "compiler", "source", "lock", "notice", "duplicate", "worker", "unexpected"])
def test_bad_artifacts_fail_closed(sample, defect):
    with pytest.raises(ValueError):
        lineage.inspect_lab(sample(defect))


@pytest.mark.parametrize("defect", ["", "compiler", "emscripten", "sdk", "paths"])
def test_sdk_release_matches_compiler_and_patch_paths(defect):
    deps = f"'emscripten_revision': '{lineage.EM}', 'llvm_project_revision': '{lineage.CLANG}'"
    if defect == "compiler":
        deps = deps.replace(lineage.CLANG, "unknown")
    if defect == "emscripten":
        deps = deps.replace(lineage.EM, "unknown")
    files = {"tags": json.dumps({"releases": {"3.1.58": "wrong" if defect == "sdk" else lineage.SDK}}),
             "deps": b64encode(deps.encode()),
             **dict.fromkeys(lineage.PATCHES, b"diff --git a/src/a.js b/src/a.js\n")}
    if defect == "paths":
        files[next(iter(lineage.PATCHES))] = b"diff --git a/system/lib/libc/a.c b/system/lib/libc/a.c\n"
    if defect:
        with pytest.raises(ValueError):
            lineage._verify_sdk(files)
    else:
        lineage._verify_sdk(files)


def test_stack_tokens_preserve_literals_and_operators():
    tokens = lineage._tokens("fn('two words', x === y,)")
    assert tokens == lineage._tokens('fn("two words",x===y)')
    assert tokens != lineage._tokens('fn("two  words",x===y)')
    assert tokens != lineage._tokens('fn("two words",x!==y)')


def test_source_review_rejects_altered_upstream_before_parsing(monkeypatch):
    monkeypatch.setattr(lab, "verify_upstream", lambda: None)
    monkeypatch.setattr(lab, "_fetch", lambda url: b"unexpected response")
    with pytest.raises(ValueError):
        lineage.verify_upstream()
