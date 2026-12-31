"""Check the six pending browser entries against the frozen local releases."""
from base64 import b64decode
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile

import pytest

from scripts import coaching_browser_sources as browser


OUTPUT = Path(__file__).resolve().parents[2] / "output"
CLASSROOM = OUTPUT / "Autograde-Python-Classroom-R10.49.32"
PRIOR = OUTPUT / "Autograde-Python-Distribution-Review-R10.49.29"


@pytest.fixture(scope="module")
def evidence():
    if not CLASSROOM.is_dir() or not PRIOR.is_dir():
        pytest.skip("Frozen review handouts are separate from the source checkout")
    files = browser.collect(CLASSROOM, PRIOR)
    return files, json.loads(files["index.json"])


def test_matches_original_targets_and_notice_bytes(evidence):
    files, index = evidence
    targets = json.loads((CLASSROOM / "review-targets.json").read_bytes())
    selected = [row for row in targets["components"] if row["group"] == "browser"]
    assert index["release"] == targets["release"] == "R10.49.32"
    assert len(index["packages"]) == 3
    for name, pin in index["packages"].items():
        assert sha256((CLASSROOM / name).read_bytes()).hexdigest() == pin
    assert len(selected) == len(index["items"]) == 6
    assert len(index["notices"]) == 14
    assert set(files) == {"index.json", "source-trees.json", *(n["path"] for n in index["notices"])}
    for row, target in zip(index["items"], selected, strict=True):
        assert target.items() <= row.items()
        assert row["independent_version"] is None and row["version"] == ""
        assert row["source_reference"]["version_confirmed"] is False
        assert row["finding"] and row["remaining"]
        assert sha256(files[row["notice"]]).hexdigest() == target["evidence"]
    assert all(index[k] is False for k in (*browser.portal.FLAGS, "signed", "full_sbom"))
    assert index["inventory_release"] == "R10.49.31"
    assert len(index["pages"]) == 3 and index["pages"][0]["location"] == "professor/visit/TRY.html"
    for edition, server in index["servers"].items():
        assert server["archive_sha256"] == targets["kits"][edition]
        assert server["wheel_sha256"] == targets["server_wheel_sha256"]
    assert set(index["servers"]) == {"standard", "google"}


def test_runtime_markers_and_pinned_source_comparison(evidence):
    files, index = evidence
    with ZipFile(CLASSROOM / "student/Autograde-Python-Lab.zip") as lab:
        page = lab.read("Autograde-Python-Lab.html")
    data = json.loads(page.partition(b'id="data">')[2].partition(b"</script>")[0])
    runtime = {"pyodide.asm.wasm": b64decode(data["assets"]["pyodide.asm.wasm"]),
               "pyodide.js": data["worker"].encode()[1_255_689:1_270_602]}
    observed = {row["key"]: row["observed"] for row in index["items"]}
    for item in observed.values():
        raw = runtime[item["file"]]
        assert sha256(raw).hexdigest() == index["pyodide_files"][item["file"]]
        for marker, offset in item["offsets"].items():
            assert raw.startswith(marker.encode(), offset)
    assert len(observed["compiler-rt"]["offsets"]) == 14
    assert '"StackFrame"' in observed["stackframe"]["offsets"]
    assert observed["hacl"]["cpython"]["sha256"] == observed["hacl"]["upstream"]["sha256"]
    assert observed["blake2"]["cpython"]["sha256"] != observed["blake2"]["upstream"]["sha256"]
    assert observed["karamel"]["source_diff"]["removed"] == [[85, 159], [181, 196]]
    fork = observed["musl"]["comparison"]["fork"]
    assert fork["changed"] == ["src/linux/statx.c", "src/thread/pthread_join.c"]
    assert len(fork["sdk_only"]) == 7
    trees = json.loads(files["source-trees.json"])
    for key in ("musl", "compiler-rt"):
        item = observed[key]
        assert item["notice_git_blob"] == trees[item["tree"]][item["path"]]


def test_reject_modified_target_list_before_unpacking(tmp_path):
    (tmp_path / browser.TARGETS).write_bytes(b"{}")
    with pytest.raises(ValueError, match="review-targets.json"):
        browser.collect(tmp_path, tmp_path)


@pytest.mark.parametrize("modified", ["browser-sources.json", "server/browser/source-trees.json"])
def test_reject_previous_input_substitution(tmp_path, modified):
    if not CLASSROOM.is_dir() or not PRIOR.is_dir():
        pytest.skip("Requires local frozen inputs")
    for name in ("browser-sources.json", "server/browser/source-trees.json"):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((PRIOR / name).read_bytes() + (b" " if modified == name else b""))
    with pytest.raises(ValueError, match=Path(modified).name):
        browser.collect(CLASSROOM, tmp_path)


def test_reject_fake_professor_zip_before_parsing(tmp_path):
    if not CLASSROOM.is_dir() or not PRIOR.is_dir():
        pytest.skip("Requires local frozen inputs")
    (tmp_path / browser.TARGETS).write_bytes((CLASSROOM / browser.TARGETS).read_bytes())
    (tmp_path / browser.CATALOG.instructor).write_bytes(b"not a zip")
    with pytest.raises(ValueError, match="Autograde-Python-Professor"):
        browser.collect(tmp_path, PRIOR)


def test_refuse_missing_or_duplicate_runtime_markers():
    for raw in (b"", b"StackFrame StackFrame"):
        with pytest.raises(ValueError, match="StackFrame"):
            browser._offsets(raw, "StackFrame")
