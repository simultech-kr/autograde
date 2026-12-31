"""Reproduce a reviewed internal classroom trial without publishing or signing it."""
from argparse import ArgumentParser
from dataclasses import dataclass
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import ModuleType
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_compact_portal as compact, build_server_delivery as server
from scripts import build_portal_components as review, build_portal_intake as intake
from scripts.build_cohort_receiving import _read
from scripts.build_operations_update import UPDATES, _cli_path
from scripts.build_web_maintenance import replace_once
from scripts.institution_packages import digest, require
from scripts.institution_receiving import receive
from scripts.portal_components import evidence
from scripts.portal_intake import catalog
from scripts.portal_update import (
    account_release, board_release, field_release, fit_release as spec, refresh_release, session_release, start_release,
)

NUMBER = 54
GUIDE = ROOT / "docs/guide/first-class.html"
GUIDE_PIN = "595b7f0a4b8d538dd56a9b2a1a7667c7688aee642eec9bea7f18d237e7cbaaf5"
REVIEW_PIN = "a11937b9b50400ae8c839ea47562baab0c106d25739db5e507c2fb26ada17a32"
INTAKE_PIN = "11412a00a9093e6a76d43811582a5ecb3c03250bd646b0085424e3ebf88dbc9a"


@dataclass(frozen=True)
class Trial:
    release: ModuleType
    guide: str
    review: str
    intake: str


TRIALS = {
    54: Trial(spec, GUIDE_PIN, REVIEW_PIN, INTAKE_PIN),
    55: Trial(account_release,
              "32a2ff5f5c49fbcf3c6a1cf6f72bad5cc7fe97e9359214025154363c121e25ae",
              "4d28e90def770fff21bc1e9685d8ee27260170ff2bbd5e1561c2334c49cbb3c4",
              "dec6ee6112190881d03868addbebe0f346fee91ed55ae6109923b59bd4a88850"),
    56: Trial(start_release,
              "72e20a1bc0d01c3d445cf13355f017bc8f54cebee649bcee85d683ad05e7e249",
              "e6428f0004a388e6a753c6abe8a240537193d30cdd17851ace27f13438b8467e",
              "43c5a7455c48c473e5bb7592ad10eebf3e833e30b58d8135b789dd139d823bae"),
    57: Trial(session_release,
              "1c899fa7e054a9216480d7cceecfd3337b33253449a729235bb9b7671da156bf",
              "4ead69852f8303257637809321d883c1cdc5612bb876a65e1bf6139f53d77600",
              "05cd5f6fc897095b299abdcd190a60052a24a33aab83fb242733f91cc5b08ce9"),
    58: Trial(board_release,
              "742e8766e4f9ed3a9a4226a2ec917e3a411af9e9a5488a6ae0254b8369a7a7fc",
              "7e60a8ae001a8074ae3dc1f9ad17ffe1ca89d4be70c5e0f9447d2d4fbdbca98b",
              "b9f4f583ac84c8d8ae29c2f516eff1b31c8eced2d55bdb4fb724255bb3d5e839"),
    59: Trial(refresh_release,
              "4bf52c643c8de8ea8c9803f6bae3e26aedec4f914e55979a5e24d77eff4e0de1",
              "e23d512ee58d7dfcbc7f264033ca26cd4fc09d8fccd0c334974ec31ce1f7dc6c",
              "f821de2a2b14d7290be9fb7f2aafa5e662038d33f49c737f402711c0873e7dc9"),
    60: Trial(field_release,
              "c01285f0ac69ff72f152300670003d37a2e6c60b208007828127c8ba925e5110",
              "8fe1e33d5ad22db74415bee50777d74984fff869cbcfd37412bfba73c5eb79ab",
              "9b00cfc4872f4fbbe00d4b856fa3a9ebb9eba9b1a3ecf1bf58786075f76470c9"),
}


def selected(number):
    require(type(number) is int and number in TRIALS and TRIALS[number].release.VERSION == f"R10.49.{number}",
            "검토가 끝난 평가판 번호를 선택하세요.")
    return TRIALS[number]


def folder(root, kind, number=NUMBER):
    return root / f"Autograde-{kind}-{selected(number).release.VERSION}"


