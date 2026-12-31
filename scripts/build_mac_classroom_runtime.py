"""Derive a smaller internal Mac runtime from the reviewed 10.49.2 installer.

No npm, input execution, rewriting Next code, or modification of installed apps.
The normal installer and all original source/notice bytes are retained. Only the
dependency tree can shrink. Recheck the exact selection against the parent
before producing a Finder installer. The archived pairs
can still be verified, but may not be used for new packages.
"""
from __future__ import annotations

import argparse
from contextlib import nullcontext
from dataclasses import dataclass
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
from pathlib import Path
import posixpath
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile, ZipInfo

if __package__:
    from . import mac_trial_compat as compat, mac_trial_notices as notices, mac_trial_runtime as runtime
    from .portal_trial import install
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import mac_trial_compat as compat
        import mac_trial_notices as notices
        import mac_trial_runtime as runtime
        from portal_trial import install
    finally:
        sys.path.pop(0)

RELEASE = "10.49.2"
ORIGINAL = "fd6a0f1c02e6cf3a0e5fbd27bb6e6f06edf47806ffc0ed76184f08fb9e8fd62d"
CLASSROOM = "367a807937955a43fbd6edf621b4e65c104a7e238ae64a7ada17a6dfafb0fc53"
SCOPE_PIN = "2ec0cee8f61f394909c5e234d7342cb4f99a7c3fc0aee40ba64c8504835b0936"


@dataclass(frozen=True)
class ArchivePins:
    original: str
    classroom: str
    scope: str
    entry: str
    notices: str


# Read-only evidence. Bind each entry point and all 546 notice hashes and
# modes to its exact full PYZ. Do not regenerate historical documents from
# the current release's build inputs or execute archived code.
ARCHIVED = {
    "10.49.0": ArchivePins(
        original="0daedece939f2c5efa9c3d8d21e49640181a1fc1fabd3c4779991153f4fb4a55",
        classroom="6946c609204e0aec61a6174f68c536d53c8497a46ece91e3b32605e25a450eb6",
        scope="3b2bb931b1e7390a563f041e4bd9ece535a46fbe8c1d04adfa1462755507796b",
        entry="4f235494299cb2e43db1cc9e055d7deea85234ea4cc537a926fdedd61514bab9",
        notices="1ae28acddbe85616975e9062dc0a3ee8092f286b3325c61dd53ce7a48c75cd16",
    ),
    "10.48.1": ArchivePins(
        original="3381c8882d719750ba0530a61115bd0f43331afc3e3f2b6c6ec854eb5e78bb4e",
        classroom="e45ff6d214c6af33d719aa18117388c2f6b01faf6b5fb6d86db927ef07c512c5",
        scope="49d3d36a60872d98686634b653cf7e8a0d27646ed2af05a4cddfcf99152824f9",
        entry="792df55f343ddd5d202dfa439dd9f69e1ffef9c70b233a43a371bf048f04869e",
        notices="55696e3b53eb33f9721e0a2be2b24feccca9bb3d7ee654ba5160ecdecf399e28",
    ),
    "10.48.0": ArchivePins(
        original="7a6787589e3fd00ba7904b9bbe60a6abb8ac1696c29c3744ff85095d31c8253e",
        classroom="822212d640a6c30feb036f3584afc5c98ce479681178611491fc4cae3261ee55",
        scope="f41dab0a056d6d0ceb696090727dbfb59328f8188189e7b1542a954b2988ef48",
        entry="72b43b70afb026368b60c4e2f58a507077b7cfbfce2f662b5e7d2b8e6591dda6",
        notices="8a41a180816a23db1741c6ae2d429a430526506662e4c1c599a56370830db6e9",
    ),
    "10.47.0": ArchivePins(
        original="5b9acf146050565a3143f12485855d010dfe8ee9263c4f0de656694014422873",
        classroom="5662851159ea0e46c6bf08e3e05437509c5474499e012bdcddbd8ddd31e0a48a",
        scope="58c25a90453b2ab5e3b453fa12f24d19098a377aaf98e023196f7f7d24f49799",
        entry="e515c06052773c11b687ac5eb938b53e4e754911f94cbda88cb6dd53f90f4bd0",
        notices="99118681add039fc5454254dfc717991bab2cc85be25b20b59a2e93499fba4cd",
    ),
    "10.46.1": ArchivePins(
        original="2e7512a8439c95f42b88b93ea724b6bdcf492f68b0b47f0867f1fb266ab027f5",
        classroom="a681d4e8cdfcd0504c0c9c3fe857ae57d57b5e54b65eb1173c2177f1bcfaadeb",
        scope="4cd09902699602e48bf2bfe07a0a9a6ef270c0b818a29ee1c1a5a720df83a56f",
        entry="6bd6a91b3b16ea11bf79cf8599ca5d2e6df982d43bccf937048348c7cb48bb66",
        notices="0023b81cec00bfda6a79db9ab896dfae2f089f8d7f131484947c53325a2fa495",
    ),
}
CLI_TRACE = "54cc33cd9bc66b7da84b4b8645097359bffff68523677f75bae56cde8df56208"
WEB = ".runtime/Autograde-Institution-Python/source/web/"
MODULES = WEB + "node_modules/"
COMPILED = "next/dist/compiled/"
SCOPE = "notices/classroom-runtime.json"
BLOCKED = ("babel-packages", "client-only", "server-only", "unistore", "@next/font/dist/fontkit")
TRIAL = Path(__file__).with_name("portal_trial") / "install.py"


