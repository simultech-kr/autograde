"""Check mandatory dpkg relationships without installing packages or starting a container."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from scripts import build_classroom55 as kits
from scripts.classroom55.debian_graph import _matches, resolve
from scripts.grading import build_python_runtime as runtime, python_runtime_inventory as oci


def _inputs(*records):
    status = "\n".join(
        f"Package: {name}\nStatus: install ok installed\nArchitecture: {arch}\nVersion: {version}\n"
        f"{fields}Description: synthetic\n Depends: ignored in the description\n"
        for name, version, arch, fields in records
    ).encode()
    pin = sha256(status).hexdigest()
    return status, [dict(name=name, version=version, arch=arch, status_sha256=pin)
                    for name, version, arch, _ in records]


@pytest.mark.parametrize(("left", "op", "right"), [
    ("1:1.0", ">>", "777.0-9"), ("2:1", "<<", "3:1"), ("0:1.0-0", "=", "1.0"),
    ("1.0~~rc", "<<", "1.0~rc"), ("1.0~rc", "<<", "1.0"), ("1.0", ">>", "1.0~beta"),
    ("1.0-2", "<<", "1.0-10"), ("1.09-0010", "=", "1.9-10"),
    ("1.0-1+b1", ">=", "1.0-1"), ("1.0-1+b9", "<=", "1.0-1+b10"),
    ("1.0z", "<<", "1.0+"), ("1.1-1-2", ">>", "1.1-9"),
    ("1.0a", "<<", "1.0b"), ("1.0A", "<<", "1.0a"), ("1.0+dev", ">>", "1.0"),
])
def test_version_order(left, op, right):
    assert _matches(left, op, right)
    assert not _matches(left, {"<<": ">=", "<=": ">>", ">=": "<<", ">>": "<=", "=": ">>"}[op], right)


def test_dependencies_are_ordered_deduplicated_and_present_for_leaves():
    args = _inputs(
        ("front", "2", "all", "Depends: shell, lib (>= 2) | helper (<< 3), missing | shell\n"
                               "Pre-Depends: lib (= 1) | missing\nRecommends: absent\n"),
        ("lib", "1", "amd64", ""),
        ("helper", "2.9", "all", "Provides: shell\n"),
    )
    result = resolve("amd64", *args)
    assert result["edges"] == {
        "amd64:debian:front": ["amd64:debian:helper", "amd64:debian:lib"],
        "amd64:debian:lib": [], "amd64:debian:helper": [],
    }
    assert [row["reason"] for row in result["excluded"]] == [
        "version-mismatch", "not-installed", "alternative-not-selected",
    ]
    assert result["counts"] == dict(packages=3, depends=3, pre_depends=1, provides=1,
                                    alternatives=3, virtual=2, edges=2)


def test_explicit_virtual_version_is_independent_of_package_version():
    args = _inputs(("app", "1", "all", "Pre-Depends: abi (>= 2:3)\n"),
                   ("provider", "1", "arm64", "Provides: abi (= 2:3.0)\n"))
    assert resolve("arm64", *args)["edges"]["arm64:debian:app"] == ["arm64:debian:provider"]


@pytest.mark.parametrize("relation", [
    "Depends: missing", "Pre-Depends: missing", "Depends: helper (>= 900)", "Depends: shell (>= 1)",
    "Depends: shell | helper (>= text)", "Depends: shell | ", "Depends: shell, ", "Depends: shell:amd64",
    "Depends: shell\nDepends: shell", "Depends: shell\n , helper", "Provides: helper (>= 3)",
    "Provides: alias, alias", "Provides: alias | alias2", "Depends:shell", "depends: shell",
    "Depends: shell || helper", "Depends: shell [arm64]", "Depends: helper (=> 2)",
    "Depends: app", "Depends: helper (= 1-)", "Depends: helper (>= 1:)", "Depends: abi (>= 2)",
])
def test_missing_unversioned_or_unsupported_relations_fail_closed(relation):
    args = _inputs(("app", "1", "all", relation + "\n"),
                   ("helper", "8", "all", "Provides: shell, abi (= 1)\n"))
    with pytest.raises(ValueError, match="dpkg"):
        resolve("amd64", *args)


def test_ambiguous_virtual_provider_is_not_a_unique_dependency():
    args = _inputs(("program", "1", "all", "Depends: shell\n"),
                   ("shellone", "2", "all", "Provides: shell\n"),
                   ("shelltwo", "3", "all", "Provides: shell\n"))
    with pytest.raises(ValueError, match="dpkg"):
        resolve("amd64", *args)


@pytest.mark.parametrize("mutation", ["missing", "duplicate", "name", "version", "arch", "pin", "cpu"])
def test_the_graph_is_bound_to_exactly_the_recorded_cpu_and_installed_bytes(mutation):
    status, rows = _inputs(("sample", "2", "amd64", ""))
    if mutation == "missing":
        rows.clear()
    elif mutation == "duplicate":
        rows.append(rows[0])
    elif mutation == "pin":
        status = status.replace(b"synthetic", b"changed")
    elif mutation != "cpu":
        rows[0][mutation] = "other"
    with pytest.raises(ValueError, match="dpkg"):
        resolve("arm64" if mutation == "cpu" else "amd64", status, rows)


@pytest.mark.parametrize("cpu", ["amd64", "arm64"])
def test_release_graph_in_both_pinned_grader_images(cpu):
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("Set AUTOGRADE_SOURCE_TEST_KITS to the local .55 Practice and .60 review media")
    media = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"])
    raw = (media / "Autograde-Classroom-Review-R10.49.60/review.json").read_bytes()
    assert sha256(raw).hexdigest() == "ed3aa8c95172530357bdd7a692118ed18411ce25b456318a35a5094f16ad6d97"
    rows = json.loads(raw)["graders"][cpu]["debian_packages"]
    # kits.grader pins the outer archive and grader. Give the OCI verifier
    # a read-only in-memory stream to avoid persisting a second image.
    with ZipFile(BytesIO(kits.grader(media, cpu))) as z:
        tar = z.read("python.tar")
    image = SimpleNamespace(is_file=lambda: True, is_symlink=lambda: False,
                            open=lambda _: BytesIO(tar), stat=lambda: SimpleNamespace(st_size=len(tar)))
    manifest, archive = runtime.PINS[cpu]
    _, _, layers = oci._read_oci(image, archive, manifest, cpu)
    files, _ = oci._read_layers(layers)
    graph = resolve(cpu, files[oci.STATUS], rows)
    assert graph["counts"] == dict(packages=105, depends=176, pre_depends=75,
                                   provides=25, alternatives=11, virtual=1, edges=249)
    assert len(graph["excluded"]) == 12
    edges = graph["edges"]
    assert edges[f"{cpu}:debian:base-files"] == [f"{cpu}:debian:mawk"]
    assert f"{cpu}:debian:usr-is-merged" in edges[f"{cpu}:debian:init-system-helpers"]
    assert set(edges) == {f"{cpu}:debian:" + row["name"] for row in rows}
    assert all(set(targets) <= edges.keys() for targets in edges.values())
