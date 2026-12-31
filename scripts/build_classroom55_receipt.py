"""Build an independent release-specific receiver or stage one already signed package."""

import json
import os
import re
import sys
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_classroom55 as kits
from scripts import build_portal_intake as prior
from scripts.classroom55.receipt import cli
from scripts.delivery_signature import verify
from scripts.institution_receiving import receive as transfer
from scripts.portal_intake import catalog, intake
from scripts.qa_files import _cli_path, _read, _require

HERE = ROOT / "scripts/classroom55/receipt"
TOOL = f"Autograde-Receipt-{cli.VERSION}.zip"
TERMINAL = "Autograde-Receive.pyz"
PIN = "12f7d09464f604541be1798c880be759a579e402c018f32855d5bc06921e4da8"
INDEXES = {
    55: PIN,
    56: "a3779e8449a491b42484994ef44f29fb26fbf1419332e520ff081aa55cdae75e",
    57: "fdf978c9756c917968194cf939c65e518a13fd0f43323b864f7a55517487fb24",
    58: "75d9e723034c535995d1f8647e8096c6de119c31167024964c7c1719ddfab90b",
    59: "d606d92b3feef15b7210e59f687551b4f3d34b8f2046136809531b66c52195e8",
    60: "982e625b70d2a69b0a49410df8f2da703590cd326891b396f30f4fce95f2d7bd",
    # .61 binds just the six classroom names and ZIP digests produced on demand.
    61: "934aedadfa78561de5c811d7c2a1fee48c4aa7fac7d61ca433f06e4f59187405",
}
CLASS_MANIFESTS = {
    55: cli.PINS["classroom"],
    56: "b8af91229f227c6d1f0c89b8a5bce627efbf1479c0730900f8faf41c1cf490b0",
    57: "caedde275bc4f6bbe9a1ca9fff4ece6e4558b8ccd3726db89668570b02ae5fcf",
    58: "05ff39ef0a42ceb5ee51639c61546a89302887cca50cec337698ad21ad6f10a6",
    59: "781bd426c38872e2a850ad2a82340ca26b1546f86c8d579056e3b155fa764dce",
    60: "8a8e4280ff01e1419f383b004aa4a26c0cd35b24751a884239c21ca72608df52",
    61: "a2d9d0b774f9e415f703efedaa2e5a305c6898f3f6dd168a5f11e00e131ca9aa",
}
TEMPLATES = {
    "cli.py": "ffb17739f6b8e4141698d9b68f96142bb55e7014071b7225d1386a0e87e63a67",
    "VERIFY.html": "81071e548042106b26273f5202bc5c70e328a85d7c3dab0b9c28039a64f55434",
    "README.md": "7b208fa60d0f23a7ceb4016f19fd39e50dedd722188d335b4184b31faec4143b",
}


def pins(release):
    _require(type(release) is int and release in INDEXES, "검토한 수령 도구 판을 선택하세요.")
    return {"classroom": CLASS_MANIFESTS[release], "server": catalog.manifest_pin(release)}


def render(name, release):
    """Version only the reviewed labels and receiver pins, before inserting catalog or script data."""
    selected = pins(release)
    data = kits.checked(HERE / name, TEMPLATES[name], 96 << 10)
    if release == 55:
        return data
    # Do not replace CSS lengths (1.55rem), digests, keys or executable fragments.
    versions = {"54": str(release - 1), "55": str(release)}
    text = re.sub(r"(R10\.49\.|(?<=[>\s\"])\.)(54|55)(?!\d)",
                  lambda m: m[1] + versions[m[2]], data.decode())
    if name == "cli.py":
        for group, value in selected.items():
            text = kits.pages.once(text, cli.PINS[group], value)
    if release == 61 and name == "README.md":
        text += ("\n\n## 백업 복원과 실습실 점검\n\n"
                 "수업 자료를 복원한다면 새 서버에 관리자 계정을 만들거나 기동하기 전에 멈추세요. "
                 "같은 장비·계정 방식의 .61 내부 ZIP과 기존 설정을 준비하고 동봉한 "
                 "`Autograde-Server-Setup-R10.49.61.zip`과 운영 도구는 서로 다른 폴더에 풉니다. "
                 "설치와 복원 절차는 각 폴더의 README.md와 OPERATE.md를 확인하세요.\n\n"
                 "채점기 포함 설치의 START.html에서 첫 수업을 선택하면 좌석 2~60대의 연결 상태를 "
                 "확인할 수 있습니다. 학생에게는 학생용으로 저장한 안내만 전달하세요.\n")
    return text.encode()


