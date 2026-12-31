"""Bind the reviewed classroom ZIP and its support tools to one evaluation signature."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from zipfile import BadZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_publication_handoff as classroom
from scripts import build_publication_install as installer
from scripts import build_course_install_assist as assistant
from scripts.institution_receiving import receive as io
from scripts.portal_installer import guided_handout, guided_receive as client
from scripts.qa_files import _cli_path, _read, _require
from scripts.ubuntu_release import BOARD, COURSE, FIRST_CLASS, SEAT, resolve

PROFILE = resolve(COURSE)
CATALOG = f"Autograde-Ubuntu-Intake-{COURSE}"
ERROR = "독립 검증 도구와 검토한 통합 수령 목록이 다릅니다. 같은 판의 자료를 사용하세요."
# These are the exact components independently tested against the two editions.
PINS = {
    "Autograde-Install-Assist.pyz": "f0f3e553e809f5debf175190a5fd1e1f04546b8414f9eb97f7ef54d775bffb39",
    "ubuntu_course_preflight.py": "9ee6f61d6ed760702ae86d50d9a4be6023174b70cdb87dd1ea54f0efda23f9ed",
    "Autograde-Installation-Info.py": "d6f00c2f2094e0bc2e49f7180e469b54ba78dcbe33c21d339ed14cd5e2100131",
}
CATALOG_PIN = "2a7aa906ae403717483f263a55ab4efd176ecb918067f785db326bbf6fe1c4a7"


BOARD_PINS = {
    "Autograde-Install-Assist.pyz": "5e66f213906782fd3195999fdfeb66d3eb3bab4f01ff76e15a2e0fce2a1d22a8",
    "ubuntu_course_preflight.py": "3ad430a2b07b57dadf65bb891513c5eaa234ac31bda8aad7bc486a1f52cbb3b5",
    "Autograde-Installation-Info.py": "521d7fc597b8e5e885878ebf866042202c6606d70804d00d2509c3052c19677a",
}
BOARD_CATALOG_PIN = "aa30ab58ee68ec66d0a4535b736be2b4ea4f8b02f203f8ade2990be6b041d3d8"

SEAT_PINS = {
    "Autograde-Install-Assist.pyz": "6838277f0f5a740edf1772c09bb341e0a1572ad358ea0cb2f26b796626579209",
    "ubuntu_course_preflight.py": "53d95b22ed195e3e8a66f908b93912c092dac7c41e9bb7f6fd25d735154730a8",
    "Autograde-Installation-Info.py": "4298b7acf732823a436f472e9685419df5bb8dea4ec4facc052b75a896c305d6",
}
SEAT_CATALOG_PIN = "78585269390fead1eedfb9d0991b1ee2598e33fc7554917f06216d794445d39a"


def _profile(release):
    _require(release in assistant.RELEASES, ERROR)
    return resolve(release)


def _tool_name(release):
    return f"Autograde-Tools-{_profile(release).release}.zip"


def _archives(release):
    return {key: classroom.filename(ed, cpu, release=release)
            for key, (ed, cpu) in client.PROFILES.items()}


def _base_catalog(media, release):
    # Only the approved independent catalog may supply the four size and digest pairs.
    profile = _profile(release)
    old = media / profile.catalog
    raw = _read(old / "delivery.json", 65536)
    classroom.shared._verify_catalog(old, classroom._approved_files(raw, profile))
    data = json.loads(raw)
    _require({row["name"] for row in data["artifacts"]} == set(_archives(release).values())
             and all(row["release"] == release and row["audience"] == "institution"
                     and "chunks" in row for row in data["artifacts"]), ERROR)
    return data


def _specialize(source, marker, lines):
    """Replace a single complete allowlist, never extend an older verifier's trust."""
    _require(source.count(marker) == 1, ERROR)
    before, rest = source.split(marker)
    _, after = rest.split("\n}", 1)
    return before + marker + "".join(lines) + "}" + after


def identity(*, release=COURSE):
    """The external checker accepts only this installation's reviewed edition digests."""
    # First-class media can be identified before its guided intake kit is issued.
    profile = resolve(release) if release == FIRST_CLASS else _profile(release)
    name = "Autograde-Installation-Info.py"
    original = _read(ROOT / "src/autograde/operations_identity.py", 32768)
    _require(sha256(original).hexdigest() == PINS[name], ERROR)
    if release == COURSE:
        return original
    text = _specialize(original.decode(), "_REVIEWED = {\n",
                       [f'    "{pin}": ("{release}", "{ed}"),\n' for ed, pin in profile.manifests.items()])
    lookup = "    release, edition = _REVIEWED.get(digest, (None, None))"
    _require(text.count(lookup) == 1, ERROR)
    text = text.replace(lookup, lookup + "\n    if release is None:\n"
                        '        return dict(state="unavailable", fingerprint=None, release=None, edition=None)')
    compile(text, name, "exec", dont_inherit=True)
    return text.encode()


