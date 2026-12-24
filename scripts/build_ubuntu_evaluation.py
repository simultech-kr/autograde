"""Assemble an Ubuntu 24.04 installation evaluation from reviewed local evidence.

No command is run and no installation, cache, or evidence directory is copied.
The pin for each input comes from a separate review, never a command-line option.
"""
from __future__ import annotations

import argparse
from collections import Counter
import io
import json
import os
from pathlib import Path
import re
import sys
import tarfile
from typing import NamedTuple
import zipfile

if __package__:
    from . import build_faculty_handoff as faculty, collect_ubuntu_materials as collector
    from .installation_review import report as inspector
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import build_faculty_handoff as faculty
    import collect_ubuntu_materials as collector
    from installation_review import report as inspector

base, reference = faculty.base, faculty.reference
_require, _digest = faculty._require, faculty._digest
RELEASE = faculty.RELEASE
NAME = f"Autograde-Portal-{RELEASE}-ubuntu-arm64"
AMD64_NAME = f"Autograde-Portal-{RELEASE}-ubuntu-amd64"
# This carrier is authenticated before opening. Never inherit host reports,
# wheels, npm data, platform-specific declarations or a previous approval.
CARRIER = "d5e3c6c3349a628a2d0da3c7b8c94bf3b9fdb946d3ed1fce5bcdf675bd5a2724"
INSTALLED = "e0f89e7c8b0103d8a3acb9def750aa01f66a82b527ccfa1c6945008146ff09d7"
CHANGED = "6cb4b5b2bb1c156e77cf2576d64d03f6bc023ef5b1e4a2e2e4523866047540fd"
MATERIALS = "47896777086d0e6915c5ac255353f20f30e754b5a7fd24f88430cb247289b6d5"
AMD64_INSTALLED = "9e070fbca68e39148097fbd3b85281c91bd199864a68d43dff83ac60e428f513"
AMD64_CHANGED = "f300d2d47200caaf6f96cb96955d7a7619ed38ee3fe2a6e67cdc2b34e2457606"
AMD64_MATERIALS = "8fee95b41a8f930fecef990915569262fa2eaf5cdf06b5190cc7ada00b4aac2e"
AMD64_PREFLIGHT = "eeff5ad7917f78784f1cc2d7a9ec8d7a6e7a350645b65ef9f04d77324efef95c"
AMD64_GRADING = "b528d63daebf9362f69d35bde0ffc73d593744c9f1686970b008a50b6bb82de6"
COMMON = {"학생 실습실": 9, "격리 채점기": 124, "pip 내장": 18}
FLAGS = dict(evaluation_only=True, production_approved=False, license_review_complete=False, publisher_signed=False)
LIMITS = [
    "Ubuntu 24.04 LTS ARM64 시험 서버 한 대의 설치·변경·복원 대조입니다. 실습실의 수업 규모와 접속 환경은 별도로 시험하세요.",
    "CycloneDX는 설치한 Python 배포판과 npm 패키지의 목록입니다. OS와 생성된 웹 번들, 내장 구성 요소 전체를 포괄하지 않습니다.",
    "학생 실행 환경과 채점기의 고지는 해당 실행 파일의 해시가 같은 경우에만 포함했습니다.",
    "웹 하위 패키지와 내장 라이브러리의 고지 범위, 소스 제공 의무, 제품 서명과 기관 운영 승인은 별도 검토가 필요합니다.",
    "실습실 PC에서 사용할 Chrome과 Playwright는 포함하지 않습니다. 채점기 외의 설치 의존성은 저장소나 미러가 필요합니다.",
]


class _Target(NamedTuple):
    arch: str
    uname: str
    name: str
    installed: str
    changed: str
    materials: str


def _target(arch, grader_file, pip_review):
    if arch == "arm64":
        _require(grader_file is None and pip_review is None, "ARM64 채점기는 검토된 공통 자료에 들어 있습니다.")
        return _Target(arch, "aarch64", NAME, INSTALLED, CHANGED, MATERIALS)
    _require(arch == "amd64" and grader_file is not None, "x86-64 채점기 파일을 지정하세요.")
    target = _Target(arch, "x86_64", AMD64_NAME, AMD64_INSTALLED, AMD64_CHANGED, AMD64_MATERIALS)
    _require(all(re.fullmatch("[a-f0-9]{64}", pin) for pin in (target.installed, target.changed, target.materials))
             and target.installed != INSTALLED and target.changed != CHANGED and target.materials != MATERIALS,
             "Ubuntu x86-64 설치·변경·복원 및 고지 검토 기록이 필요합니다.")
    return target