def manifests(release=55):
    expected = pins(release)
    version = catalog.version(release)
    catalogs = {
        "classroom": _read(HERE / ("delivery.json" if release == 55 else f"delivery{release}.json"), 16 << 10),
        "server": prior.manifest(release),
    }
    for group, raw in catalogs.items():
        names = {
            cli.choose(group, ed, target)[1].replace(cli.VERSION, version)
            for ed in intake.EDITIONS
            for target in intake.TARGETS
        }
        if group == "server":
            names.add(catalog.update(release))
        _require(kits.digest(raw) == expected[group], "검증 도구의 기준 목록을 다시 확인하세요.")
        verify._select(raw, min(names), "institution")
        rows = json.loads(raw)["artifacts"]
        _require(
            {r["name"] for r in rows} == names
            and all(
                r["audience"] == "institution"
                and r["release"] == version
                and "chunks" in r
                for r in rows
            ),
            "수령 도구의 설치판과 대상 장비가 다릅니다.",
        )
    return catalogs


def source(media, group, name, release=55):
    if group == "classroom":
        return media / f"Autograde-Classroom-{catalog.version(release)}" / name
    return catalog.source(media, name, release)


def stage(media, output, choice, signature, public_key, fingerprint, *, release=55):
    group, name = choice
    raw = manifests(release)[group]
    row = verify._select(raw, name, "institution")
    headers = transfer.authorize(
        raw, verify._read(signature), verify._read(public_key), fingerprint
    )
    original = source(_cli_path(media), group, name, release)
    with transfer.destination(_cli_path(output), original.parent) as folder:
        for entry, data in headers.items():
            transfer._write(folder / entry, data)
        assets = folder / "artifacts"
        assets.mkdir(mode=0o700)
        intake._artifact(original, row, assets / name)
        proof = intake._inspect(raw, folder, fingerprint, row)
        _require(
            proof == kits.digest(headers["delivery.json.sig"]),
            "배포 사본의 서명이 다릅니다.",
        )
    return {
        "release": catalog.version(release),
        "artifact": name,
        "sha256": row["sha256"],
        "signature_verified": True,
        "manifest_sha256": pins(release)[group],
        "production_approved": False,
        "redistribution_approved": False,
    }


def check_catalogs(catalogs, release):
    _require({k: kits.digest(v) for k, v in catalogs.items()} == pins(release),
             "수령 도구와 원본 목록의 판이 다릅니다.")


def terminal(catalogs, release=55):
    check_catalogs(catalogs, release)
    values = {key: b64encode(raw).decode("ascii") for key, raw in catalogs.items()}
    main = (
        "from base64 import b64decode\nfrom receiver import main\n"
        f"raise SystemExit(main({{k:b64decode(v) for k,v in {values!r}.items()}}))\n"
    )
    files = {
        "__main__.py": main.encode("ascii"),
        "verifier.py": _read(prior.kit.SOURCE / "verify.py", 32 << 10),
        "receive.py": _read(
            ROOT / "scripts/institution_receiving/receive.py", 32 << 10
        ),
        "intake.py": prior.render("intake.py", release),
        "receiver.py": render("cli.py", release),
    }
    for filename, body in files.items():
        compile(body, filename, "exec", dont_inherit=True)
    return prior.kit.packages._archive(files)


