"""Run a reviewed web class against disposable services, with no production profile."""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
from html import escape
import os
import runpy
from pathlib import Path
import platform
import re
from string import Template
import subprocess
import sys
import tempfile
from zipfile import BadZipFile, ZipFile

if __package__:
    from . import classroom_trial as host, ubuntu_rehearsal_report as report
else:
    import classroom_trial as host
    import ubuntu_rehearsal_report as report


EDITIONS = {
    "3bbe50ae66729bd025235a2f9073c281d0eae70861f7d52910ea478791abc385": "R10.49.20 · 표준판",
    "c4dcbc561603d9fa6890c8f7b58ed9bb6cca4db5d77631e82376e79c6663b4e0": "R10.49.20 · Google 선택판",
    "ee152384e5e2b183fc8b087f69747bb5e8e72e06fc6d4192e4490dcdfd82ff68": "R10.49.19 · 표준판",
    "c70d0b9279c31147cf19e6e0a4d8a5e1641020decc04fe0575d14e9bddc0cbf8": "R10.49.19 · Google 선택판",
    "eb4e277ab5f62c638b567f3b1253256f4bdcb1794978b0d2832adfc24a836989": "R10.49.18 · 표준판",
    "6eaa4f595bcff55bbcf72919f9046c63f69848a5a051b59c944c003532e460b8": "R10.49.18 · Google 선택판",
    "5ab47ad97311481b63d1d8ddb729fd86d3e7ad047e19618eca0e67d9a8b8afb1": "R10.49.17 · 표준판",
    "f4b56028ae38476850e87cf7e298b48d74c90e2e592a775d6dc2070106377242": "R10.49.17 · Google 선택판",
    "f9ea99e0c05196ef20712e3ec11fe33ec92b117ccc7664a3201219bec9d427a7": "R10.49.16 · 표준판",
    "aa4d064aeb2f9f4bd04c2a90452419df35bc58cf890e17fa7f1dad9fb3f2f5bf": "R10.49.16 · Google 선택판",
    "e9a9a98827f3eb742d572d1be1c267adf7fa22bab1379e150815d1574168769c": "R10.49.15 · 표준판",
    "e09818681e1d64297a0cf7885c8045e6c8f26f7169e4a88e66f4fc69d74f1bab": "R10.49.15 · Google 선택판",
    "d12e895dd5a5875cc495b1e6774b18d2ab31505ca9cd56522949599f24bf72cf": "R10.49.14 · 표준판",
    "b3d7a856844543ebc5006077a13c23ef82c6ae7797e317642ab9c03ff9c16443": "R10.49.14 · Google 선택판",
    "dd2b90b541db4109d109ae5c5583e24610185d895b6947a58d304b748c50dec5": "R10.49.13 · 표준판",
    "e9fd367c242c59aacb8e49973420ad56c0d4b244f2a702079d6f3bfe701031fd": "R10.49.13 · Google 선택판",
    "b44855951fa149c3c3a7a155c4064b69dc115b2a6ed08999fa72fa25ecbbfb3a": "R10.49.12 · 표준판",
    "ee16a36e8684af5fc3f1e80aadfbaff561bf606196f4fb07dfeef42dc6361fbb": "R10.49.12 · Google 선택판",
    "0b97891097c0d9faca1dcb2f63305095daa847337b0eb9f6dfff1e944e9631f9": "R10.49.11 · 표준판",
    "ff7baa49ca869ba2ab455df2ec612ab01f02e970857d9d6e149b8dfba9df8bbe": "R10.49.11 · Google 선택판",
    "3f32fb0f5fac1c6e0023773b0865591732403471be19d2d9735b464dbf4ee242": "R10.49.10 · 표준판",
    "b5d5d4ff5e17298911aa0282d5bb80938eb6f7c321cd3dd14d88a9074f748d72": "R10.49.10 · Google 선택판",
    "b62b75c505bc175d980b4c1b250509a3c4961d5783de27715375234590f2a324": "R10.49.9 · 표준판",
    "1136520f97df06bc7a4fb74220ab295e7fcb0af87407872c11ef8fda6f7cb0a7": "R10.49.9 · Google 선택판",
    "4f80330480e14568c632050441ebae36ef069cfb6f53728d9bafa2a5c56469aa": "R10.49.7 · 표준판",
    "f7e198657825df7956c55feaab1cadc4b076f1a384a73a0f911eea24b177a931": "R10.49.7 · Google 선택판",
    "a92ea98e88a330a6e540671e2eff72c0ff0fbfdd9a35eb99a6a0f72a0c2de959": "R10.49.6 · 표준판",
    "0536cd5d4b207d00bc8a643dccab9d0f3f5db03cee27b8322176cdc007116450": "R10.49.6 · Google 선택판",
    "302f84a0ea3071809f9e7bb5daa5fffcd867ce9e61571ad9f9df84c282e2852f": "R10.49.5 · 표준판",
    "054e557b2a3f8c7869cc819ff6df084687747925340d7392d5692a42bec18fd2": "R10.49.5 · Google 선택판",
    "06cc15207b31e64d0c360f8ee3063c8bd0258c4a9ecc65c5d959a8e9e62fda38": "R10.49.3-u1 · 표준판",
    "2ba39df7ce17e706d025f47dd01efbaea6b601c4586a164f7b0bc89f7237785f": "R10.49.3-u1 · Google 선택판",
    "4799c53b1ccd310042a8071a95cdacd4d1d31d5c4e7e1d791e59210b25190c5b": "R10.49.3 · 표준판",
    "7e1406f8854f3c8d628f4944d76748a6a8480d6c7fc4faedf17c48ecac18b24a": "R10.49.3 · Google 선택판",
    "20a7b0b1aea8cb84c496187b8113decf3e81f75adcea6ab4644d9d9a91338a60": "R10.49.1 · 표준판",
    "524832f0288447279e4d606dcf61dbb6821bb6d1a15dfb6452345331c4b4f536": "R10.49.1 · Google 선택판",
    "c5f02bc35ee7c8d79312b127b12347625e136fd631354ea8d1feb293c82afc81": "R10.49.2 · 표준판",
    "066e2ee360423edc060240698ab7d200131c297e6673dd585b788fb30737cce2": "R10.49.2 · Google 선택판",
}
CHECKER = "7ae078c38662417cde3c5da5fc9e14a40b7ee51e12814c59b046236c4443fb10"
NAME = "check-python-institution.pyz"
RETRY = "위 안내와 터미널 메시지를 확인한 뒤 같은 명령을 다시 실행하세요. 기존 결과 폴더는 그대로 남습니다."
SHARED_CHECKS = set("""tls_cli teaching practice case_resolved semester_checker table_authoring
    precheck_lesson portal_practice browser_practice web_submission receipt_feedback grading_progress
    workshop_catalog student_attempts""".split())
