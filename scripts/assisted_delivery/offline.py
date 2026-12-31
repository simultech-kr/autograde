"""Read two signed catalogs and stage one complete offline installation. Never run the delivery."""
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import shutil
import stat
import sys
from tarfile import TarError
from zipfile import BadZipFile

if __package__:
    from scripts.build_history_delivery import intake
else:
    import intake


io, trust, need = intake.io, intake.trust, intake.need
TARGETS = {"macos-arm64": "Mac · Apple Silicon", "ubuntu-arm64": "Ubuntu 24.04 · ARM64",
           "ubuntu-amd64": "Ubuntu 24.04 · AMD64"}
LABELS = {"standard": "표준판", "google": "Google 연동판"}
PACKAGE = "Portal-Offline.pyz"
GUIDE = "portal-offline.html"
SIGNATURE = "offline.json.sig"
ADVICE = {
    **intake.ADVICE,
    "host": "일반 계정으로 Python 3.12 전체 패키지와 OpenSSH를 확인하세요. 준비는 Apple Silicon Mac 또는 Ubuntu 24.04에서 실행하세요.",
    "target": "이 장비의 OS·CPU와 신청한 기종이 다릅니다. 대상 장비에서 준비하거나 check로 전달 자료만 확인하세요.",
    "layout": "전달 폴더 바로 아래에 portal과 offline 두 폴더만 있어야 합니다. 도구와 숨김 파일 위치를 확인하세요.",
    "extras": "offline 폴더의 설치판·기종과 파일 3개를 확인하세요. 원래 이름을 유지하세요.",
    "offline_signature": "오프라인 목록 서명과 서버 서명의 공급사가 같아야 합니다. 승인된 원본을 다시 확인하세요.",
    "kit": "오프라인 설치 패키지의 크기나 지문이 다릅니다. 같은 설치판·기종의 파일을 다시 받으세요.",
    "guide": "설치 안내 화면이 원본과 다릅니다. 화면을 열지 말고 해당 판의 원본을 다시 받으세요.",
}


def names(edition, target):
    need(edition in LABELS and target in TARGETS, ADVICE["target"])
    return {f"Portal-Offline-{edition}-{target}.pyz": PACKAGE, f"Guide-{edition}-{target}.html": GUIDE}


def local_target():
    cpu = platform.machine()
    if sys.platform == "linux":
        os_info = platform.freedesktop_os_release()
        if os_info.get("ID") == "ubuntu" and os_info.get("VERSION_ID") == "24.04":
            if cpu in ("x86_64", "aarch64"):
                return "ubuntu-amd64" if cpu == "x86_64" else "ubuntu-arm64"
    if sys.platform == "darwin" and cpu == "arm64":
        return "macos-arm64"
    raise ValueError(ADVICE["host"])


@contextmanager
def phase(code):
    try:
        yield
    except (ValueError, OSError, RuntimeError, EOFError, TarError, BadZipFile) as error:
        raise ValueError(ADVICE[code]) from error


def _snapshot(delivery, edition, target):
    portal, extra = delivery / "portal", delivery / "offline"
    with phase("layout"):
        info = delivery.lstat()
        need(delivery.is_absolute() and delivery.resolve(strict=True) == delivery and stat.S_ISDIR(info.st_mode)
             and set(os.listdir(delivery)) == {"portal", "offline"}, ADVICE["layout"])
    with phase("delivery"):
        required = {intake.server(edition), intake.ARCHIVE, *intake.shared.HEADER}
        need(set(os.listdir(portal)) == required, ADVICE["delivery"])
        first = io._directory(portal, required)
    with phase("extras"):
        required = {SIGNATURE, *names(edition, target)}
        need(set(os.listdir(extra)) == required, ADVICE["extras"])
        second = io._directory(extra, required)
    return trust._stamp(info), first, second


def _copy(path, row, dest):
    if dest is None:
        trust._check_content(path, row)
        return
    with trust._regular(path) as (source, size):
        need(size == row["size"], ADVICE["changed"])
        with io._file(dest) as out:
            shutil.copyfileobj(source, out, 1 << 20)
            out.flush()
            os.fsync(out.fileno())
        trust._check_content(dest, row)


