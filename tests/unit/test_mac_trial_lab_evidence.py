"""Lab evidence tests use inert synthetic files and no network."""
from base64 import b64encode
from io import BytesIO
import json
from pathlib import Path
import sys
import tarfile
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import mac_trial_lab_evidence as lab
finally:
    sys.path.pop(0)


def pack(files):
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        for name, body in files.items():
            archive.writestr(name, body)
    return stream.getvalue()


@pytest.fixture
def sample(monkeypatch):
    files = {k: k.encode() for k in lab.FILES}
    files.update({"pyodide.asm.js": b"x" * 1_255_688, "pyodide.js": b"y" * 14_913})
    monkeypatch.setattr(lab, "FILES", {k: lab._digest(v) for k, v in files.items()})
    return files


@pytest.mark.parametrize("case", ["ok", "missing", "duplicate", "wrong-source", "false-version", "wrong-index",
                                  "changed-zip", "extra-entry", "wrong-notice", "inner-notice", "worker",
                                  "loader", "wasm", "lock", "stdlib", "extra-asset", "wrong-release"])
def test_offline_attach_checks_each_shipped_file_and_distinguishes_references(monkeypatch, sample, case):
    monkeypatch.setattr(lab, "_fetch", lambda _: pytest.fail("network request while building"))
    worker = sample["pyodide.asm.js"] + b"\n" + sample["pyodide.js"] + b"adapter"
    if case == "worker":
        worker = b"z" + worker[1:]
    if case == "loader":
        worker = worker.replace(b"y", b"z", 1)
    assets = {k: v for k, v in sample.items() if not k.endswith(".js")}
    if case in ("wasm", "lock", "stdlib"):
        assets[next(k for k in assets if case in k)] = b"mismatch"
    if case == "extra-asset":
        assets["extra"] = b"new"
    files, notices, rows = {}, [], []
    for name, (_, keys, _) in lab.SOURCES.items():
        key = keys[-1]
        path = "browser/" + key
        monkeypatch.setitem(lab.REFS, key, (lab.REFS[key][0], lab._digest(name.encode())))
        files["notices/" + path] = name.encode()
        notices.append(dict(title=name, text=name))
        rows.append(dict(group="lab", name=name, source=lab.LAB + "!/" + lab.HTML, version="", notices=[path]))
    if case == "wrong-notice":
        files["notices/browser/musl.txt"] = b"changed"
    if case == "inner-notice":
        notices[-1]["text"] = "changed"
    if case == "wrong-source":
        rows[0]["source"] += ".other"
    if case == "false-version":
        rows[1]["version"] = "1.2.5"
    if case == "missing":
        rows.pop()
    if case == "duplicate":
        rows.append(rows[0])
    obj = dict(pyodide="0.27.8" if case == "wrong-release" else "0.27.7", notices=notices,
               assets={k: b64encode(v).decode() for k, v in assets.items()}, worker=worker.decode())
    inner = {lab.HTML: b'<script id="data">' + json.dumps(obj).encode() + b"</script>"}
    if case == "extra-entry":
        inner["another.html"] = b"extra"
    files[lab.LAB] = pack(inner)
    monkeypatch.setattr(lab, "LAB_PIN", lab._digest(files[lab.LAB]))
    index = {k: [lab._digest(v), False] for k, v in files.items()}
    if case == "wrong-index":
        index[lab.LAB][0] = "0" * 64
    if case == "changed-zip":
        files[lab.LAB] += b"altered"
    with ZipFile(BytesIO(pack(files))) as archive:
        if case != "ok":
            with pytest.raises(ValueError):
                lab.attach(archive, index, rows)
            return
        lab.attach(archive, index, rows)
    assert all(row["version"] == "" for row in rows)
    proofs = {row["name"]: row["version_proof"] for row in rows}
    assert "input_version" not in proofs["Stackframe"] and proofs["Stackframe"]["kind"] == "unresolved"
    assert proofs["musl"]["input_version"] == "1.2.5" and proofs["LLVM compiler-rt"]["input_version"] == "17.0.4"
    tree = lab._digest(json.dumps(lab.FILES, sort_keys=True, separators=(",", ":")).encode())
    assert all(p["tree_sha256"] == tree and p["files"] == 5 for p in proofs.values())
    assert all(r["url"].startswith("https://") and len(r["sha256"]) == 64
               for p in proofs.values() for r in p["references"])


@pytest.mark.parametrize("case", ["ok", "changed", "missing", "wrong-source", "wrong-map", "wrong-hash"])
def test_reviewer_matches_npm_members_and_source_map_before_accepting(monkeypatch, sample, case):
    sources = dict(env=b"PYODIDE_EMSCRIPTEN_VERSION ?= 3.1.58", sdk=b"install --build=Release $(PYODIDE_EMSCRIPTEN_VERSION)",
                   musl=b"1.2.5\n", llvm=b"based on release 17.0.4", port=b"source")
    if case == "changed":
        sample["pyodide.js"] = b"other"
    if case == "missing":
        del sample["python_stdlib.zip"]
    sample["pyodide.js.map"] = json.dumps({
        "sources": ["other" if case == "wrong-map" else "../" + lab.STACK],
        "sourcesContent": ["different" if case == "wrong-source" else "source"],
    }).encode()
    stream = BytesIO()
    with tarfile.open(fileobj=stream, mode="w:gz") as tgz:
        for k, v in sample.items():
            info = tarfile.TarInfo("package/" + k)
            info.size = len(v)
            tgz.addfile(info, BytesIO(v))
    sources["npm"] = stream.getvalue()
    monkeypatch.setattr(lab, "REFS", {k: (k, lab._digest(v)) for k, v in sources.items()})
    monkeypatch.setattr(lab, "_fetch", sources.__getitem__)
    if case == "wrong-hash":
        sources["port"] = b"changed"
    if case == "ok":
        lab.verify_upstream()
    else:
        with pytest.raises(ValueError):
            lab.verify_upstream()