def verified(path, pin, limit):
    raw = _read(path, limit)
    require(digest(raw) == pin, f"{path.name} 지문을 확인하세요.")
    return raw


def _account_guide(original):
    """Replace only the reviewed role instructions. Keep the .54 scripts, CSS and student guide intact."""
    page = replace_once(original.decode(), 'id="release">R10.49.54</span>', 'id="release">R10.49.55</span>')
    tasks = {
        "담당 분반 확인": (
            "로그인과 분반 확인",
            "교수자 계정으로 로그인하세요. 인증 앱을 등록했다면 앱 코드 또는 복구 코드도 입력하세요. "
            "상단 <strong>담당 수업 → 수업 열기</strong>를 누르세요. 왼쪽 메뉴는 좁은 창에서 상단 "
            "<strong>수업 메뉴</strong>로 열립니다. ‘다른 수업’은 그 기능을 쓸 수 있는 분반으로 연결됩니다."),
        "설치 유형 선택": (
            "설치 유형 선택",
            "새 장비는 서버 OS와 CPU에 맞는 설치본을 고르세요. <strong>R10.49.54에서 갱신</strong>할 때는 "
            "같은 판의 R10.49.55 갱신 ZIP을 사용하세요. 접수를 중단하고 백업과 복귀 절차를 확인하세요. "
            "기존 수업 경로에 새로 설치하지 마세요."),
        "운영 시작": (
            "관리자 첫 로그인",
            "신규 설치 안내에 따라 관리자 계정을 만들고 서비스와 프록시를 확인하세요. "
            "처음에는 인증 코드 칸을 비워 두세요. <strong>인증 앱 등록 시작</strong>을 누르고 앱에 설정 키를 "
            "입력하세요. 6자리 코드로 등록을 마친 뒤 일회용 복구 코드를 따로 보관하세요."),
        "수업과 권한 배정": (
            "수업과 권한 배정",
            "<strong>교과목·분반 관리 → 교과목·분반 등록</strong>에서 첫 수업을 만드세요. "
            "<strong>계정·포털 → 교수자 계정 관리</strong>에서 교수자를 등록하고 <strong>담당 분반 추가</strong>를 "
            "선택하세요. <strong>관리 이력</strong>에서 담당 분반으로 조회해 배정과 회수 기록을 확인하세요."),
    }
    for title, (replacement, text) in tasks.items():
        start = page.index(f"<li><h3>{title}</h3>")
        end = page.index("</li>", start) + len("</li>")
        page = replace_once(page, page[start:end], f"<li><h3>{replacement}</h3><p>{text}</p></li>")
    return page.encode()


def guide_bytes(number=NUMBER):
    trial = selected(number)
    if number >= 56:
        return verified(GUIDE.with_name(f"first-class-{number}.html"), trial.guide, 64 << 10)
    source = verified(GUIDE, GUIDE_PIN, 64 << 10)
    data = _account_guide(source) if number == 55 else source
    require(digest(data) == trial.guide, "평가판의 첫 수업 안내 지문이 다릅니다.")
    return data


def recover(update, target, *, number=NUMBER):
    """Use only two known server members, after checking the entire update."""
    spec = selected(number).release
    require(update.name == spec.UPDATE, "원래 갱신 ZIP 파일명을 사용하세요.")
    raw = verified(update, spec.DELIVERIES[spec.UPDATE], 24 << 20)
    with ZipFile(BytesIO(raw)) as z:
        for ed, pin in spec.ARCHIVES.items():
            data = z.read(f"server/{ed}.tar.gz")
            require(digest(data) == pin, "갱신 ZIP의 서버 원본이 다릅니다.")
            receive._write(target / f"Autograde-Operations-{ed}-trial.tar.gz", data)