def screen(catalogs, release=55):
    check_catalogs(catalogs, release)
    html = render("VERIFY.html", release).decode()
    # Keep the earlier receiver byte-for-byte intact. This screen also checks
    # that the separately selected publisher.pub is the key in the signature.
    ssh = kits.checked(
        prior.kit.SOURCE / "sshsig.js",
        "56d962f6aac2213784a22023ecfb5baf51edd592815c68961f6b417653272640",
        16 << 10,
    ).decode()
    ssh = kits.pages.once(
        ssh,
        "expectedFingerprint, namespace) {",
        "expectedFingerprint, namespace, expectedBlob) {",
    )
    bind = "const key = ed25519(keyBlob, 32);"
    ssh = kits.pages.once(
        ssh,
        bind,
        bind + "\n  if (btoa(binary(keyBlob)) !== expectedBlob) fail('publisher');",
    )
    for token, value in {
        "SSH_VERIFY": ssh,
        "NAMESPACE": transfer.NAMESPACE,
        **{
            k.upper() + "_BASE64": b64encode(body).decode("ascii")
            for k, body in catalogs.items()
        },
    }.items():
        html = kits.pages.once(html, f"__{token}__", value)
    for tag in ("style", "script"):
        (body,) = re.findall(f"<{tag}>(.*?)</{tag}>", html, re.DOTALL)
        digest = b64encode(sha256(body.encode()).digest()).decode("ascii")
        html = kits.pages.once(html, f"__{tag.upper()}_SHA256__", digest)
    _require(not re.search(r"__[A-Z0-9_]+__", html), "수령 화면의 자료를 확인하세요.")
    return html.encode()


def supplements(media, release=55):
    # Only the original update helpers and server notices. Never ship a second,
    # similarly named verification page or a receiver using another catalog.
    version = catalog.version(release)
    intake_pin = catalog.SERIES[61].INTAKE_ZIP_PIN if release == 61 else kits.selected(release).intake
    intake_name = f"Autograde-Intake-{version}"
    archive = kits.checked(media / intake_name / (intake_name + ".zip"), intake_pin, 10 << 20)
    with ZipFile(BytesIO(archive)) as z:
        names = prior.operator_files(release)
        if release == 61:
            names[prior.setup_name(release)] = catalog.SERIES[release].SETUP_ZIP_PIN
        for name, pin in names.items():
            _require(kits.digest(z.read(name)) == pin, "갱신 점검 도구가 다릅니다.")
        return {
            name: z.read(name)
            for name in (*names, f"Autograde-Notices-{version}.zip")
        }


def package(media, release=55):
    catalogs = manifests(release)
    version = catalog.version(release)
    if release == 61:
        from scripts import build_classroom61 as classroom
        raw = classroom.delivery_bytes(classroom.inventory(media))
        _require(raw == catalogs["classroom"], "재조립한 설치본이 수령 목록과 다릅니다.")
        listing = "".join(f"{row['sha256']}  {row['name']}\n"
                          for row in json.loads(raw)["artifacts"]).encode("ascii")
        _require(kits.digest(listing) == INDEXES[release], "통합판 파일 지문 목록이 다릅니다.")
    else:
        listing = kits.checked(media / f"Autograde-Classroom-{version}" / "SHA256SUMS", INDEXES[release], 4096)
    pins = {
        name: digest
        for digest, name in (line.split("  ") for line in listing.decode().splitlines())
    }
    for group, raw in catalogs.items():
        for row in json.loads(raw)["artifacts"]:
            name = row["name"]
            if group == "classroom":
                _require(
                    row["sha256"] == pins.get(name), "검토한 통합 ZIP 목록이 다릅니다."
                )
                if release == 61:
                    continue  # Reconstructed above without retaining any large archive on disk.
            intake._artifact(source(media, group, name, release), row)
    files = {
        TERMINAL: terminal(catalogs, release),
        "VERIFY.html": screen(catalogs, release),
        "README.md": render("README.md", release),
        **{f"manifests/{group}/delivery.json": raw for group, raw in catalogs.items()},
        **supplements(media, release),
    }
    files["SHA256SUMS"] = "".join(
        f"{kits.digest(v)}  {n}\n" for n, v in sorted(files.items())
    ).encode()
    files[f"Autograde-Receipt-{version}.zip"] = prior.kit.packages._archive(files)
    return files