def preflight(media, *, release=COURSE):
    """Render the offline host check with just the selected release's four outer ZIPs."""
    _profile(release)
    name = "ubuntu_course_preflight.py"
    original = _read(ROOT / "scripts" / name, 32768)
    _require(sha256(original).hexdigest() == PINS[name], ERROR)
    if release == COURSE:
        return original
    by_name = {row["name"]: row for row in _base_catalog(media, release)["artifacts"]}
    lines = []
    for key, name_on_disk in _archives(release).items():
        edition, arch = client.PROFILES[key]
        row = by_name[name_on_disk]
        lines.append(f'    ("{edition}", "{arch}"): ({row["size"]}, "{row["sha256"]}"),\n')
    text = _specialize(original.decode(), "KITS = {\n", lines)
    _require(text.count(COURSE) == 2, ERROR)
    text = text.replace(COURSE, release)
    compile(text, name, "exec", dont_inherit=True)
    return text.encode()


def _tools(media, *, release=COURSE):
    profile = _profile(release)
    pins = {COURSE: PINS, BOARD: BOARD_PINS, SEAT: SEAT_PINS}[release]
    kit = {
        assistant.NAME: assistant.build(media, release=release),
        "ubuntu_course_preflight.py": preflight(media, release=release),
        "Autograde-Installation-Info.py": identity(release=release),
    }
    _require(set(client.ADDONS) == set(pins) and {k: sha256(v).hexdigest() for k, v in kit.items()} == pins, ERROR)
    profiles = {}
    for choice, (edition, arch) in client.PROFILES.items():
        parts = [name.replace(COURSE, release) for name in client.parts(choice)]
        members = dict(zip(parts, (profile.archives[edition], installer.PINS[arch],
                                   profile.installer, profile.operations), strict=True))
        members.update(pins)
        guide = guided_handout.render(edition, arch, members, release=release)
        kit[f"START-{choice}.html"] = guide
        members["START.html"] = sha256(guide).hexdigest()
        profiles[choice] = dict(manifest_digest=profile.manifests[edition], members=members)
    return installer._bundle(kit), profiles


def _manifest(media, tools, *, release=COURSE):
    # Reuse the signed-input rows without staging four additional classroom ZIPs.
    data = _base_catalog(media, release)
    digest = classroom.shared.Fingerprint()
    digest.write(tools)
    name = _tool_name(release)
    data["artifacts"].append(dict(digest.item(name), release=release))
    raw = (json.dumps(data, indent=2, sort_keys=True) + "\n").encode()
    classroom.trust._select(raw, name, "institution")
    return raw


def _app(raw, profiles, *, release=COURSE):
    _profile(release)
    files = {
        "verifier.py": "scripts/delivery_signature/verify.py",
        "receipt_io.py": "scripts/institution_receiving/receive.py",
        "guided_receive.py": "scripts/portal_installer/guided_receive.py",
        "installed_check.py": "scripts/portal_installer/installed_check.py",
    }
    modules = {key: _read(ROOT / path, 65536) for key, path in files.items()}
    modules["operations_identity.py"] = identity(release=release)
    # Freeze exactly one revision into the independent receiver, never a choice at runtime.
    if release != COURSE:
        source = modules["guided_receive.py"]
        _require(source.count(COURSE.encode()) == 1 and
                 sha256(source).hexdigest() == "efd712199dd7a356aba7c16b121b90b987cd4f3a354e847d151918451d97e9e1", ERROR)
        modules["guided_receive.py"] = source.replace(COURSE.encode(), release.encode())
    modules["__main__.py"] = ("from guided_receive import main\n"
                              f"raise SystemExit(main({raw!r}, {profiles!r}))\n").encode()
    for filename, body in modules.items():
        compile(body, filename, "exec", dont_inherit=True)
    return installer._bundle(modules)


def _page(raw, app, *, release=COURSE):
    source = _read(ROOT / "scripts/portal_installer/guided_receive.html", 32768).decode()
    files = {row["name"]: row for row in json.loads(raw)["artifacts"]}
    options = {key: dict(name=name, size=files[name]["size"]) for key, name in _archives(release).items()}
    for key, value in (("RELEASE", release), ("OPTIONS", json.dumps(options, sort_keys=True)),
                       ("TOOL", _tool_name(release)), ("APP", sha256(app).hexdigest()),
                       ("CATALOG", sha256(raw).hexdigest())):
        _require(source.count("@@" + key + "@@") == 1, ERROR)
        source = source.replace("@@" + key + "@@", value)
    for tag in ("style", "script"):
        value = source.split(f"<{tag}>")[1].split(f"</{tag}>")[0]
        pin = b64encode(sha256(value.encode()).digest()).decode()
        source = source.replace("@@" + tag.upper() + "@@", pin)
    _require("@@" not in source, ERROR)
    return source.encode()