def _reports(folder, target):
    files = {}
    inventories = {}
    for label, pin in (("installed", target.installed), ("differences", target.changed), ("restored", target.installed)):
        group = base.review._report(reference._read, folder / label, pin)
        passed = label != "differences"
        _require(set(group) == {"inventory.json", "SHA256SUMS", "index.html"}
                 | ({"components.cdx.json"} if passed else set()), "설치 대조 결과 파일을 확인하세요.")
        item = reference._json(group["inventory.json"])
        _require(item["release"] == RELEASE and item["kit_sha256"] == faculty.PINS[base.KIT]
                 and item["trial"] is item["production_approved"] is False
                 and item["passed"] is passed and bool(item["changed_sources"]) != passed,
                 "기관 설치본과 설치·변경·복원 기록이 일치하지 않습니다.")
        # The cross-platform lock mentions every CPU, including unsupported
        # targets. Only count actual native packages in all three reports.
        cpu = "x64" if target.arch == "amd64" else "arm64"
        native = {row["name"] for row in item["components"]
                  if row["name"].startswith(("@next/swc-", "@img/sharp-")) and row["status"] != "optional_absent"}
        _require(native == {f"@next/swc-linux-{cpu}-gnu", f"@img/sharp-linux-{cpu}", f"@img/sharp-libvips-linux-{cpu}"},
                 "설치·변경·복원 기록에 포함된 CPU별 웹 패키지를 확인하세요.")
        if passed:
            _require(group["components.cdx.json"] == inspector.encode(inspector.cyclonedx(item)),
                     "설치 기록과 구성 명세서가 다릅니다.")
        inventories[label] = item
        files.update({f"{label}/{k}": v for k, v in group.items()})
    clean = inventories["installed"]
    drift = inventories["differences"]
    _require(clean == inventories["restored"] and clean["source_commit"] == drift["source_commit"]
             and clean["source_count"] == drift["source_count"], "복원 기록과 원본을 대조하세요.")
    return clean, files


def _common(release, inventory):
    raw = base._pinned(release / (faculty.NAME + ".zip"), CARRIER)
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        def read(path):
            return archive.read(faculty.NAME + "/" + path)

        software = {name: read(name) for name in faculty.PINS}
        _require(all(_digest(raw) == faculty.PINS[k] for k, raw in software.items()),
                 "기관 설치 파일과 검증 도구를 확인하세요.")
        recipe = reference._json(read("review.json"))
        _require(recipe["release"] == RELEASE and recipe["image_platform"] == "linux/arm64"
                 and recipe["public_python"] == "3.12.7" and recipe["grader_python"] == "3.12.14"
                 and recipe["kit_sha256"] == faculty.PINS[base.KIT]
                 and recipe["grader_sha256"] == faculty.PINS[base.GRADER],
                 "학생 실습 환경과 채점기 버전이 다릅니다.")
        hashes, _ = faculty._material(software[base.KIT], inventory)
        with zipfile.ZipFile(io.BytesIO(software[base.GRADER])) as grader:
            image = reference._json(grader.read("inventory.json"))
            image_hash = _digest(grader.read("python.tar"))
            _require(image["os"] == "linux" and image["arch"] == "arm64" and not image["missing_notices"]
                     and image["python_version"] == recipe["grader_python"]
                     and image["archive_sha256"] == image_hash, "ARM64 채점 이미지가 다릅니다.")
        with zipfile.ZipFile(io.BytesIO(software[faculty.STATION])) as station:
            _require(station.read("station_runner.py").splitlines()[0]
                     == f"SOURCE_SHA256 = '{hashes[faculty.RUNNER_SOURCE]}'".encode()
                     and faculty.STUDENT_SAMPLE.encode() in station.read("portal_station_browser.py"),
                     "실습실 PC 점검 도구와 연습 파일이 다릅니다.")
        shared = [row for row in recipe["components"] if row["group"] in COMMON]
        _require(Counter(row["group"] for row in shared) == COMMON, "공통 고지 기록이 누락되었습니다.")
        originals = {}
        for row in shared:
            payload = ((reference.LAB + "!/" + reference.PAGE, reference.PAGE_SHA256)
                       if row["group"] == "학생 실습실" else (base.GRADER + "!/python.tar", image_hash))
            _require((row["path"], row["sha256"]) == payload and row["notices"],
                     "실행 파일과 고지 대상이 다릅니다.")
            for name in row["notices"]:
                originals[name] = read(name)
        _require(base._notice_index(shared, originals) == {k: recipe["files"][k] for k in originals},
                 "공통 고지 원문이 다릅니다.")
    guides, lockfile = base._documents(software)
    with tarfile.open(fileobj=io.BytesIO(software[base.KIT]), mode="r:gz") as archive:
        pins = archive.extractfile("Autograde-Institution-Python/source/release/server-requirements.txt").read()
    return {**software, **guides}, shared, originals, lockfile, pins


