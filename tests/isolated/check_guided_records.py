"""Cross-check saved intake trials against the reviewed catalog, without running a guest or installer.

Checks internal consistency only. Trial reports are unsigned and cannot grant production approval.
"""
from argparse import ArgumentParser
import ast
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from scripts import build_guided_delivery as kit
from scripts.delivery_signature.verify import _select, _unique
from scripts.qa_files import _cli_path, _read, _require
from scripts.ubuntu_course_preflight import KITS

ERROR = "통합 수령 목록과 시험 기록을 확인하세요."
WIDTHS = [320, 375, 560, 768, 820, 1024, 1366]
THEMES = ["light", "dark"]
# Both reviewed ac34029ae9c2 editions carry the same application wheel.
WHEEL = "ae958379ebfe594d87ae6194d82b80459ba960e81b1d1357ea1856a6675a530f"


def read(path):
    row = json.loads(_read(path, 32768), object_pairs_hook=_unique)
    _require(type(row) is dict and row.get("passed") is True and row.get("production_approved") is False,
             f"{ERROR} {path.parent.name}/{path.name}")
    return row


def match(actual, expected, label):
    # Python dict equality would accept 1 for true and 0 for false.
    _require(json.dumps(actual, sort_keys=True, allow_nan=False) ==
             json.dumps(expected, sort_keys=True, allow_nan=False), f"{ERROR} {label}")


def finished(folder):
    row = read(folder / "verified.json")
    _require("scratch_removed" not in row and
             {p.name for p in folder.iterdir()} == {"verified.json", "summary.json"}, ERROR)
    match(read(folder / "summary.json"), dict(row, scratch_removed=True), folder.name)
    return row


def literal_value(script, name):
    # Read constants without importing pytest, Docker or any VM helper.
    tree = ast.parse(_read(HERE / script, 65536))
    literal, = [node.value for node in tree.body if isinstance(node, ast.Assign) and
                any(isinstance(target, ast.Name) and target.id == name for target in node.targets)]
    return ast.literal_eval(literal)


def rejections(choice, matched):
    names = [f"{ed}-{arch}" for ed, arch in KITS]
    expected = ["wrong_publisher", *("expected_" + key for key in names if key != choice),
                "previous_catalog_signature"]
    for item in ("classroom", "tools"):
        expected.extend([f"changed_{item}_check", f"changed_{item}_prepare", f"missing_{item}", f"linked_{item}"])
    expected.extend(["missing_installation" if matched else "host_cpu_mismatch", "existing_folder", "inside_delivery"])
    if matched:
        expected.extend(["changed_source", "changed_installed_python"])
    return expected


def tests(folder, release):
    row = finished(folder)
    modules, count = row.get("modules"), row.get("tests")
    required = literal_value("check_guided_units.py", "MODULES")
    if release in (kit.BOARD, kit.SEAT):
        required += literal_value("check_guided_units.py", "BOARD_EXTRA")
    if release == kit.SEAT:
        required += literal_value("check_guided_units.py", "SEAT_EXTRA")
    match(modules, required, "tests/modules")
    _require(type(count) is int and count >= 407 and type(modules) is list
             and all(isinstance(name, str) and re.fullmatch(r"[a-z0-9_]+", name) for name in modules)
             and len(modules) == len(set(modules))
             and {"guided_delivery", "guided_handout", "installed_check"} <= set(modules), ERROR)
    match(row, dict(modules=modules, tests=count, skipped=0, failed=0, errors=0,
                    passed=True, production_approved=False), "tests")
    return count


