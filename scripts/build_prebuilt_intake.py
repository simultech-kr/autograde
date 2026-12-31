"""Publish a small independent intake tool. Issue one AMD64 order only after external signing."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_first_class_intake as initial
from scripts import build_publication_handoff as classroom
from scripts.build_prebuilt_portal import NODE, NPM
from scripts import first_class_receiving
from scripts.institution_receiving.receive import _directory, _file, _write, authorize, destination
from scripts.portal_installer import prebuilt_intake as intake
from scripts.qa_files import _cli_path, _read, _require

RELEASE = intake.RELEASE
NAME = "Web-Intake.pyz"
FOLDER = "Autograde-Ubuntu-Web-Intake-" + RELEASE
WEB = "Autograde-Ubuntu-Web-Review-" + RELEASE
AUDIT = "Autograde-Ubuntu-Web-Audit-" + RELEASE
ORIGINAL = "6b022196a22e474c8e68726a2ccd209ff46c75ba8054bd319bddefbb0dcf2f23"
PINS = {
    "standard": "a70f9b302d75b04d0b7dfa6539f7175345c62aae9dd6733db5092add437a1bc9",
    "google": "2a2778ff400721aa5792dea368870558d8f94d0b1441ae84fcc5f591ebb8d124",
    "audit": "98b236c07b3633829fb6a6dc5840a31e55afd0ccec66c4e0f41869363b670ad1",
}
ERROR = "같은 검토판의 인수 도구, 웹 도구와 설치 원본을 대조하세요."
LOCATION = "원본 및 안내 도구 밖의 새 경로를 지정하세요."


def digest(body):
    return sha256(body).hexdigest()


def read_group(path, names, pin):
    before = _directory(path, names)
    files = {key: _read(path / key, 16 << 20) for key in sorted(names)}
    sums = classroom.shared._sums({k: digest(v) for k, v in files.items() if k != "SHA256SUMS"})
    _require(files["SHA256SUMS"] == sums and digest(sums) == pin and _directory(path, names) == before, ERROR)
    return files


def payload(media, choice):
    _require(choice in intake.CHOICES, ERROR)
    edition = choice.split("-")[0]
    web = read_group(media / WEB / edition, intake.TOOLS["web"], PINS[edition])
    audit = read_group(media / AUDIT, intake.TOOLS["audit"], PINS["audit"])
    return {f"{area}/{key}": raw for area, files in (("web", web), ("audit", audit)) for key, raw in files.items()}


def pack_tools(files, choice, output=None):
    sink = classroom.shared.Fingerprint(output)
    with ZipFile(sink, "w") as archive:
        for name, data in sorted(files.items()):
            classroom.shared._member(archive, name, BytesIO(data), len(data))
    return dict(sink.item(intake.names(choice)[1]), release=RELEASE)


def app(source, raw, profiles):
    # Reuse the original recipient's verifier, file guards and bounded ZIP reader.
    with ZipFile(BytesIO(source)) as archive:
        modules = {k: archive.read(k) for k in ("guided_receive.py", "receipt_io.py", "verifier.py")}
    modules["prebuilt_intake.py"] = _read(ROOT / "scripts/portal_installer/prebuilt_intake.py", 32768)
    config = json.dumps(profiles, sort_keys=True, separators=(",", ":"))
    modules["__main__.py"] = ("from prebuilt_intake import main\n"
                              f"raise SystemExit(main({raw!r}, {config}))\n").encode()
    for key, data in modules.items():
        compile(data, key, "exec", dont_inherit=True)
    return classroom.installer._bundle(modules)


def catalog(media):
    """Reproduce the approved server entries without constructing another server ZIP."""
    _require(RELEASE == initial.FIRST_CLASS and media.resolve(strict=True) == media, ERROR)
    original = initial.contents(media)
    _require(digest(original["SHA256SUMS"]) == ORIGINAL, ERROR)
    initial._compare(media / initial.FOLDER, original)
    approved = initial._orders(original["delivery.json"])
    sources = first_class_receiving.profiles()
    artifacts, profiles = [], {}
    for choice in intake.CHOICES:
        edition = choice.split("-")[0]
        files = payload(media, choice)
        profiles[choice] = dict(members=sources[choice]["members"], tools={k: digest(v) for k, v in files.items()})
        artifacts.extend((approved[edition, "amd64"], pack_tools(files, choice)))
    raw = (json.dumps(dict(artifacts=artifacts, schema="autograde.delivery.v1", production_approved=False),
                      indent=2, sort_keys=True) + "\n").encode()
    _require(digest(raw) == "6cdf5a359eeb8cc13e3030f9a11c6dae392fcaa2713a8ef63e1d27bf40df36ab", ERROR)
    for choice in intake.CHOICES:
        intake.rows(raw, choice)
    return raw, profiles, original


def preflight(original):
    """Adapt only the probe in this new kit. The direct-build release also allows Node 24."""
    _require(digest(original) == "ebdd6ae252eff9a872c3cad6f382ee5cf57044694b4b7d9cf1a05dfb9afaa5bf"
             and (NODE, NPM) == ("v26.15.1", "11.21.3"), ERROR)
    text = original.decode()
    start = text.index("def _node(version):")
    end = text.index("def _docker(", start)
    text = text[:start] + f'def _node(version):\n    return version == "{NODE}"\n\n\n' + text[end:]
    for old, new in (
        ('HOST_ARCH = {"x86_64": "amd64", "aarch64": "arm64"}', 'HOST_ARCH = {"x86_64": "amd64"}'),
        ("x86-64 또는 ARM64 서버를 사용하세요.", "이 웹 도구에는 Ubuntu 24.04 AMD64 서버가 필요합니다."),
        ('"Node.js 정식 버전"', f'"Node.js {NODE[1:]}"'),
        ("Node.js 24.15 이상 24.x 또는 26.x 정식 버전으로 준비하세요.",
         f"설치 계정에서 Linux x64용 Node.js {NODE[1:]}을 선택하세요."),
        (r're.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", npm)', f'npm == "{NPM}"'),
        ("npm --version 출력을 확인하세요.", f"설치 계정에서 npm {NPM}을 선택하세요."),
        ('        add("docker",', '''        add("node_cpu", "Node.js x64", "" if _probe(tools, "node", "-p", "process.arch") == "x64"
            else "Linux x64용 Node.js와 libatomic1을 확인하세요.")
        add("docker",'''),
        ("공급사 지문과 서명을 별도로 검증하고 START.html의 설치 전 점검을 진행하세요.",
         "서명 확인 후 Web-Intake.pyz prepare로 새 폴더에 준비하세요."),
    ):
        _require(text.count(old) == 1, ERROR)
        text = text.replace(old, new)
    compile(text, initial.PROBE, "exec", dont_inherit=True)
    return text.encode()


def handout(media):
    from scripts.portal_installer.prebuilt_intake_guide import render
    raw, profiles, original = catalog(media)
    executable = app(original["Classroom.pyz"], raw, profiles)
    probe = preflight(original[initial.PROBE])
    files = {NAME: executable, initial.PROBE: probe, "delivery.json": raw,
             "START.html": render(digest(executable), digest(probe))}
    files["SHA256SUMS"] = classroom.shared._sums({k: digest(v) for k, v in files.items()})
    return files, profiles


def compare(path, files):
    before = _directory(path, files.keys())
    for name, data in files.items():
        _require(_read(path / name, len(data)) == data, ERROR)
    _require(_directory(path, files.keys()) == before, ERROR)


def publish(media, desk, *, verify):
    _require(desk.resolve() == desk and not media.is_relative_to(desk)
             and (not desk.is_relative_to(media) or desk == media / FOLDER), LOCATION)
    files, _ = handout(media)
    if not verify:
        with destination(desk, media / initial.FOLDER) as stage:
            for name, data in files.items():
                _write(stage / name, data)
            compare(stage, files)
    compare(desk, files)
    return dict(action="verify" if verify else "catalog", release=RELEASE, production_approved=False,
                delivery_sha256=digest(files["delivery.json"]), sha256sums=digest(files["SHA256SUMS"]),
                orders_created=0, bytes=sum(map(len, files.values())))


def issue(media, desk, choice, *, signature, public_key, fingerprint, output):
    """Only public material enters this process. Never sign here or issue unsigned orders."""
    _require(choice in intake.CHOICES and desk.resolve(strict=True) == desk and output.resolve() == output
             and not output.is_relative_to(media) and not output.is_relative_to(desk)
             and not os.path.lexists(output), LOCATION)
    files, profiles = handout(media)
    compare(desk, files)
    raw = files["delivery.json"]
    headers = authorize(raw, _read(signature, 4096), _read(public_key, 4096), fingerprint)
    expected = intake.rows(raw, choice)
    with destination(output, media) as stage:
        for key in intake.shared.HEADER:
            _write(stage / key, headers[key])
        for index, item in enumerate(expected):
            with _file(stage / item["name"]) as target:
                if index == 0:
                    row = classroom.assemble(media, choice.split("-")[0], "amd64", target, release=RELEASE)
                else:
                    row = pack_tools(payload(media, choice), choice, target)
                target.flush()
                os.fsync(target.fileno())
            _require(row == item, ERROR)
        result = intake.receive(raw, profiles, delivery=stage, expect=choice, fingerprint=fingerprint)
        compare(desk, files)
    return dict(result, action="issue", orders_created=1)


def main():
    cli = intake.trust._Parser(prog="build_prebuilt_intake.py", description=__doc__, allow_abbrev=False)
    modes = cli.add_subparsers(dest="action", required=True)
    for action in ("catalog", "verify", "issue"):
        cmd = modes.add_parser(action, allow_abbrev=False)
        for key in ("media", "desk"):
            cmd.add_argument("--" + key, type=_cli_path, required=True, action="append")
        if action == "issue":
            cmd.add_argument("--expect", dest="choice", choices=intake.CHOICES, required=True, action="append")
            for key in ("output", "signature", "public-key"):
                cmd.add_argument("--" + key, type=_cli_path, required=True, action="append")
            cmd.add_argument("--fingerprint", required=True, action="append")
    options = vars(cli.parse_args())
    action = options.pop("action")
    if any(len(v) != 1 for v in options.values()):
        cli.error("duplicate argument")
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.name == "posix" and os.getuid() == os.geteuid() != 0):
        cli.error("use python3.12 -ISB")
    os.umask(0o077)
    args = {k: v[0] for k, v in options.items()}
    try:
        result = issue(**args) if action == "issue" else publish(**args, verify=action == "verify")
    except (OSError, ValueError, RuntimeError, KeyError, BadZipFile) as exc:
        message = str(exc) if type(exc) is ValueError and str(exc) in (
            ERROR, LOCATION, intake.trust._KEY, intake.trust._SIGNATURE, intake.ERROR
        ) else "원본, 승인한 통합 목록의 서명, 읽기 권한과 새 출력 경로를 확인하세요."
        print(json.dumps(dict(ok=False, action=action, message=message), ensure_ascii=False))
        return 1
    print(json.dumps(dict(result, ok=True), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