def _amd64_files(software, shared, originals, grader_file, pip_review, reports):
    """Keep only host-independent tools and the verified browser exercise."""
    if __package__:
        from . import ubuntu_grader_materials as amd
    else:
        import ubuntu_grader_materials as amd

    # Positive selection prevents accidentally inheriting an ARM-only tool,
    # guide, Debian copyright or third-party notice from a later carrier.
    portable = {name: software[name] for name in (base.KIT, base.INSPECTOR, base.RUNNER, faculty.STATION, "INSTALL.md")}
    # A successful OCI probe alone does not exercise the platform's scoring
    # logic. Match the actual example run to the wheel and the grader digest.
    raw = base._pinned(reports / "grading.json", AMD64_GRADING, 8192)
    record = reference._json(raw)
    with tarfile.open(fileobj=io.BytesIO(software[base.KIT]), mode="r:gz") as archive:
        receipt = reference._json(archive.extractfile("Autograde-Institution-Python/RELEASE.json").read())
    image_ref = f"docker.io/library/autograde-kit-python-312-{amd.MANIFEST[:16]}@sha256:{amd.MANIFEST}"
    result = record["result"]
    _require(set(record) == {"arch", "emulation", "production_approved", "passed", "wheel_sha256", "image", "result"}
             and record["passed"] is record["emulation"] is True and record["production_approved"] is False
             and record["arch"] == "x86_64" and record["wheel_sha256"] == receipt["wheel_sha256"]
             and record["image"] == image_ref and result["code"] == "ok"
             and result["tests_per_answer"] == 5 and result["solution_score"] == 100
             and type(result["negative_score"]) is int and result["negative_score"] == 0,
             "서버의 Python 실채점 결과와 설치본을 대조하세요.")
    portable["grading.json"] = raw
    browser = [row for row in shared if row["group"] == "학생 실습실"]
    notices = {name: originals[name] for row in browser for name in row["notices"]}
    binaries, rows, texts = amd.reviewed_grader(grader_file, pip_review)
    _require(set(binaries) == {amd.GRADER, "GRADER.md"} and _digest(binaries[amd.GRADER]) == amd.PIN,
             "x86-64 채점기와 안내서를 확인하세요.")
    with zipfile.ZipFile(io.BytesIO(binaries[amd.GRADER])) as grader:
        image = reference._json(grader.read("inventory.json"))
        image_hash = _digest(grader.read("python.tar"))
        _require(image["os"] == "linux" and image["arch"] == "amd64" and not image["missing_notices"]
                 and image["python_version"] == "3.12.14" and image["archive_sha256"] == image_hash
                 and binaries["GRADER.md"] == grader.read("README.md"), "x86-64 채점 이미지와 안내서가 다릅니다.")
    _require(Counter(row["group"] for row in rows) == {"격리 채점기": 124, "pip 내장": 18}
             and all(row["path"] == amd.GRADER + "!/python.tar" and row["sha256"] == image_hash
                     and row["notices"] for row in rows) and not notices.keys() & texts.keys(),
             "x86-64 채점기와 고지 대상이 다릅니다.")
    return {**portable, **binaries}, browser + rows, {**notices, **texts}, amd.PIN


