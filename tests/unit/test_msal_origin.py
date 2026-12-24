"""Exact install-time copy evidence for the two reviewed MSAL platform builds."""
import importlib.util
from pathlib import Path

import pytest


SPEC = importlib.util.spec_from_file_location(
    "msal_origin", Path(__file__).resolve().parents[2] / "scripts/ide/verify_npm_origins.py")
origin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(origin)

SOURCE = dict(owner="@azure/msal-node-runtime@0.20.1", source_path="package.json",
              source_sha256="5243fddc42fb76254834d372dfd57e2e666f999aefb8d9d12392319ddce67df6")
RECIPE = "46d3374257603d26e29d49a7109897ea20faf9e000dca32da2ce0ef628f49cd8"
NODE = "dist/msal-node-runtime.node"
LINUX = "dist/linux/x64/msal-node-runtime.node"
MAC = "dist/macos/arm64/msal-node-runtime.node"


@pytest.fixture
def tarball():
    return {
        "copyBinaries.js": RECIPE,
        LINUX: "1e2348eaf27fad5bd600a2c6167b1fd07820492e8fdb4ca90934b973dbc9ae50",
        MAC: "417682aa85c5a14767c4aa8fbd3d5e4429359d4132986aead70f831056dc52e3",
        "dist/linux/x64/libmsalruntime.so": "80e1bb2399e22b827a1e878e59dfd30e8f389085dbdc2f070d1216b830c369ae",
        "dist/macos/arm64/libmsalruntime.dylib": "199205f181f827fb48db5ae7daf451623082a6f8e0a559fa9a538eb31d228a39",
    }


@pytest.mark.parametrize("platform,node,library", [
    ("macos-native", MAC, "dist/macos/arm64/libmsalruntime.dylib"),
    ("linux-native", LINUX, "dist/linux/x64/libmsalruntime.so"),
])
def test_only_two_exact_install_copies_link_to_source(tarball, platform, node, library):
    pairs = {NODE: node, "dist/" + Path(library).name: library}
    installed = {"copyBinaries.js": RECIPE, **{dst: tarball[src] for dst, src in pairs.items()}}
    report = origin.compare(installed, tarball, source=SOURCE, platform=platform)
    assert report["matched"] == 3 and report["differences"] == []
    assert "recipe_path" not in report["files"]["copyBinaries.js"]
    for dst, src in pairs.items():
        assert report["files"][dst] == dict(sha256=tarball[src], source_sha256=tarball[src],
                                            state="matched", source_path=src,
                                            recipe_path="copyBinaries.js", recipe_sha256=RECIPE)


def test_wrong_platform_bytes_and_unlisted_paths_are_differences(tarball):
    installed = {"copyBinaries.js": RECIPE, NODE: tarball[MAC], "dist/extra.node": tarball[LINUX]}
    report = origin.compare(installed, tarball, source=SOURCE, platform="linux-native")
    assert report["changed"] == report["missing"] == 1
    assert report["files"][NODE]["state"] == "changed"
    assert report["files"][NODE]["source_sha256"] == tarball[LINUX]
    assert report["files"]["dist/extra.node"]["state"] == "missing"


@pytest.mark.parametrize("override", [
    {"owner": "@azure/msal-node-runtime@0.20.2"},
    {"source_sha256": "f" * 64},
    {"source_path": "sub/package.json"},
])
def test_no_copy_inference_for_other_sources(tarball, override):
    installed = {"copyBinaries.js": RECIPE, NODE: tarball[LINUX]}
    assert origin.compare(installed, tarball, source=SOURCE | override, platform="linux-native")["missing"] == 1


@pytest.mark.parametrize("tampered", ["recipe", "installed_recipe", "binary", "missing"])
def test_unverified_recipe_or_binary_cannot_explain_copy(tarball, tampered):
    installed = {"copyBinaries.js": RECIPE, NODE: tarball[LINUX]}
    if tampered == "recipe":
        tarball["copyBinaries.js"] = installed["copyBinaries.js"] = "0" * 64
    elif tampered == "installed_recipe":
        installed["copyBinaries.js"] = "0" * 64
    elif tampered == "binary":
        tarball[LINUX] = installed[NODE] = "0" * 64
    else:
        del tarball[LINUX]
    report = origin.compare(installed, tarball, source=SOURCE, platform="linux-native")
    assert report["files"][NODE]["state"] == "missing"
    assert "recipe_sha256" not in report["files"][NODE]