def compare(folder, files):
    wanted = set(files)
    for path in list(files):
        wanted.update(str(p) for p in Path(path).parents if p != Path("."))
    _require(
        folder.resolve(strict=True) == folder
        and folder.is_dir()
        and {str(p.relative_to(folder)) for p in folder.rglob("*")} == wanted,
        "검증 도구 폴더의 파일 목록을 확인하세요.",
    )
    for name, raw in files.items():
        _require(
            _read(folder / name, len(raw)) == raw, "검증 도구 파일이 다릅니다. " + name
        )


def prepare(media, output, *, check=False, release=55):
    media, output = _cli_path(media), _cli_path(output)
    version = catalog.version(release)
    assembly_inputs = (f"Autograde-Seats-{version}", "Autograde-Practice-R10.49.55") if release == 61 else ()
    _require(
        not any(
            output.is_relative_to(media / prefix)
            for prefix in (
                f"Autograde-Classroom-{version}",
                f"Autograde-Intake-{version}",
                f"Autograde-Server-{version}",
                f"Autograde-Portal-Update-{version}",
                *assembly_inputs,
            )
        ),
        "수령 도구는 원본 설치·갱신 자료 폴더 밖에 보관하세요.",
    )
    files = package(media, release)
    if check:
        compare(output, files)
    else:
        with transfer.destination(output, HERE) as folder:
            for name, body in files.items():
                path = folder / name
                path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
                transfer._write(path, body)
            compare(folder, files)
    return {
        "release": version,
        "checked": check,
        "artifacts": 13,
        "manifests": pins(release),
        "files": {name: kits.digest(body) for name, body in files.items()},
        "signed": False,
        "production_approved": False,
        "redistribution_approved": False,
    }


class _BuilderParser(ArgumentParser):
    def format_help(self):
        # The pinned .55 receiver supplies the shared flag definitions but its
        # one-version update label does not apply to this multi-version builder.
        return super().format_help().replace(".54에서 .55로 갱신", "직전 설치판에서 --release로 지정한 판으로 갱신")


def main(argv=None):
    parser = _BuilderParser(allow_abbrev=False, description=__doc__)
    actions = parser.add_subparsers(required=True, dest="command")
    for command in ("prepare", "stage"):
        sub = actions.add_parser(command, allow_abbrev=False)
        sub.add_argument("--release", type=int, choices=tuple(INDEXES), action="append",
                         help="검토한 판 번호 (기본 55)")
        for arg in ("media", "output"):
            sub.add_argument("--" + arg, type=_cli_path, action="append", required=True)
        if command == "prepare":
            sub.add_argument("--check", action="store_true")
        else:
            cli.add_choice(sub)
            sub.add_argument(
                "--signature", type=_cli_path, action="append", required=True
            )
            sub.add_argument(
                "--public-key", type=_cli_path, action="append", required=True
            )
    try:
        args = cli.options(parser, parser.parse_args(argv))
        args["release"] = args["release"] or 55
        if "choice" in args:
            group, name = args["choice"]
            args["choice"] = group, name.replace(cli.VERSION, catalog.version(args["release"]))
        action = prepare if args.pop("command") == "prepare" else stage
        report = action(**args)
    except (ValueError, OSError, RuntimeError) as exc:
        reason = (
            str(exc)
            if isinstance(exc, ValueError)
            else "전달 파일, 경로, 권한과 저장 공간을 확인하세요."
        )
        parser.exit(1, f"자료 준비 중단 · {reason}\n")
    print(json.dumps(report, sort_keys=True, ensure_ascii=False))


if __name__ == "__main__":
    os.umask(0o077)
    main()