def _files(media, *, release=COURSE):
    classroom.shared._folder(media)
    tools, profiles = _tools(media, release=release)
    raw = _manifest(media, tools, release=release)
    app = _app(raw, profiles, release=release)
    files = {"delivery.json": raw, "Receive.pyz": app, "RECEIVE.html": _page(raw, app, release=release)}
    files["SHA256SUMS"] = classroom.shared._sums({k: sha256(v).hexdigest() for k, v in files.items()})
    return files, tools


def _verify(folder, files):
    before = io._directory(folder, set(files))
    _require(all(_read(folder / key, len(value)) == value for key, value in files.items())
             and before == io._directory(folder, set(files)), ERROR)


def _reviewed(media, *, release=COURSE):
    files, tools = _files(media, release=release)
    pin = {COURSE: CATALOG_PIN, BOARD: BOARD_CATALOG_PIN, SEAT: SEAT_CATALOG_PIN}[release]
    _require(sha256(files["SHA256SUMS"]).hexdigest() == pin, ERROR)
    return files, tools


def catalog(media, folder, *, check=False, release=COURSE):
    profile = _profile(release)
    files, _ = _reviewed(media, release=release)
    if not check:
        classroom._new(media, folder, *assistant._protected(media))
        with io.destination(folder, media / profile.catalog) as stage:
            for name, data in files.items():
                io._write(stage / name, data)
            _verify(stage, files)
    _verify(folder, files)
    return sha256(files["delivery.json"]).hexdigest()


def issue(media, catalog_dir, directory, edition, arch, signature, public_key, fingerprint, *, release=COURSE):
    """Produce a single signed order. This command cannot generate or use a private key."""
    tool_name = _tool_name(release)
    name = classroom.filename(edition, arch, release=release)
    classroom._new(media, directory, catalog_dir, *assistant._protected(media))
    files, tools = _reviewed(media, release=release)
    _verify(catalog_dir, files)
    raw = files["delivery.json"]
    headers = io.authorize(raw, _read(signature, 4096), _read(public_key, 4096), fingerprint)
    del headers["delivery.json"]
    expected = classroom.trust._select(raw, name, "institution")
    with io.destination(directory, catalog_dir) as stage:
        for key, body in {**headers, tool_name: tools}.items():
            io._write(stage / key, body)
        with io._file(stage / name) as out:
            actual = classroom.assemble(media, edition, arch, out, release=release)
            out.flush()
            os.fsync(out.fileno())
        _require(actual == expected, ERROR)
        for item in (name, tool_name):
            classroom.trust._check_content(stage / item, classroom.trust._select(raw, item, "institution"))
        _verify(catalog_dir, files)
        io._directory(stage, {name, tool_name, *headers})
        _require(all(_read(stage / k, 4096) == data for k, data in headers.items()), ERROR)
    return expected


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    actions = cli.add_subparsers(dest="action", required=True)
    for name in ("catalog", "issue"):
        cmd = actions.add_parser(name, aliases=["pack"] if name == "issue" else [], allow_abbrev=False)
        cmd.add_argument("--release", action="append", choices=assistant.RELEASES)
        cmd.add_argument("--media", type=_cli_path, required=True)
        cmd.add_argument("--catalog", type=_cli_path, required=True)
        if name == "catalog":
            cmd.add_argument("--check", action="store_true")
        else:
            cmd.add_argument("--edition", choices=classroom.EDITIONS, required=True)
            cmd.add_argument("--arch", choices=classroom.ARCHES, required=True)
            for flag in ("directory", "signature", "public-key"):
                cmd.add_argument("--" + flag, required=True, type=_cli_path)
            cmd.add_argument("--fingerprint", required=True)
    args = vars(cli.parse_args())
    action = args.pop("action")
    selected = args.pop("release")
    if selected and len(selected) != 1:
        cli.error("--release는 한 번만 지정하세요.")
    args["release"] = selected[0] if selected else COURSE
    media, folder = args.pop("media"), args.pop("catalog")
    os.umask(0o077)
    try:
        if action == "catalog":
            print(catalog(media, folder, **args), "delivery.json", sep="  ")
        else:
            print(issue(media, folder, **args)["name"], _tool_name(args["release"]))
    except (OSError, ValueError, BadZipFile, RuntimeError) as exc:
        cli.exit(1, f"기관 전달 준비 중단 · {exc}\n")