def verify(media, catalog, records, *, release=kit.COURSE):
    manifest = kit.catalog(media, catalog, release=release, check=True)
    profile = kit.resolve(release)
    pins_extra = {kit.COURSE: kit.PINS, kit.BOARD: kit.BOARD_PINS, kit.SEAT: kit.SEAT_PINS}[release]
    wheel, source_count, python_count = WHEEL, 464, 297
    if release == kit.BOARD:
        wheel, source_count, python_count = "3863c3eafa8b53713c76e57f44d248f37695e155f1e3c6e0044c5e1667d44607", 469, 302
    elif release == kit.SEAT:
        wheel, source_count, python_count = "2f6cafd27311a3b2ae331ec415fddb802c41b60ae82fbe12e5fb7f20ac350284", 477, 306
    base = {item["name"]: item for item in kit._base_catalog(media, release)["artifacts"]}
    raw = _read(catalog / "delivery.json", 65536)
    receiver = sha256(_read(catalog / "Receive.pyz", 4 << 20)).hexdigest()
    _require(manifest == sha256(raw).hexdigest(), ERROR)
    tools = kit._tool_name(release)
    tool_sha = _select(raw, tools, "institution")["sha256"]
    guest = sha256(literal_value("check_guided_linux.py", "GUEST").encode()).hexdigest()
    expected = {f"{ed}-{arch}" for ed, arch in KITS}
    linux = {key for key in expected if key.endswith("-amd64")}
    for group, wanted in (("delivery", expected), ("linux", linux)):
        _require({p.name for p in (records / group).iterdir()} == wanted, f"{ERROR} {group}")
    starts = {}
    rejected = 0
    for choice, (edition, arch) in kit.client.PROFILES.items():
        name = kit.classroom.filename(edition, arch, release=release)
        row = _select(raw, name, "institution")
        match(row, base[name], "base ZIP")
        _require(row["release"] == release, ERROR)
        if release == kit.COURSE:
            _require((row["size"], row["sha256"]) == KITS[edition, arch], ERROR)
        names = [part.replace(kit.COURSE, release) for part in kit.client.parts(choice)]
        pins = dict(zip(names, (profile.archives[edition], kit.installer.PINS[arch],
                         profile.installer, profile.operations), strict=True))
        starts[choice] = sha256(kit.guided_handout.render(
            edition, arch, {**pins, **pins_extra}, release=release)).hexdigest()
        package = dict(manifest_sha256=profile.manifests[edition], wheel_sha256=wheel,
                       source_files=source_count, python_files=python_count)
        common = dict(edition=edition, arch=arch, passed=True, release=release, catalog_sha256=manifest,
                      receiver_sha256=receiver, synthetic=True, signed_by_test_key=True, production_approved=False,
                      production_installation=False, service_started=False)
        matched = arch == "arm64"
        denied = rejections(choice, matched)
        match(finished(records / "delivery" / choice), dict(
            **common, host_machine="arm64", host_os="Darwin", checked=True, prepared=True,
            prepared_files=9, classroom_sha256=row["sha256"], tools_sha256=tool_sha, start_sha256=starts[choice],
            installed_verified=matched, installer_prepare=matched, wheel_installed_offline=matched,
            synthetic_installed_files=package if matched else None, rejected=denied), "delivery/" + choice)
        rejected += len(denied)
        if choice in linux:
            report = finished(records / "linux" / choice)
            _require(re.fullmatch(r"3\.12\.[0-9]+", report["python"]) and
                     re.fullmatch(r"1:9\.6p1-3ubuntu[0-9.]+", report["openssh"]), ERROR)
            match(report, dict(
                **common, ubuntu="24.04", openssh=report["openssh"], python=report["python"], guest_sha256=guest,
                host_mounts=False, host_docker_socket=False, network="none", isolated_container_removed=True,
                wheel_installed_offline=True, artifacts={name: row["sha256"], tools: tool_sha}, installed=package,
                restored=True, rejected=["source", "installed_package"]), "linux/" + choice)
            rejected += 2
    _require(set(starts) == expected, ERROR)
    pages = read(records / "pages/summary.json")
    views = (2 + len(starts)) * len(WIDTHS) * len(THEMES)
    _require(re.fullmatch(r"[0-9]+(?:\.[0-9]+){3}", pages["chrome"]), ERROR)
    match(pages, dict(chrome=pages["chrome"], offline=True, copy_and_denial=True, widths=WIDTHS, themes=THEMES,
                      production_approved=False, passed=True, starts=starts, views=views, unexpected_requests=0), "pages")
    return dict(release=release, catalog_sha256=manifest, receiver_sha256=receiver, passed=True,
                delivery=len(starts), linux=len(linux), tests=tests(records / "tests", release), views=views,
                rejected=rejected, scratch_removed=True, production_approved=False)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for arg in ("media", "catalog", "records"):
        parser.add_argument("--" + arg, type=_cli_path, required=True)
    parser.add_argument("--release", choices=kit.assistant.RELEASES, default=kit.COURSE)
    args = parser.parse_args()
    try:
        print(json.dumps(verify(**vars(args)), sort_keys=True, indent=2))
    except (KeyError, OSError, RecursionError, TypeError, ValueError) as exc:
        parser.exit(1, f"시험 기록 확인 중단 · {exc}\n")