def receive(base, supplement, *, delivery, expect, fingerprint, target=None, output=None):
    """Check can run on a staging computer. Preparation always requires a native match."""
    if output is not None:
        native = local_target()
        need(target in (None, native), ADVICE["target"])
        need(output.is_absolute() and output.resolve() == output and not os.path.lexists(output)
             and output.parent.is_dir() and not output.is_relative_to(delivery)
             and not delivery.is_relative_to(output), ADVICE["location"])
    target = target or local_target()
    mapping = names(expect, target)
    portal, extra = delivery / "portal", delivery / "offline"
    with phase("catalog"):
        intake.rows(base, expect)
        row = trust._select(supplement, "delivery.json", "institution")
        need(row["sha256"] == intake.CATALOG and row["size"] == len(base)
             and row["release"] == intake.RELEASE, ADVICE["catalog"])
        rows = {name: trust._select(supplement, name, "institution") for name in mapping}
        need(all(item["release"] == intake.RELEASE for item in rows.values()), ADVICE["catalog"])
    before = _snapshot(delivery, expect, target)
    with phase("publisher"):
        key = trust._read(portal / "publisher.pub")
        io.authorize(base, trust._read(portal / "delivery.json.sig"), key, fingerprint)
    with phase("offline_signature"):
        io.authorize(supplement, trust._read(extra / SIGNATURE), key, fingerprint)

    with io.destination(output, delivery) as stage:
        # Keep the original four-file receiver intact. Its private output is
        # still inside our transaction until both catalogs have passed.
        nested = stage / "verified" if stage else None
        original = intake.receive(base, delivery=portal, fingerprint=fingerprint, expect=expect,
                                  output=nested, new=stage is not None)
        if stage:
            folder = intake.installer_reader.ROOT
            io._publish(nested / folder, stage / folder)
            nested.rmdir()
        for name, dest in mapping.items():
            with phase("kit" if dest == PACKAGE else "guide"):
                _copy(extra / name, rows[name], stage / dest if stage else None)
        if stage:
            need(set(os.listdir(stage)) == {folder, PACKAGE, GUIDE}, ADVICE["changed"])
        with phase("changed"):
            need(_snapshot(delivery, expect, target) == before, ADVICE["changed"])

    return dict(ok=True, action="prepare" if output else "check", schema="autograde.offline-intake.v1",
                edition=expect, target=target, release=intake.RELEASE, server_files=original["prepared_files"],
                prepared_files=original["prepared_files"] + (2 if output else 0), signature_verified=True,
                offline_signature_verified=True, publisher_fingerprint=fingerprint, manifest_sha256=intake.CATALOG,
                offline_manifest_sha256=sha256(supplement).hexdigest(), artifacts={
                    **original["artifacts"], **{name: row["sha256"] for name, row in rows.items()}},
                installed=False, service_started=False, production_approved=False, redistribution_approved=False)


def main(base, supplement):
    os.umask(0o077)
    parser = trust._Parser(prog="Offline-Intake.pyz", description="기관용 오프라인 신규 설치 자료 인수", allow_abbrev=False)
    subs = parser.add_subparsers(required=True, dest="action")
    for action in ("check", "prepare"):
        cmd = subs.add_parser(action, allow_abbrev=False)
        cmd.add_argument("--delivery", type=Path, required=True, action="append")
        cmd.add_argument("--expect", choices=LABELS, required=True, action="append")
        cmd.add_argument("--target", choices=TARGETS, action="append", help="생략 시 이 장비의 OS와 CPU로 확인")
        cmd.add_argument("--fingerprint", required=True, action="append")
        if action == "prepare":
            cmd.add_argument("--output", type=Path, required=True, action="append")
        cmd.add_argument("--json", action="store_true")
    values = vars(parser.parse_args())
    action, machine = values.pop("action"), values.pop("json")
    if any(v is not None and len(v) != 1 for v in values.values()):
        parser.error("repeated option")
    options = {k: v[0] for k, v in values.items() if v is not None}
    try:
        intake.environment()
        desk = Path(sys.argv[0]).resolve(strict=True).parent
        for name in ("delivery", "output"):
            if name in options:
                path = options[name].resolve()
                need(not path.is_relative_to(desk) and not desk.is_relative_to(path), ADVICE["location"])
        result = receive(base, supplement, **options)
        message = f'{LABELS[result["edition"]]} · {TARGETS[result["target"]]} · 두 목록의 서명과 파일 확인 완료.'
        if action == "prepare":
            message += (f' 새 폴더에 {result["prepared_files"]}개를 준비했습니다. '
                        "Autograde-Institution-Python/START-HERE.md 1~2단계 후 portal-offline.html을 여세요. "
                        "아직 설치하거나 기동하지 않았습니다.")
        else:
            message += " 파일을 준비하려면 대상 장비에서 prepare를 실행하세요."
    except (ValueError, OSError, RuntimeError, EOFError, TarError, BadZipFile) as error:
        fallback = "prepare" if action == "prepare" else "delivery"
        code = next((k for k, msg in ADVICE.items() if str(error) == msg), fallback)
        result = dict(ok=False, action=action, stage=code, message=ADVICE[code], production_approved=False)
        message = result["message"]
    print(json.dumps(result, sort_keys=True, ensure_ascii=False) if machine else message)
    return int(not result["ok"])