SWITCH_CHECKS = set("""browser_practice_rollback portal_practice_rollback feedback_rollback
    student_attempts_rollback rollback_plan catalog_rollback progress_rollback case_regressed
    case_repeated damage""".split())


def _read_archive(source):
    if (source.is_symlink() or not source.is_file() or source.resolve() != source.absolute()
            or not 0 < source.stat().st_size <= 16 << 20):
        raise host.Stop(f"시험 폴더에서 {host.KIT} 원본 파일의 위치를 확인하세요.")
    with source.open("rb") as stream:
        return stream.read((16 << 20) + 1)


def stage_inputs(tool, folder):
    data = _read_archive(tool.with_name(host.KIT))
    digest = hashlib.sha256(data).hexdigest()
    if digest not in EDITIONS:
        raise host.Stop("검토한 R10.49 설치본과 일치하지 않습니다. 배포 담당자가 제공한 원본을 확인하세요.")
    with ZipFile(tool) as archive:
        checker = archive.read(NAME)
        if hashlib.sha256(checker).hexdigest() != CHECKER:
            raise host.Stop("내장 검사기가 변경됐습니다. 원본 시험 도구를 다시 받으세요.")
        template = archive.read("ubuntu_rehearsal_report.html").decode()
    (folder / host.KIT).write_bytes(data)
    (folder / NAME).write_bytes(checker)
    return digest, template


def _stage_previous(tool, folder, kit, pairs):
    previous = tool.parent / "previous" / host.KIT
    if kit not in pairs.values() or not previous.is_file():
        raise host.Stop("갱신 점검에는 R10.49.3-u1과 previous 폴더의 R10.49.2 원본이 필요합니다.")
    data = _read_archive(previous)
    digest = hashlib.sha256(data).hexdigest()
    if pairs.get(digest) != kit:
        raise host.Stop("두 설치 파일의 버전과 판이 일치하지 않습니다. 표준판과 Google 선택판을 구분하세요.")
    (folder / "previous.tar.gz").write_bytes(data)
    return digest


