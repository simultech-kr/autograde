"""Independently reconcile the six kit reports with the frozen and corrected .50 review archives."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile


INDEX = {
    "R10.49.51": "24ae6ac9a880dfd654c075d8d49da0d75d95f6a3e6fd3f5fd2eb7e9c66fe400e",
    "R10.49.52": "b003104b471fef41c6074349523a494c598c9917babb4c8ecd428ab709f79480",
}


def read(folder, name):
    return json.loads((folder / name).read_bytes())


def digest(data):
    return sha256(data).hexdigest()


def inspection(profile, details):
    """Expected JSON from the shipped inspect command, including an empty difference list."""
    return dict(ok=True, release=profile["release"], edition=profile["edition"], target=profile["target"],
                checked_components=profile["included"] + 3, checked_files=details["checked_files"],
                unexpected=dict(npm=0, python=0, source=0), differences=[],
                server_sha256=profile["files"]["server.tar.gz"]["sha256"],
                generated_next_assets_checked=False, production_approved=False, redistribution_approved=False)


def check_records(original, corrected):
    assert digest(original) == "f05d257f380dda78798ad876fa18cec21ec5c708636c8cdf51c65b813f1a38c3"
    with ZipFile(BytesIO(original)) as before, ZipFile(BytesIO(corrected)) as after:
        names = set(before.namelist())
        assert names == set(after.namelist()) and len(names) == len(after.infolist()) == 618
        board = {row["id"]: row for row in json.loads(after.read("review.json"))["rows"]}
        changed = {n for n in names if before.read(n) != after.read(n)}
        assert changed == {r['path'] for r in board.values()} | {"SHA256SUMS"} and len(board) == 50
        for item in board.values():
            a, b = (json.loads(z.read(item["path"])) for z in (before, after))
            assert a["release"] == "R10.49.49" and {**a, "release": "R10.49.50"} == b
        return names, board


def examine(archive, details, names, board):
    assert len(archive.infolist()) == 10
    listing = archive.read("SHA256SUMS").decode().splitlines()
    assert listing == [digest(archive.read(n)) + "  " + n for n in sorted(archive.namelist()) if n != "SHA256SUMS"]
    profile = json.loads(archive.read("manifest.json"))
    review = json.loads(archive.read("review.json"))
    assert review["profile"] == details["edition"] + "/" + details["target"]
    assert review["release"] == profile["release"] == details["release"] in INDEX
    assert profile["edition"] == details["edition"] and profile["target"] == details["target"]
    assert digest(archive.read("server.tar.gz")) == profile["files"]["server.tar.gz"]["sha256"]
    assert all(r[k] is False for r in (review, profile) for k in ("redistribution_approved", "signed",
              "production_approved", "license_review_complete"))
    assert {row["name"] for row in profile["omitted"]} == {
        "pytest", "iniconfig", "pluggy", "packaging", "pygments", "@emnapi/runtime", "@img/sharp-wasm32"}
    assert sum(row["size"] for row in profile["omitted"]) == details["saved_bytes"] == 5488509
    with ZipFile(BytesIO(archive.read("packages.zip"))) as deps:
        packages = profile["packages"]
        assert len(deps.infolist()) == len(packages) == details["included"] == profile["included"]
        assert not {p["member"] for p in profile["omitted"]}.intersection(deps.namelist())
        for row in packages:
            assert digest(deps.read(row["member"])) == row["sha256"]
    cases = {r["id"] for r in review["rows"]}
    assert len(cases) == len(review["rows"]) == details["review_count"]
    assert set(board) - cases == set(review["outside_profile"])
    links = set()
    for row in review["rows"]:
        old = board[row["id"]]
        prior = row["prior_board"]
        assert prior == {k: old[k] for k in ("notices", "sources", "related")}
        links.update(prior["notices"] + prior["sources"])
        for item in prior["related"]:
            links.update(item["paths"])
        if row["id"] == "component-0261":
            assert row["previous_sha256"] == old["sha256"] != profile["wheel_sha256"] == row["sha256"]
        else:
            assert row["sha256"] == old["sha256"]
    assert links <= names
    return cases, links, profile


def run(opts):
    d = opts.results
    old = opts.original.read_bytes()
    updated = opts.corrected.read_bytes()
    names, board = check_records(old, updated)
    full = read(d, "reproduced.json")
    assert full["checked"] and full == {**read(d, "build.json"), "checked": True}
    release = full["release"]
    index = (opts.kits / "SHA256SUMS").read_bytes()
    assert digest(index) == full["checksums_sha256"] == INDEX[release]
    expected = {name: pin for pin, name in (line.split("  ") for line in index.decode().splitlines())}
    assert set(expected) == set(full["results"]) | {"START.html"}
    picker = read(d, "picker/report.json")
    assert digest((opts.kits / "START.html").read_bytes()) == picker["start_sha256"] == full["start_sha256"]
    assert full["start_sha256"] == expected["START.html"] and picker["network_requests"] == 0
    assert picker["download_matches"] and picker["same_size_corruption_rejected"]
    guide = read(d, "guide/report.json")
    pages = {r["profile"]: r for r in guide["profiles"]}
    assert len(guide["profiles"]) == 6 and guide["external_requests"] == 0
    groups, sources = [], set()
    for name, detail in full["results"].items():
        edition, target = detail["edition"], detail["target"]
        assert detail["release"] == release and name == f"Autograde-Compact-{edition}-{target}.zip"
        with (opts.kits / name).open("rb") as handle:
            pin = file_digest(handle, "sha256").hexdigest()
            page = pages[edition + "/" + target]
            assert pin == page["zip_sha256"] == detail["sha256"] == expected[name]
            handle.seek(0)
            with ZipFile(handle) as kit:
                items, links, profile = examine(kit, detail, names, board)
                assert page["start_sha256"] == digest(kit.read("START.html"))
                assert page["review_rows"] == detail["review_count"]
                groups.append(items)
                sources.update(links)
        expected_report = inspection(profile, detail)
        if target == "macos-arm64":
            result = read(d, "mac.json")[edition]
            assert result["zip_sha256"] == pin and result["tamper_detected"] and result["repeat_install"]
            assert all(result[key] == value for key, value in expected_report.items())
        else:
            vm = read(d, target.split("-")[1] + ".json")
            result = vm["editions"][edition]
            assert vm["ok"] and target == "ubuntu-" + vm["architecture"] and result["ubuntu"] == "24.04"
            assert not vm["install_network"] and not vm["started"]
            assert result["kit_sha256"] == pin and result["native_imports"] and result["npm_packages"] == 66
            assert result["qa_packages"] == result["wasm_fallbacks"] == 0
            assert result["wheel_sha256"] == profile["wheel_sha256"]
            raw = (json.dumps(expected_report, ensure_ascii=False, sort_keys=True) + "\n").encode()
            assert result["inspect_sha256"] == digest(raw)
            if release == "R10.49.52" or "release" in vm:
                assert vm["release"] == result["release"] == release
                assert result["server_sha256"] == profile["files"]["server.tar.gz"]["sha256"]
                assert result["checked_files"] == detail["checked_files"]
                assert result["menu_css_checked"] is True and result["menu_grid"] is (release == "R10.49.52")
                if release == "R10.49.52":
                    assert result["token_sha256"] == "7b3a81610c19d93f963009b3dd98bed9f5bf4987e0660547e7b704f5ea763a69"
        assert result["edition"] == edition
        assert result["ok"] and result["pip_check"]
    assert len(groups) == len(pages) == 6
    missing = set(board) - set.union(*groups)
    assert len(missing) == 7 and all(board[k]["topic"] == "extra" for k in missing)
    return dict(release=full["release"], kits=len(groups), total_open_prior_cases=len(board),
                common_cases=len(set.intersection(*groups)), in_any_compact_kit=len(set.union(*groups)),
                outside_all_kits=sorted(board[k]["title"] for k in missing), reference_paths_checked=len(sources),
                browser_checks=picker["combinations"]+guide["checks"], original_sha256=digest(old),
                corrected_sha256=digest(updated), case_headers_corrected=len(board),
                approved_cases=0, signed=False, production_approved=False, external_services_tested=False)


if __name__ == "__main__":
    parser = ArgumentParser()
    for key in ("original", "corrected", "kits", "results"):
        parser.add_argument("--" + key, type=Path, required=True)
    if not __debug__:
        parser.error("Use Python with assertions enabled.")
    print(json.dumps(run(parser.parse_args()), indent=2, sort_keys=True))