def _check_rows(rows, inventory, lockfile, pins, target):
    # The index pin authenticates separately collected archive hashes.
    # Rebind each Linux package to the exact observed installation, including
    # every optional package actually installed, and the reviewed kit locks.
    web = {row["path"]: row for row in base.portal_notices_npm._installed(lockfile, inventory)}
    _require(collector._architecture(web.values()) == target.uname, "Ubuntu 서버와 웹 패키지의 CPU를 확인하세요.")
    python = {row["name"]: row for row in inventory["components"]
              if row["ecosystem"] == "python" and not row["first_party"]}
    allowed = base.portal_notices_python._requirements(pins)
    _require(set(python) == set(allowed) | {"pip"}, "설치한 Python 구성과 다릅니다.")
    for row in rows:
        _require(re.fullmatch("[0-9a-f]{64}", row["sha256"]), "패키지의 SHA-256을 확인하세요.")
        fields = ("path", "name", "version", "manifest_sha256")
        if row["group"] == "웹 포털":
            installed = web.pop(row["path"], None)
            fields += ("integrity", "license", "dev", "optional")
            row["status"] = "패키지 원문" if row["notices"] else "직접 고지 미확인"
        else:
            name = row["name"]
            tool = name == "pip"
            installed = python.pop(name, None)
            wheel = base.portal_notices_python.wheels_api
            match = wheel.WHEEL.fullmatch("server/offline/" + row["wheel"])
            _require(match and wheel._canonical(match[2]) == name and match[3] == row["version"]
                     and collector._matches_runtime(Path(row["wheel"]), target.uname)
                     and row["group"] == ("설치 도구" if tool else "기관 서버")
                     and installed and installed["status"] == ("tool" if tool else "present")
                     and (tool or (row["version"] == allowed[name][0] and row["sha256"] in allowed[name][1])),
                     "Linux 서버 wheel과 설치 목록이 다릅니다.")
        _require(installed and all(row[key] == installed[key] for key in fields),
                 "설치 명세와 고지 대상이 일치하지 않습니다.")
    _require(not web and not python, "Linux 서버의 패키지 기록이 누락되었습니다.")


def _materials(folder, inventory, digest, lockfile, pins, target):
    data = base._pinned(folder / "index.json", target.materials, 4 << 20)
    record = reference._json(data)
    _require(set(record) == {"schema", "inventory_sha256", "components", "files"}
             and record["schema"] == "autograde.ubuntu-materials.v1"
             and record["inventory_sha256"] == digest, "다른 설치 기록으로 만든 고지 목록입니다.")
    rows, index = record["components"], record["files"]
    _require(isinstance(rows, list) and 0 < len(rows) <= 4096
             and isinstance(index, dict) and 0 < len(index) <= 8192, "구성 항목 수를 확인하세요.")
    _check_rows(rows, inventory, lockfile, pins, target)
    texts = {}
    size = 0
    for name, expected in index.items():
        _require(len(name) <= 224 and re.fullmatch(r"notices/(?:npm|wheels)/[A-Za-z0-9_-][A-Za-z0-9_.+-]*/"
                                                   r"[A-Za-z0-9_-][A-Za-z0-9_.+-]*\.txt", name),
                 "고지 파일 경로를 확인하세요.")
        raw = base._pinned(folder / name, expected, 1 << 20)
        size += len(raw)
        _require(size <= 48 << 20 and b"\0" not in raw and raw.decode().strip(), "고지 원문을 확인하세요.")
        texts[name] = raw
    _require(base._notice_index(rows, texts) == index, "Linux 고지 원문이 누락되었습니다.")
    return sorted(rows, key=lambda item: item["path"]), texts, data