def _update_summary(data, profile, status, previous, checker):
    # Never show a successful switch on the strength of a fresh install alone.
    if not isinstance(data, dict) or data.get("synthetic") is not True or data.get("production_approved") is not False:
        raise ValueError
    if data.get("passed") is False:
        guidance = checker["HELP"][data["failed_stage"]]
        return False, "<h2>담당자 확인 사항</h2><p>" + escape(guidance) + "</p>"
    require = report.capacity._require
    require(status == 0 and data["passed"] is True and set(data) == report.capacity.BASE | {"previous_sha256"})
    require(data["schema"] == "autograde.institution-rehearsal.v1" and data["previous_sha256"] == previous)
    require(checker["CASE_UPDATES"].get(previous) == profile["kit_sha256"])
    require(all(data[k] == profile[k] for k in (*report.capacity.HASHES, "image_platform", "arch")))
    require(re.fullmatch(r"3\.12\.[0-9]{1,3}", data["python"]))
    require(data["os"] == "Darwin" if profile["arch"] == "arm64"
            else re.fullmatch(r"Ubuntu 24\.04(?:\.\d+)? LTS", data["os"]))
    start = datetime.fromisoformat(data["started_utc"])
    require(start.utcoffset() == timedelta(0))
    require(type(data["runs"]) is list and len(data["runs"]) == 2)
    base = set(checker["COMMON"]) | SHARED_CHECKS
    stages = (("fresh", base | report.REQUIRED | checker["PREVIEW"].keys()),
              ("upgrade", base | checker["SWITCH"].keys() | checker["CASE_REVIEW"].keys() | SWITCH_CHECKS))
    for run, (name, required) in zip(data["runs"], stages):
        require(type(run) is dict and set(run) == {"scenario", "passed", "seconds", "checks"})
        require(run["scenario"] == name and run["passed"] is True and type(run["checks"]) is dict)
        require(type(run["seconds"]) in (int, float) and 0 < run["seconds"] < 1900)
        require(required == run["checks"].keys() and all(ok is True for ok in run["checks"].values()))
    started = start.astimezone(timezone(timedelta(hours=9)))
    return True, f"""
<p>시험 시작 {started:%Y.%m.%d %H:%M} KST · R10.49.2 → R10.49.3-u1 → R10.49.2</p>
<dl><div><dt>복귀 후 답안</dt><dd>4건</dd></div>
<div><dt>최신 점수</dt><dd>60점</dd></div><div><dt>최고점</dt><dd>100점</dd></div></dl>
<section><h2>성적과 제출 코드</h2>
<table><thead><tr><th scope="col">시점</th><th scope="col">답안</th>
<th scope="col">최신</th><th scope="col">최고</th></tr></thead>
<tbody><tr><th scope="row">갱신 전</th><td>2건</td><td>100점</td><td>100점</td></tr>
<tr><th scope="row">갱신 후</th><td>3건</td><td>60점</td><td>100점</td></tr>
<tr><th scope="row">복귀 후</th><td>4건</td><td>60점</td><td>100점</td></tr></tbody></table>
<p>각 단계에서 모의 학생이 제출했습니다. 프로그램을 되돌린 뒤에도 갱신 후 제출한 답안이 남았고
교수자 화면, 성적 CSV와 제출 ZIP에서 선택한 점수와 코드를 대조했습니다.</p></section>
<section><h2>수업을 이어갈 수 있는지 확인했습니다</h2><ul>
<li>교수자 MFA 로그인과 공개 상태, 정수·소수 배점 초안의 검증 기록과 채점 자료를 확인했습니다.</li>
<li>오래된 백업과 손상된 수업 파일을 거부했습니다. 화면 파일이 누락된 경우 전환을 중단하고 기존 프로그램을 복구했습니다.</li>
<li>구판으로 복귀하면 입력 충돌과 배점 차이를 직접 대조해야 합니다.</li>
</ul></section>"""


def render_update(path, profile, template, status, previous, checker):
    try:
        passed, summary = _update_summary(report.capacity._load(path), profile, status, previous, checker)
    except (OSError, ValueError, TypeError, KeyError, OverflowError):
        passed = False
        summary = "<h2>기록 확인 필요</h2><p>두 설치 파일의 판과 점검 결과를 확인하세요. 신규 설치와 갱신·복귀가 모두 완료되어야 합니다.</p>"
    return passed, Template(template).substitute(
        release=escape(profile["release"]), status="pass" if passed else "check",
        environment="Apple Silicon Mac" if profile["arch"] == "arm64" else "Ubuntu 24.04 · x86-64",
        title="갱신·복귀 시험 통과" if passed else "확인 필요", summary=summary,
        action=("임시 수업에서만 전환했습니다. 기존 시험 서버를 갱신하려면 설치 안내서에서 갱신 계획과 백업 절차를 확인하세요."
                if passed else RETRY))