def check(root, *, number=NUMBER):
    """A partial, mixed-version or modified set must never be labelled ready."""
    trial = selected(number)
    spec = trial.release
    require(root.resolve(strict=True) == root, "실제 평가판 폴더를 지정하세요.")
    servers = folder(root, "Server", number)
    receive._directory(servers, {"SHA256SUMS", "START.html", *(spec.DELIVERIES.keys() - {spec.UPDATE})})
    receive._directory(folder(root, "Portal-Update", number), {spec.UPDATE})
    receive._directory(folder(root, "Guide", number), {"START.html"})
    verified(folder(root, "Guide", number) / "START.html", trial.guide, 64 << 10)
    listing = verified(servers / "SHA256SUMS", spec.DELIVERY_PIN, 4096)
    require(listing == catalog.reference(f"compact{number}/delivery.sha256"), "설치 목록을 확인하세요.")
    # prepare re-reads every archive and compares the notices, receiver and rebuild tool.
    result = intake.prepare(root, folder(root, "Intake", number), check=True, release=number)
    require(result["files"][f"Autograde-Intake-{spec.VERSION}.zip"] == trial.intake, "수령 도구를 확인하세요.")
    review_root = folder(root, "Review", number)
    raw = verified(review_root / f"Autograde-Review-{spec.VERSION}.zip", trial.review, 8 << 20)
    with ZipFile(BytesIO(raw)) as z:
        files = {name: z.read(name) for name in z.namelist()}
        index = json.loads(files["index.json"])
    files[f"Autograde-Review-{spec.VERSION}.zip"] = raw
    review.check(review_root, files)
    require(index["release"] == spec.VERSION, "검토판 번호가 다릅니다.")
    return dict(release=spec.VERSION, verified_artifacts=result["artifacts"], guide_sha256=trial.guide,
                intake_sha256=trial.intake, review_sha256=trial.review, review_pending=sum(index["counts"].values()),
                signed=False, production_approved=False, redistribution_approved=False)


def assemble(media, output, *, preview=None, update=None, number=NUMBER):
    spec = selected(number).release
    require((preview is None) != (update is None), "서버 원본 폴더 또는 갱신 ZIP 하나를 지정하세요.")
    require(media.resolve(strict=True) == media and media.is_dir(), "실제 원본 자료 폴더를 지정하세요.")
    source = preview if preview is not None else update.parent
    require(not output.resolve().is_relative_to(source.resolve(strict=True)), "서버 원본 밖에 출력하세요.")
    with receive.destination(output, media) as stage, TemporaryDirectory(dir=stage.parent) as directory:
        work = Path(directory)
        if update is not None:
            preview = work / "input"
            preview.mkdir(mode=0o700)
            recover(update, preview, number=number)
        kits = work / "kits"
        compact.build(media, preview, kits, release_number=number)
        server.build(kits, folder(stage, "Server", number), release_number=number)
        updates = folder(stage, "Portal-Update", number)
        updates.mkdir(mode=0o700)
        UPDATES[number].build(preview, updates / spec.UPDATE)
        intake.prepare(stage, folder(stage, "Intake", number), release=number)
        # Only the checked historical reference is needed during component review.
        ref = evidence.BOARD + "-corrected"
        name = evidence.BOARD + ".zip"
        prior = verified(media / ref / name, evidence.PIN, 8 << 20)
        (stage / ref).mkdir(mode=0o700)
        receive._write(stage / ref / name, prior)
        review.run(stage, folder(stage, "Review", number), False, number)
        (stage / ref / name).unlink()
        (stage / ref).rmdir()
        guide = folder(stage, "Guide", number)
        guide.mkdir(mode=0o700)
        receive._write(guide / "START.html", guide_bytes(number))
        return check(stage, number=number)


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    group = parser.add_mutually_exclusive_group(required=True)
    for key in ("preview", "update", "check"):
        group.add_argument("--" + key, type=_cli_path)
    parser.add_argument("--media", type=_cli_path)
    parser.add_argument("--output", type=_cli_path)
    parser.add_argument("--release", type=int, choices=tuple(TRIALS), default=NUMBER)
    args = parser.parse_args()
    if args.check and (args.media or args.output) or not args.check and not (args.media and args.output):
        parser.error("검사는 --check 폴더만, 생성은 --media와 --output을 함께 지정하세요.")
    try:
        result = (check(args.check, number=args.release) if args.check else
                  assemble(args.media, args.output, preview=args.preview, update=args.update, number=args.release))
        print(json.dumps(result, sort_keys=True, indent=2))
    except (OSError, ValueError, BadZipFile, KeyError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    os.umask(0o077)
    main()