# Reuse the common search controls, styling and content security policy. The
# setup instructions are specific to this distribution and its actual host.
_SETUP = """<section class="hero" aria-labelledby="title">
<div><p class="eyebrow">기관 IT 담당자용 · Ubuntu 24.04 LTS @CPU@</p>
<h1 id="title">Python 수업 포털 설치 평가</h1>
<p>@HOST@에서 포털을 설치하고 파일이 달라지면 점검 도구가 알려주는지 확인했습니다.
수업을 열기 전에 교내망에서 모의 학생으로 접속해 답안 제출과 채점을 시험하세요.</p>
<div class="actions"><a class="btn primary" href="#setup">설치 순서 보기</a>
<a class="btn" href="INSTALL.md">상세 안내서 열기</a></div></div>
<aside aria-label="시험 범위"><span class="flag warn">기관 평가용 · 운영 미승인</span>
<p><b>서버</b> Ubuntu 24.04 LTS @CPU@ · Docker Linux @DOCKER@</p>
<p><b>학생 실행</b> Pyodide Python 3.12.7<br><b>서버 채점</b> 격리된 Python 3.12.14</p>
<p>@OTHER@ 서버에는 이 채점기를 설치할 수 없습니다. 제품 서명과 라이선스 검토가 남아 있습니다.</p></aside>
</section>
<section id="setup" aria-labelledby="setup-title">
<h2 id="setup-title">설치 순서</h2>
<p>학생 데이터가 없는 새 시험 장비를 사용하세요. 각 단계에서 오류가 나면 중단하고 원인을 먼저 확인하세요.</p>
<div class="cards">
<article><h3>01　배포 파일과 서버 확인</h3>
<p>ZIP을 풀기 전에 SHA-256을 계산해 배포처에서 별도 경로로 받은 값과 대조하세요.
일치하면 새 폴더에 압축을 풀고 이 페이지가 있는 폴더에서 <a href="SHA256SUMS">파일 목록</a>을 검사하세요.</p>
<pre><code>sha256sum -c SHA256SUMS
@PROBE@</code></pre>
@HELP@<p>@CHECK@ Python 3.12와 venv, Node.js 24.15 이상 24.x 또는 26.x,
Git, Nginx, Docker 엔진과 containerd 이미지 저장소가 필요합니다.</p></article>
<article><h3>02　채점기 확인과 등록</h3>
<p>서버 설치 전용 일반 사용자로 <a href="GRADER.md">채점기 안내서</a>를 확인하고 파일부터 검증하세요.
Docker 사용 권한은 학생에게 주지 마세요.</p>
<pre><code>python3.12 -ISB @GRADER@ --verify-only</code></pre>
<p>통과하면 로컬 Docker에 이미지를 등록하고 점검하세요.</p>
<pre><code>python3.12 -ISB @GRADER@ --install
python3.12 -ISB @GRADER@ --check</code></pre>
<p>출력한 이미지 참조 전체를 다음 단계의 <code>runner_image</code>에 넣으세요.</p></article>
<article><h3>03　기관 설정과 설치 계획 검토</h3>
<p>웹·API용 HTTPS 주소 두 개와 인증서를 준비하세요. 아래 명령은 새 작업 폴더에서 한 번만 실행하세요.</p>
<pre><code>umask 077
mkdir portal-eval &amp;&amp; cd portal-eval
tar -xzf ../Autograde-Institution-Python.tar.gz
cd Autograde-Institution-Python
sha256sum -c SHA256SUMS</code></pre>
<p>통과하면 <code>START-HERE.md</code> 2단계에 따라 프로필을 편집하세요.</p>
<pre><code>cd source
profile="$PWD/../classroom.local"
cp -n config/deployment/institution-ubuntu.example.json "$profile"
nano "$profile"
@PROFILE_CHECK@bash scripts/deploy/ubuntu.sh plan --profile "$profile"</code></pre></article>
<article><h3>04　포털 설치와 모의 수업</h3>
<p>설치 경로와 두 주소, 채점 이미지, <code>will_change</code>가 <code>false</code>인지 확인한 뒤 같은 위치에서 설치하세요.
pip와 npm은 외부 저장소나 기관 미러를 사용합니다.</p>
<pre><code>bash scripts/deploy/ubuntu.sh install --profile "$profile"</code></pre>
<p><a href="INSTALL.md">설치 안내서</a>에서 관리자 생성, 서버 시작, HTTPS 연결 순서를 확인하세요.
모의 학생이 제출과 재제출을 마친 후 교수자 계정에서 두 점수와 제출 코드를 대조하세요.</p>
<p>이 묶음의 설치 점검 결과는 실제 수업의 동시 접속 인원을 보장하지 않습니다.</p></article>
</div>
"""