def run(tool, verify_only, *, update=False):
    with tempfile.TemporaryDirectory(prefix="autograde-qa-") as tmp:
        folder = Path(tmp).resolve()
        kit, template = stage_inputs(tool, folder)
        label = EDITIONS[kit]
        print(f"{label} · 서버 설치본과 검사기 일치", flush=True)
        checker = runpy.run_path(str(folder / NAME))
        if update:
            previous = _stage_previous(tool, folder, kit, checker["CASE_UPDATES"])
            print("R10.49.2 원본 일치 · 갱신·복귀 시험용 조합", flush=True)
        if verify_only:
            return 0
        arch = {"x86_64": "amd64", "arm64": "arm64"}.get(platform.machine().lower())
        if (sys.platform, arch) not in {("linux", "amd64"), ("darwin", "arm64")}:
            raise host.Stop("Ubuntu 24.04 x86-64 또는 Apple Silicon Mac 시험 장비에서 실행하세요.")
        env = host.local_environment()
        host.check_tools(None, env)
        image = host.IMAGES[arch]
        reference = f"docker.io/library/autograde-kit-python-312-{image[:16]}@sha256:{image}"
        # Only trust the failure messages shipped in the pinned checker.
        guidance = checker["HELP"]
        # Newly admitted releases must also prove student feedback survives restore.
        family = re.fullmatch(r"R10\.49\.(\d+)", label.split(" · ", 1)[0])
        notes = bool(family and int(family[1]) >= 12)
        profile = dict(release=label, arch=platform.machine().lower(), workers=8, image_sha256=image,
                       image_platform=f"linux/{arch}", kit_sha256=kit, runner_sha256=CHECKER,
                       guidance=guidance, retry=RETRY, require_stages=True,
                       require_restore=notes or label.startswith(("R10.49.9 · ", "R10.49.10 · ", "R10.49.11 · ")),
                       require_guidance=notes)
        prefix = "Autograde-Update-" if update else "Autograde-Web-"
        output = Path(tempfile.mkdtemp(prefix=prefix, dir=Path.cwd())).resolve()
        record = output / ("update.json" if update else "classroom-20.json")
        view = record.with_suffix(".html")
        mode = "임시 수업 갱신·복귀" if update else "합성 학생 20명"
        print(f"{mode} · 결과 폴더 {output}", flush=True)
        options = (["--previous", folder / "previous.tar.gz", "--previous-sha256", previous] if update else
                   ["--web-class-size", "20", "--workers", "8", "--phases"])
        command = [sys.executable, "-ISB", folder / NAME, "--kit", folder / host.KIT, "--sha256", kit,
                   "--image", reference, *options, "--report", record]
        status = subprocess.run(command, env=env).returncode
        if update:
            passed, html = render_update(record, profile, template, status, previous, checker)
        else:
            passed, html = report.render(record, profile, template, status)
        with view.open("x", encoding="utf-8") as stream:
            stream.write(html)
        success = "갱신·복귀 시험 통과" if update else "모의 수업 통과"
        print((success if passed else "확인 필요") + f" · {view}")
        return 0 if passed else 1


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False, description=(
        "운영 서버와 분리한 장비에서 모의 수업을 실행합니다. 등록된 로컬 Docker 채점 이미지를 사용합니다."))
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--verify-only", action="store_true", help="설치본과 내장 검사기만 확인합니다.")
    modes.add_argument("--run", action="store_true", help="임시 서버에 선택한 시험을 실행합니다. 기본은 웹 제출 40건입니다.")
    parser.add_argument("--update", action="store_true",
                        help="previous 폴더의 구판과 갱신·복귀를 연습합니다. 현재 설치와 수업 DB는 사용하지 않습니다.")
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 12) or not __debug__:
        parser.error("Python 3.12로 최적화 옵션 없이 실행하세요.")
    os.umask(0o077)
    try:
        return run(Path(sys.argv[0]).resolve(strict=True), args.verify_only, update=args.update)
    except host.Stop as exc:
        print(exc, file=sys.stderr)
    except (OSError, ValueError, KeyError, BadZipFile, subprocess.SubprocessError):
        print("시험 도구의 원본과 현재 폴더의 쓰기 권한을 확인하세요.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
