"""No network, installed app, or third-party code is required for these checks."""
from base64 import b64encode
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import mac_trial_sdk_delta as sdk
finally:
    sys.path.pop(0)


@pytest.fixture
def review(tmp_path, monkeypatch):
    musl = {"COPYRIGHT": "c", "VERSION": "v", "a": "same", "b": "orig", "c": "omitted"}
    builtins = {f"lib/builtins/f{i}.c": str(i) for i in range(14)}
    wasm = b"".join(b"../system/lib/compiler-rt/" + k.encode() + b"\0" for k in builtins)
    builtins["LICENSE.TXT"] = "n"
    files = dict(musl=musl, builtins=builtins, sdk_musl={**musl, "b": "changed", "d": "extra"},
                 sdk_builtins={**builtins, "lib/builtins/f5.c": "patched"})
    del files["sdk_musl"]["c"]
    monkeypatch.setattr(sdk, "PINS", {k: sdk.lab._digest(sdk._encode(v)) for k, v in files.items()})
    monkeypatch.setattr(sdk, "collect", lambda: files)
    monkeypatch.setattr(sdk.lab, "_fetch", lambda url: pytest.fail("unexpected network request"))
    installed = tmp_path / "installed.zip"
    data = dict(assets={"pyodide.asm.wasm": b64encode(wasm).decode()})
    with ZipFile(installed, "w") as z:
        z.writestr(sdk.lab.HTML, '<script id="data">' + json.dumps(data) + '</script>')
    original = installed.read_bytes()

    def inspect(raw):
        if raw != original:
            raise ValueError("altered lab")
        return {k: {"version_confirmed": False} for k in ["musl", "LLVM compiler-rt"]}

    monkeypatch.setattr(sdk.lineage, "inspect_lab", inspect)
    return installed, tmp_path / "report"


def test_round_trip_no_local_paths_or_version_promotion(review, monkeypatch):
    result = sdk.inspect(*review, online=True)
    monkeypatch.setattr(sdk, "collect", lambda: pytest.fail("collector ran in offline mode"))
    assert sdk.inspect(*review) == result
    assert str(review[0].parent) not in json.dumps(result)
    assert result["musl"] == dict(sdk_files=5, matching=3, changed=["b"], sdk_only=["d"], base_only_count=1)
    assert result["compiler_rt_builtins"]["sdk_files"] == 14
    assert result["version_confirmed"] is False
    assert [x["path"] for x in result["wasm_paths"] if not x["matches"]] == ["lib/builtins/f5.c"]
    with pytest.raises(ValueError):
        sdk.inspect(*review, online=True)


@pytest.mark.parametrize("target", ["installed", "report", "source", "symlink", "missing"])
def test_changed_or_replaced_evidence_fails(review, target, monkeypatch):
    path, folder = review
    sdk.inspect(*review, online=True)
    source, report = folder / sdk.SOURCE, folder / sdk.REPORT
    if target == "installed":
        path.write_bytes(b"modified")
    elif target == "report":
        report.write_bytes(report.read_bytes().replace(b'"version_confirmed": false', b'"version_confirmed": true'))
    elif target == "source":
        source.write_bytes(source.read_bytes().replace(b"patched", b"5"))
    elif target == "symlink":
        # Creating real symlinks can require elevated privileges on Windows.
        original = Path.is_symlink
        monkeypatch.setattr(Path, "is_symlink", lambda path: path == source or original(path))
    else:
        report.unlink()
    with pytest.raises(ValueError):
        sdk.inspect(*review)


@pytest.mark.parametrize("defect", ["truncated", "duplicate", "revision", "subtree"])
def test_partial_or_incorrect_git_trees_rejected(monkeypatch, defect):
    root = dict(path="compiler-rt", type="tree", sha="wrong" if defect == "subtree" else sdk.CRT)
    response = dict(sha="wrong" if defect == "revision" else sdk.LLVM, truncated=defect == "truncated",
                    tree=[root, root] if defect == "duplicate" else [root])

    def fetch(url):
        assert url == sdk._url("llvm")
        return json.dumps(response).encode()

    monkeypatch.setattr(sdk.lab, "_fetch", fetch)
    with pytest.raises(ValueError):
        sdk.collect()


def test_only_blobs_in_scope_are_compared():
    entries = {n: dict(sha="id", type="blob") for n in
               ["x/lib/builtins/a.c", "x/LICENSE.TXT", "x/lib/asan/b.c", "x2/LICENSE.TXT"]}
    entries["x/lib/builtins/arch"] = dict(type="tree")
    assert sdk._files(entries, "x/", builtins=True) == {"lib/builtins/a.c": "id", "LICENSE.TXT": "id"}


def test_new_unrecognized_marker_is_not_silently_dropped(review):
    with ZipFile(review[0]) as z:
        data = json.loads(z.read(sdk.lab.HTML).split(b">")[1].split(b"<")[0])
    raw = sdk.b64decode(data["assets"]["pyodide.asm.wasm"])
    data["assets"]["pyodide.asm.wasm"] = b64encode(raw + b"system/lib/compiler-rt/lib/builtins/alt/a.c\0").decode()
    out = BytesIO()
    with ZipFile(out, "w") as z:
        z.writestr(sdk.lab.HTML, '<script id="data">' + json.dumps(data) + '</script>')
    with pytest.raises(ValueError):
        sdk._markers(out.getvalue())
