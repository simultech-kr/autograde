"""Build one offline Ubuntu classroom kit from the reviewed portal, runtime and operator kit."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import BadZipFile, ZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_publication_install as installer
from scripts import build_publication_operations as ops
from scripts import build_ubuntu_handoff as shared
from scripts.delivery_signature import verify as trust
from scripts.institution_receiving.receive import _file, _write, authorize, destination
from scripts.portal_installer.publication_handout import render
from scripts.ubuntu_release import PROFILES, resolve
from scripts.qa_files import _cli_path, _read, _require

RELEASE = ops.RELEASE
CATALOG = "Autograde-Ubuntu-Delivery-" + RELEASE
ARCHES, EDITIONS = shared.ARCHES, shared.EDITIONS
KIT = ops.KIT + ".zip"
VERIFICATION_SET = resolve(RELEASE).verification
INSTALLER = resolve(RELEASE).installer
OPERATIONS = resolve(RELEASE).operations


def filename(edition, arch, *, release=RELEASE):
    _require(edition in EDITIONS and arch in ARCHES, "설치판과 대상 장비의 CPU를 확인하세요.")
    return f"Autograde-Classroom-{resolve(release).release}-{edition}-{arch}.zip"


def _inputs(media, profile):
    shared._folder(media)
    kit = _read(media / (profile.kit + ".zip"), 1 << 20)
    _require(sha256(kit).hexdigest() == profile.operations, "같은 판의 검증된 운영 도구 ZIP이 필요합니다.")
    return ops.reviewed(media, release=profile.release), installer.build(release=profile.release), kit


def _assemble(profile, inputs, runtime, edition, arch, target):
    kit_name = profile.kit + ".zip"
    name = filename(edition, arch, release=profile.release)
    servers, installer_bytes, kit = inputs
    server = f"Autograde-Portal-{edition}.zip"
    runtime_name = installer.RUNTIME.format(arch)
    files = {server: servers[edition], installer.NAME: installer_bytes, runtime_name: runtime, kit_name: kit}
    pins = {key: sha256(body).hexdigest() for key, body in files.items()}
    _require(pins[server] == profile.archives[edition] and pins[runtime_name] == installer.PINS[arch]
             and pins[installer.NAME] == profile.installer and pins[kit_name] == profile.operations, "설치판 또는 CPU와 원본 지문이 일치하지 않습니다.")
    guide = render(edition, arch, dict(pins), release=profile.release)
    pins["START.html"] = sha256(guide).hexdigest()
    sink = shared.Fingerprint(target)
    with ZipFile(sink, "w") as archive:
        for key, body in {"START.html": guide, **files, "SHA256SUMS": shared._sums(pins)}.items():
            shared._member(archive, key, BytesIO(body), len(body))
    return dict(sink.item(name), release=profile.release)


def assemble(media, edition, arch, target=None, *, release=RELEASE):
    profile = resolve(release)
    filename(edition, arch, release=release)
    return _assemble(profile, _inputs(media, profile), installer.runtime(media, arch), edition, arch, target)


def manifest(media, *, release=RELEASE):
    """Only one CPU payload in memory. No scratch ZIPs are required for the catalog."""
    profile = resolve(release)
    inputs = _inputs(media, profile)
    rows = []
    for arch in ARCHES:
        runtime = installer.runtime(media, arch)
        for edition in EDITIONS:
            rows.append(_assemble(profile, inputs, runtime, edition, arch, None))
        del runtime
    return (json.dumps(dict(schema="autograde.delivery.v1", production_approved=False,
                            artifacts=rows), indent=2, sort_keys=True) + "\n").encode()


def _new(media, folder, *extra):
    shared._folder(folder.parent)
    _require(not os.path.lexists(folder), "기존 경로는 덮어쓰지 않습니다. 새 폴더를 지정하세요.")
    protected = [media / (prefix + key) for key in PROFILES
                 for prefix in ("Autograde-Portal-Review-", "Autograde-Ubuntu-Delivery-")]
    sources = (media / ("Autograde-Ubuntu-Check-" + shared.VERSION), *protected, *extra)
    _require(not any(parent.samefile(source) for source in sources if source.exists()
                     for parent in folder.parents), "설치 원본과 검증 도구 폴더 밖의 경로를 사용하세요.")


def _approved_files(raw, profile):
    trust._select(raw, filename("standard", "amd64", release=profile.release), "institution")
    files = shared._files(raw)
    _require(sha256(files["SHA256SUMS"]).hexdigest() == profile.verification,
             "검토한 배포 목록 및 독립 검증 도구의 지문을 확인하세요.")
    return files


def catalog(media, output, *, check=False, release=RELEASE):
    profile = resolve(release)
    if not check:
        _new(media, output)
    raw = manifest(media, release=release)
    files = _approved_files(raw, profile)
    if not check:
        with destination(output, media / ("Autograde-Portal-Review-" + release)) as stage:
            for name, data in files.items():
                _write(stage / name, data)
            shared._verify_catalog(stage, files)
    shared._verify_catalog(output, files)
    return sha256(raw).hexdigest()


def _pack(media, catalog_dir, directory, edition, arch, approval, check, release):
    profile = resolve(release)
    name = filename(edition, arch, release=release)
    if not check:
        _new(media, directory, catalog_dir)
    # The reviewed catalog and both verification tools are pinned together.
    # A single order never requires generating the other three archives.
    raw = _read(catalog_dir / "delivery.json", 65536)
    files = _approved_files(raw, profile)
    shared._verify_catalog(catalog_dir, files)
    expected = trust._select(raw, name, "institution")
    headers = {}
    if approval is not None:
        signature, public_key, fingerprint = approval
        headers = authorize(raw, _read(signature, 4096), _read(public_key, 4096), fingerprint)
        del headers["delivery.json"]  # The independent verification kit embeds the catalog.
    if check:
        shared._folder(directory)
        _require({p.name for p in directory.iterdir()} == {name}, "내부 검토용 ZIP 하나만 있는 폴더를 지정하세요.")
        trust._check_content(directory / name, expected)
        return expected
    with destination(directory, catalog_dir) as stage:
        for key, data in headers.items():
            _write(stage / key, data)
        with _file(stage / name) as target:
            actual = assemble(media, edition, arch, target, release=release)
            target.flush()
            os.fsync(target.fileno())
        _require(actual == expected, "설치 원본과 검토한 목록이 일치하지 않습니다.")
        if approval is None:
            trust._check_content(stage / name, expected)
        else:
            _require(trust.verify(raw, stage / "delivery.json.sig", stage / "publisher.pub",
                                  fingerprint, stage / name, "institution") == expected,
                     "배포 서명과 선택한 설치판을 확인하세요.")
        _require({p.name for p in stage.iterdir()} == {name, *headers}, "예상하지 않은 전달 파일이 있습니다.")
        shared._verify_catalog(catalog_dir, files)
    return expected


def pack(media, catalog_dir, directory, edition, arch, *, check=False, release=RELEASE):
    """A local inspection copy, never authorization to distribute."""
    return _pack(media, catalog_dir, directory, edition, arch, None, check, release)


def issue(media, catalog_dir, directory, edition, arch, *, signature, public_key, fingerprint, release=RELEASE):
    return _pack(media, catalog_dir, directory, edition, arch, (signature, public_key, fingerprint), False, release)


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    actions = parser.add_subparsers(dest="action", required=True)
    for action in ("catalog", "pack", "issue"):
        cmd = actions.add_parser(action, allow_abbrev=False)
        cmd.add_argument("--release", choices=PROFILES, default=RELEASE)
        cmd.add_argument("--media", type=_cli_path, required=True)
        cmd.add_argument("--catalog", type=_cli_path, required=True)
        if action != "catalog":
            cmd.add_argument("--edition", choices=EDITIONS, required=True)
            cmd.add_argument("--arch", choices=ARCHES, required=True)
            cmd.add_argument("--directory", type=_cli_path, required=True, help="새 전달 폴더")
        if action == "issue":
            cmd.add_argument("--signature", type=_cli_path, required=True)
            cmd.add_argument("--public-key", type=_cli_path, required=True)
            cmd.add_argument("--fingerprint", required=True)
        else:
            cmd.add_argument("--check", action="store_true")
    args = vars(parser.parse_args())
    action = args.pop("action")
    media, folder = args.pop("media"), args.pop("catalog")
    os.umask(0o077)
    try:
        if action == "catalog":
            print(catalog(media, folder, **args), "delivery.json", sep="  ")
        else:
            row = (issue if action == "issue" else pack)(media, folder, **args)
            print(row["sha256"], row["name"], sep="  ")
            if action == "pack":
                print("서명 확인 전 내부 검토용입니다. 기관에 전달할 때는 issue를 사용하세요.")
    except (OSError, ValueError, BadZipFile, RuntimeError) as exc:
        sys.exit(f"설치판 준비 중단 · {exc}")


if __name__ == "__main__":
    main()