def require(ok, message="수업 실행 파일과 원본 설치 패키지의 구성이 다릅니다."):
    if not ok:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def encoded(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def cli_files():
    # next start also resolves CLI hooks and aliases absent from Next's server traces.
    # Captured with the actual embedded Node on the classroom's seven web routes.
    data = Path(__file__).with_name("next-16.4.6.classroom.json").read_bytes()
    require(digest(data) == CLI_TRACE, "Next.js 시작 파일 근거가 변경됐습니다.")
    return {MODULES + name for name in json.loads(data)["files"]}


def selection(archive, index):
    modules = {name for name in index if name.startswith(MODULES)}
    traced = set()
    manifests = sorted(n for n in index if n.startswith(WEB + ".next/") and n.endswith(".nft.json"))
    require(WEB + ".next/next-server.js.nft.json" in manifests)
    for name in manifests:
        trace = json.loads(archive.read(name))
        require(trace["version"] == 1 and isinstance(trace["files"], list))
        for entry in trace["files"]:
            require(isinstance(entry, str) and entry and "\\" not in entry and not entry.startswith("/"))
            path = posixpath.normpath(posixpath.join(posixpath.dirname(name), entry))
            require(path.startswith(WEB) and path in index, "Next.js 추적 목록에 없는 파일이나 잘못된 경로입니다.")
            if path in modules:
                traced.add(path)
    extra = cli_files()
    require(traced and extra <= modules and traced.isdisjoint(extra))
    chosen = traced | extra
    # Keep complete platform packages (including Sharp's CPU dispatch) and webpack aliases.
    prefixes = tuple(MODULES + s + "/" for s in
                     ("@next/swc-darwin-arm64", "@img", "sharp", "client-only", COMPILED + "webpack"))
    chosen.update(n for n in modules if n.startswith(prefixes) or n.endswith(".wasm"))
    # Node uses ancestor package.json at runtime for type, exports and lookup.
    parents = {n.rsplit("/", 1)[0] for n in chosen}
    for name in tuple(parents):
        while name.startswith(MODULES):
            parents.add(name)
            name = posixpath.dirname(name)
    for name in modules:
        parent, leaf = posixpath.split(name)
        if parent in parents and (leaf == "package.json" or leaf.lower().startswith(("license", "licence", "notice"))):
            chosen.add(name)
    omitted = modules - chosen
    require(omitted and not any(n.endswith((".node", ".dylib", ".wasm")) for n in omitted))
    for folder in BLOCKED:
        prefix = MODULES + COMPILED + folder + "/"
        require(any(n.startswith(prefix) for n in omitted) and not any(n.startswith(prefix) for n in chosen))
    return chosen, omitted, len(manifests), len(traced), len(extra)


def derive(archive, index, *, release=RELEASE):
    chosen, omitted, manifests, traced, extra = selection(archive, index)
    def stats(paths):
        members = {p.removeprefix(MODULES): index[p] for p in paths}
        return dict(files=len(paths), bytes=sum(archive.getinfo(n).file_size for n in paths),
                    tree_sha256=digest(encoded(members)))

    remaining = {n: record for n, record in index.items() if n not in omitted}
    scope = dict(schema="autograde.mac-classroom-runtime.v1", release=release,
                 original_sha256=ORIGINAL if release == RELEASE else ARCHIVED[release].original,
                 cli_sha256=CLI_TRACE, manifest_count=manifests,
                 traced_files=traced, extra_start_files=extra, original=stats(chosen | omitted),
                 runtime=stats(chosen), omitted=stats(omitted), production_approved=False,
                 license_review_complete=False, evaluation_only=True,
                 notices_scope="설치 원본의 전체 고지와 구성 명세를 보존합니다. 실행본의 파일 범위는 별도로 확인하세요.",
                 open_review="원본의 버전 미확인 4건과 고지 검토 5건을 유지합니다. 다른 번들에 포함된 코드는 별도 검토 대상입니다.",
                 omitted_directories=[COMPILED + name for name in BLOCKED],
                 runtime_modules={p.removeprefix(MODULES): index[p][0] for p in chosen})
    require(SCOPE not in index)
    remaining[SCOPE] = [digest(encoded(scope)), False]
    return remaining, scope


def check_installed(root):
    """Read only the pinned receipt and the installed Next dependency tree."""
    root = root.absolute()
    receipt = root / SCOPE
    tree = root / MODULES
    require(receipt.resolve(strict=True) == receipt and receipt.is_file()
            and receipt.stat().st_nlink == 1 and receipt.stat().st_size <= 256 << 10
            and tree.resolve(strict=True) == tree and tree.is_dir())
    raw = receipt.read_bytes()
    scopes = {pins.scope: (release, pins.original) for release, pins in ARCHIVED.items()}
    scopes[SCOPE_PIN] = (RELEASE, ORIGINAL)
    pair = scopes.get(digest(raw))
    require(pair is not None, "검토된 경량 수업용 파일 목록이 필요합니다.")
    scope = json.loads(raw)
    require((scope["release"], scope["original_sha256"]) == pair)
    expected = scope["runtime_modules"]
    seen = set()
    # Reject aliases and unexpected entries before opening them. Walk only
    # application dependencies, never a user's course, downloads or backups.
    stack = [tree]
    while stack:
        for item in stack.pop().iterdir():
            require(not item.is_symlink())
            if item.is_dir():
                stack.append(item)
                continue
            name = item.relative_to(tree).as_posix()
            require(name in expected and item.is_file() and item.stat().st_nlink == 1
                    and item.stat().st_size <= 192 << 20)
            with item.open("rb") as stream:
                require(file_digest(stream, "sha256").hexdigest() == expected[name])
            seen.add(name)
    require(seen == expected.keys())
    return dict(release=scope["release"], dependencies_verified=len(seen),
                evaluation_only=True, production_approved=False, license_review_complete=False)


def _program(index, template=None):
    source = TRIAL.read_bytes() if template is None else template
    require(source.count(install.INDEX.encode()) == 1)
    return source.replace(install.INDEX.encode(), digest(index).encode(), 1)


def _previous_template(parent, entry_pin):
    # Called only after the full archive pin matched. Reconstruct exactly one
    # substitution from the historical program, never from the compact input.
    program = parent.read("__main__.py")
    pin = digest(parent.read("index.json")).encode()
    require(digest(program) == entry_pin and program.count(pin) == 1 and install.INDEX.encode() not in program)
    return program.replace(pin, install.INDEX.encode(), 1)


def _verified(archive, template=None):
    require(archive.getinfo("index.json").file_size <= 6 << 20)
    raw = archive.read("index.json")
    require(archive.getinfo("__main__.py").file_size < 256 << 10 and archive.read("__main__.py") == _program(raw, template))
    index = install.inventory(archive, digest(raw))
    runtime.verify(index)
    install.transfer(archive, index)
    compat.audit_payload(archive, index, install.MINIMUM)
    return index


def parent_plan(original, *, allow_previous=False):
    require(original.is_file() and not original.is_symlink() and original.stat().st_size <= 256 << 20)
    # Pin and read from the same immutable byte string, even if the file is replaced.
    data = original.read_bytes()
    pin = digest(data)
    historical = next((k for k, pins in ARCHIVED.items() if pins.original == pin), None)
    require(pin == ORIGINAL or (allow_previous and historical is not None),
            f"검증된 전체 설치본의 SHA-256과 일치하지 않습니다. 이전 버전({', '.join(ARCHIVED)})은 대조 전용입니다.")
    previous = ARCHIVED.get(historical)
    with ZipFile(BytesIO(data)) as parent:
        template = _previous_template(parent, previous.entry) if previous else TRIAL.read_bytes()
        original_index = _verified(parent, template)
        if previous:
            documents = {k: v for k, v in original_index.items() if k.startswith("notices/") or k == notices.PIN}
            require(digest(encoded(documents)) == previous.notices, "이전 설치본의 고지 목록이 다릅니다.")
        else:
            require(notices.VERSION == RELEASE)
            notices.verify(parent, original_index)
        selected, scope = derive(parent, original_index, release=historical or RELEASE)
        require(selected[SCOPE][0] == (previous.scope if previous else SCOPE_PIN), "검토한 실행 파일 범위와 다릅니다.")
    return data, selected, scope, template


def verify_derived(archive, index, original):
    # Called only after inventory, installer entry point, content and native checks.
    _, expected, scope, _ = parent_plan(original)
    require(index == expected and archive.read(SCOPE) == encoded(scope))
    return scope


def _write(out, name, data):
    item = ZipInfo(name, date_time=(2000, 1, 1, 0, 0, 0))
    item.create_system = 3
    item.external_attr = 0o100600 << 16
    out.writestr(item, data, compress_type=ZIP_DEFLATED, compresslevel=3)


def build(original, target, verify=False):
    require(target.suffix == ".pyz" and target.parent.resolve(strict=True) == target.parent.absolute()
            and not target.is_symlink() and (target.is_file() if verify else not os.path.lexists(target)),
            "새 .pyz 파일을 지정하세요. 기존 실행본 대조에는 --verify를 사용하세요.")
    data, selection_index, scope, template = parent_plan(original, allow_previous=verify)
    expected_sha = CLASSROOM if scope["release"] == RELEASE else ARCHIVED[scope["release"]].classroom
    with (nullcontext() if verify else TemporaryDirectory(dir=target.parent)) as stage:
        artifact = target if verify else Path(stage) / "classroom.pyz"
        if not verify:
            with ZipFile(BytesIO(data)) as parent, ZipFile(artifact, "x") as out:
                for name in sorted(selection_index):
                    _write(out, name, encoded(scope) if name == SCOPE else parent.read(name))
                raw = encoded(selection_index)
                _write(out, "index.json", raw)
                _write(out, "__main__.py", _program(raw, template))
            artifact.chmod(0o600)
        require(artifact.stat().st_size < len(data))
        with artifact.open("rb") as stream:
            sha = file_digest(stream, "sha256").hexdigest()
            require(sha == expected_sha, "검토된 경량 수업용 설치 파일의 SHA-256과 다릅니다.")
            stream.seek(0)
            with ZipFile(stream) as archive:
                require(_verified(archive, template) == selection_index and archive.read(SCOPE) == encoded(scope))
        result = {k: v for k, v in scope.items() if k != "runtime_modules"}
        result.update(sha256=sha, size=artifact.stat().st_size, original_size=len(data))
        if not verify:
            os.link(artifact, target)
        return result


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--original", type=Path, help="검증된 전체 설치 PYZ")
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=Path)
    mode.add_argument("--verify", type=Path)
    mode.add_argument("--check-installed", type=Path, help="설치 폴더의 웹 의존성만 대조")
    args = cli.parse_args()
    if bool(args.original) == bool(args.check_installed):
        cli.error("생성과 원본 대조에만 --original을 지정하세요.")
    os.umask(0o077)
    try:
        result = (check_installed(args.check_installed) if args.check_installed else
                  build(args.original, args.output or args.verify, bool(args.verify)))
    except (KeyError, OSError, ValueError, BadZipFile, RuntimeError, install.InstallationError) as exc:
        cli.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