def _screen(report, target):
    # Take the shared header, filters, CSS and scripts, never the other
    # platform's instructions. Check the splice boundaries and fail closed.
    page = base.portal_handoff_page.render(report).decode()
    head, start, tail = page.partition('<section class="hero"')
    _, end, tail = tail.partition('<details class="panel" id="hashes">')
    _require(start and end and 'href="differences/index.html"' in tail, "점검 안내 화면 구조를 확인하세요.")
    tail = tail.replace('<a class="btn" href="differences/index.html">차이점 확인</a>',
                        '<a class="btn" href="differences/index.html">변경 감지 확인</a>'
                        '<a class="btn" href="restored/index.html">복원 후 재점검</a>')
    amd = target.arch == "amd64"
    grader = f"Autograde-Python-Grader-linux-{target.arch}.pyz"
    # The shared renderer includes a fixed ARM64 download. Change only that
    # exact anchor, never text within the components or their notice paths.
    link = f'<a href="{base.GRADER}">{base.GRADER}</a>'
    _require(tail.count(link) == 1, "채점기 다운로드 링크를 확인하세요.")
    tail = tail.replace(link, f'<a href="{grader}">{grader}</a>')
    check = (f"서버 CPU가 <code>{target.uname}</code>인지 확인하세요."
             if not amd else "Intel과 AMD의 64비트 x86 서버에 공통으로 사용합니다. "
             "서버는 <code>x86_64</code>, Docker는 <code>linux x86_64</code> 또는 "
             "<code>linux amd64</code>여야 합니다. 하나라도 다르면 설치를 중단하세요. "
             "Node.js 실행 시 <code>libatomic.so.1</code> 오류가 나면 Ubuntu 관리자에게 "
             "<code>libatomic1</code> 설치를 요청한 뒤 <code>node --version</code>을 다시 확인하세요.")
    # The new preflight is shipped in the outer amd64 assessment ZIP only.
    probe = ("python3 -ISB check-ubuntu.py" if amd else
             "uname -m\npython3 --version\nnode --version\ndocker info --format '{{.OSType}} {{.Architecture}}'")
    help_text = ("<p>준비 점검은 설치나 채점 없이 서버의 필수 도구를 확인합니다. "
                 "실패한 항목을 해결한 뒤 같은 명령을 다시 실행하세요.</p>\n" if amd else "")
    # Keep the shell variables needed by the subsequent steps in INSTALL.md.
    # The pinned installer reports the paths and URLs, but not the image.
    profile_check = """root=$(python3 -ISB -c 'import json,sys; print(json.load(open(sys.argv[1]))["install_dir"])' "$profile")
image=$(python3 -ISB -c 'import json,sys; print(json.load(open(sys.argv[1]))["runner_image"])' "$profile")
docker image inspect "$image" --format '{{.Os}} {{json .RepoDigests}}'
""" if amd else ""
    setup = (_SETUP.replace("@GRADER@", grader).replace("@CHECK@", check)
             .replace("@PROFILE_CHECK@", profile_check)
             .replace("@PROBE@", probe).replace("@HELP@", help_text)
             .replace("@CPU@", "x86-64" if amd else "ARM64").replace("@DOCKER@", target.arch.upper())
             .replace("@OTHER@", "ARM64" if amd else "x86-64")
             .replace("@HOST@", "x86-64 에뮬레이션 환경" if amd else "전용 시험 서버"))
    if amd:
        setup += """<details class="panel"><summary><b>Python 실채점에서 확인한 범위</b></summary>
<p>이 서버 패키지와 채점 이미지로 정답과 오답을 각각 5개 항목에 채점했습니다.
정답은 100점, 오답은 0점입니다. <a href="grading.json">시험 기록 보기</a></p>
<p>CPU를 에뮬레이션한 시험입니다. 실제 수업 전에 학교 서버에서 교수자 로그인, 모의 학생의
제출·재제출, 성적표와 제출물 ZIP을 확인하세요. 이번 시험으로 동시 접속 인원을 판단할 수 없습니다.</p></details>
"""
    page = head + setup + end + tail
    _require('href="restored/index.html"' in page and not re.search("darwin|macOS|macosx|Apple Silicon", page, re.I),
             "대상 운영체제와 설치 안내가 다릅니다.")
    return page.encode()


def assemble(*, release: Path, reports: Path, materials: Path, arch="arm64", grader_file=None, pip_review=None):
    target = _target(arch, grader_file, pip_review)
    inventory, files = _reports(reports, target)
    software, shared, originals, lock, pins = _common(release, inventory)
    local, linux, index = _materials(materials, inventory, _digest(files["installed/inventory.json"]), lock, pins, target)
    grader_pin, limits = faculty.PINS[base.GRADER], LIMITS
    if arch == "amd64":
        software, shared, originals, grader_pin = _amd64_files(software, shared, originals, grader_file, pip_review, reports)
        software["check-ubuntu.py"] = base._pinned(
            Path(__file__).resolve().with_name("check_ubuntu_host.py"), AMD64_PREFLIGHT, 64 << 10)
        limits = ["Ubuntu 24.04 LTS x86-64 에뮬레이션에서 설치·변경·복원 기록을 대조했습니다. "
                  "실제 서버의 채점과 동시 제출, 실습실 접속을 별도로 시험하세요.", *LIMITS[1:]]
    _require(not originals.keys() & linux.keys(), "고지 경로가 겹칩니다.")
    components, texts = local + shared, {**originals, **linux}
    review = dict(schema="autograde.ubuntu-evaluation.v1", release=RELEASE, host=f"Ubuntu-24.04-{arch}",
                  image_platform=f"linux/{arch}", public_python="3.12.7", grader_python="3.12.14",
                  source_count=inventory["source_count"], source_commit=inventory["source_commit"],
                  kit_sha256=faculty.PINS[base.KIT], grader_sha256=grader_pin,
                  inspector_sha256=faculty.PINS[base.INSPECTOR], runner_sha256=faculty.PINS[base.RUNNER],
                  station_sha256=faculty.PINS[faculty.STATION], student_sample_sha256=faculty.STUDENT_SAMPLE,
                  station_compatibility=base.RELEASE, installed_report_sha256=target.installed,
                  drift_report_sha256=target.changed, restored_report_sha256=target.installed,
                  linux_materials_sha256=target.materials, limits=limits,
                  groups=dict(Counter(row["group"] for row in components)), components=components,
                  files=base._notice_index(components, texts), **FLAGS)
    if arch == "amd64":
        review["host_check_sha256"] = AMD64_PREFLIGHT
        review["grading_check_sha256"] = AMD64_GRADING
    files.update(software)
    files.update(texts)
    files["linux-materials.json"] = index
    files["review.json"] = inspector.encode(review)
    files["START.html"] = _screen(review, target)
    files["SHA256SUMS"] = "".join(f"{_digest(data)}  {name}\n" for name, data in sorted(files.items())).encode()
    return files


def build(output: Path, **inputs):
    name = _target(inputs.get("arch", "arm64"), inputs.get("grader_file"), inputs.get("pip_review")).name
    _require(output.name == name + ".zip" and not os.path.lexists(output), "새 Ubuntu 평가용 ZIP 경로를 지정하세요.")
    files = assemble(**inputs)
    data = base.review._archive(dict(sorted(files.items())), name + "/")
    base.review._publish(output.absolute(), data)
    return dict(sha256=_digest(data), bytes=len(data), files=len(files), **FLAGS)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False, description="Ubuntu 24.04 LTS 기관 설치 평가용 ZIP 생성")
    parser.add_argument("--arch", choices=("arm64", "amd64"), default="arm64", help="시험 서버 CPU. 기본값은 arm64")
    parser.add_argument("--grader-file", type=Path, help="amd64 채점기 PYZ 파일. amd64를 선택하면 필수")
    parser.add_argument("--pip-review", type=Path, help="amd64 채점기용 pip 내장 고지 검토 ZIP 경로")
    parser.add_argument("--release", type=Path, required=True, help="검증한 R10.35 공통 설치 파일이 있는 폴더")
    parser.add_argument("--reports", type=Path, required=True, help="Ubuntu 설치·변경·복원 점검 결과 상위 폴더")
    parser.add_argument("--materials", type=Path, required=True, help="Linux 패키지 고지 원문과 index.json이 있는 폴더")
    parser.add_argument("--output", type=Path, required=True, help=f"새 {NAME}.zip 또는 {AMD64_NAME}.zip 경로")
    args = parser.parse_args()
    if args.arch == "amd64" and not args.grader_file:
        parser.error("amd64 서버용 채점기 PYZ 파일을 --grader-file에 지정하세요.")
    if args.arch == "arm64" and (args.grader_file or args.pip_review):
        parser.error("ARM64는 공통 설치 파일에 있는 채점기를 사용합니다. --grader-file과 --pip-review를 제외하세요.")
    try:
        print(json.dumps(build(**vars(args))))
    except (ValueError, TypeError, OSError, KeyError, zipfile.BadZipFile, tarfile.TarError):
        parser.error("설치 평가 자료와 파일 경로, 원본 SHA-256을 확인하세요. 결과를 저장하지 못했습니다.")
