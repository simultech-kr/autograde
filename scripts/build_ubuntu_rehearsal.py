"""Build a deterministic Ubuntu x86-64 trial, without executing the inputs.

Only the image, its guide, host preflight and notices bound to shipped bytes
come from the old carrier. No installation or performance reports carry over.
"""
from __future__ import annotations

import argparse
from base64 import b64encode
from collections import Counter
from hashlib import sha256
from html import escape
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import zipfile

if __package__:
    from . import build_installation_review as packaging, ubuntu_grader_materials as amd
    from .check_python_institution import HELP
    from .installation_review import kit as reference
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import build_installation_review as packaging
        import ubuntu_grader_materials as amd
        from check_python_institution import HELP
        from installation_review import kit as reference
    finally:
        sys.path.pop(0)


KIT = "Autograde-Institution-Python.tar.gz"
RUNNER = "check-python-institution.pyz"
FIELD = "Autograde-Field-R10.46.zip"
FIELD_SHA = "66fea775d3f8bca1736ffc716b968e22fd0c53785a27c79a31b0e611ae9dd33d"
PATCH = "R10.48.1"
FIELD_UPGRADES = {"R10.47": "R10.46", "R10.48": "R10.47", PATCH: "R10.48"}
REPORT_RELEASES = {"R10.46", *FIELD_UPGRADES}
INSPECTOR = "Autograde-Inspect.pyz"
INSPECTOR_SHA = "58316b0e624998698dc9f380ab6c219909515d5fa82ca6712c17264782955dac"
PATCH_INSPECTOR_SHA = "22c7cf465bbcd8f8dc5145665425966f0b7353ff70e8b02a8e2dca29db3f0f9b"
# Each reviewed release binds both files. There is no caller-provided pin.
RELEASES = {
    PATCH: {
        KIT: "e7b921160a03e1a2ced11b39f750ae249bb72a4edf711aed16cf850988775d30",
        RUNNER: "873a91fec746a917a341ae9ac9f67b8a8057fd9a834ab79dc3182be10a8e6875",
    },
    "R10.48": {
        KIT: "2aaa94aa7a026416c1c536a8cfa6365533830664dbe52ed04eb11571ec7ee895",
        RUNNER: "873a91fec746a917a341ae9ac9f67b8a8057fd9a834ab79dc3182be10a8e6875",
    },
    "R10.47": {
        KIT: "40173da9e1d9fa5b4f6327c9431aeb7dff69e3a7f1911bb1321bad63f4b44b9d",
        RUNNER: "8e1eab205075eefe8cea8ab7f3e54f979a6476b45a46c10b69eb0f82e59b8af6",
    },
    "R10.46": {
        KIT: "198ab0589c2bfd43667c58a26913cb1152a579711158d77852f122acaa61a67f",
        RUNNER: "49b1fba755580bc94c7b22aeb4d4787c207409ccbb1e5af91c63178ab512af4d",
    },
    "R10.45": {
        KIT: "ebcc4b589892d9e22fe143de4276569285f0f707ce64d79430a1242c95f68f18",
        RUNNER: "49b1fba755580bc94c7b22aeb4d4787c207409ccbb1e5af91c63178ab512af4d",
    },
    "R10.44": {
        KIT: "627c2162d0c4ec26aba13c3398670f5ad294c2f6a1617a0a421965dc9c8a9e15",
        RUNNER: "49b1fba755580bc94c7b22aeb4d4787c207409ccbb1e5af91c63178ab512af4d",
    },
    "R10.43": {
        KIT: "7b4df106188675f00febc85ba8ab34800949a71d54528e8981d462f888edc606",
        RUNNER: "5caa91175218dc62a62c7e260a1813b1519e9baccf12955258eeb21f3a9ffe1d",
    },
}
CARRIER = "3f067c5bf608667d64594e30abdd111eaa0c4ce4f67f5f304c7ed34aa01baeb4"
PREFIX = "Autograde-Portal-R10.35-ubuntu-amd64/"
PREFLIGHT = "eeff5ad7917f78784f1cc2d7a9ec8d7a6e7a350645b65ef9f04d77324efef95c"
IMAGE = f"docker.io/library/autograde-kit-python-312-{amd.MANIFEST[:16]}@sha256:{amd.MANIFEST}"
SCOPE = {"학생 실습실": ("notices/browser/", 9), "격리 채점기": ("notices/graders/amd64/", 124),
         "pip 내장": ("notices/pip-source/", 18)}
FLAGS = dict(evaluation_only=True, production_approved=False, license_review_complete=False,
             publisher_signed=False, ubuntu_installation_verified=False)


def digest(raw):
    return sha256(raw).hexdigest()


def check(condition, message):
    if not condition:
        raise ValueError(message)


def pinned(path, pin, limit):
    data = reference._read(path, limit)
    check(digest(data) == pin, f"{path.name} 파일의 SHA-256이 검토한 값과 다릅니다.")
    return data


def _server(data):
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        def read(name):
            member = archive.getmember("Autograde-Institution-Python/" + name)
            check(member.isfile() and member.size < 16 << 20, "설치 파일 구성을 확인하세요.")
            return archive.extractfile(member).read()

        meta = reference._json(read("RELEASE.json"))
        check(meta["schema"] == "autograde.python-installation.v1"
              and meta["trial"] is meta["modified"] is meta["production_approved"] is False
              and re.fullmatch("[0-9a-f]{40}", meta["source_commit"]), "기관용 설치본을 확인하세요.")
        reference._check_lab(read("source/" + reference.LAB))
        wheel, = [n for n in archive.getnames() if n.endswith(".whl")]
        check(wheel.startswith("Autograde-Institution-Python/source/release/")
              and digest(read(wheel.split("/", 1)[1])) == meta["wheel_sha256"], "서버 wheel을 확인하세요.")
        return meta


def _notices(read, review):
    rows = [r for r in review["components"] if r["group"] in SCOPE]
    check(Counter(r["group"] for r in rows) == {g: v[1] for g, v in SCOPE.items()}, "고지 범위를 확인하세요.")
    files = {}
    for row in rows:
        group = row["group"]
        path, pin = ((reference.LAB + "!/" + reference.PAGE, reference.PAGE_SHA256) if group == "학생 실습실"
                     else (amd.GRADER + "!/python.tar", amd.IMAGE))
        check((row["path"], row["sha256"]) == (path, pin) and row["notices"],
              "동봉한 실행 환경과 고지 대상이 다릅니다.")
        for name in row["notices"]:
            check(name.startswith(SCOPE[group][0]) and name.endswith(".txt")
                  and not set(name.split("/")) & {"", ".", ".."} and "\\" not in name,
                  "허용하지 않은 고지 경로입니다.")
            data = read(name)
            check(digest(data) == review["files"][name], "고지 원문이 다릅니다.")
            files[name] = data
    return files, rows


def _portable(data):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        def read(name):
            return archive.read(PREFIX + name)

        review = reference._json(read("review.json"))
        check(review["image_platform"] == "linux/amd64" and review["host"] == "Ubuntu-24.04-amd64",
              "Ubuntu x86-64용 구성요소를 확인하세요.")
        files = {n: read(n) for n in ("check-ubuntu.py", amd.GRADER, "GRADER.md")}
        check(digest(files["check-ubuntu.py"]) == PREFLIGHT and digest(files[amd.GRADER]) == amd.PIN,
              "점검 도구와 채점기 원본을 확인하세요.")
        with zipfile.ZipFile(io.BytesIO(files[amd.GRADER])) as grader:
            image = reference._json(grader.read("inventory.json"))
            check(image["arch"] == "amd64" and image["os"] == "linux" and not image["missing_notices"]
                  and image["manifest_sha256"] == amd.MANIFEST and digest(grader.read("python.tar")) == amd.IMAGE
                  and grader.read("README.md") == files["GRADER.md"], "채점기 이미지와 안내서가 다릅니다.")
        notices, rows = _notices(read, review)
        return {**files, **notices}, rows


def _reporter(release):
    root = Path(__file__).parent
    profile = dict(release=release, kit_sha256=RELEASES[release][KIT], runner_sha256=RELEASES[release][RUNNER],
                   image_sha256=amd.MANIFEST, image_platform="linux/amd64", arch="x86_64", workers=4,
                   guidance=HELP)
    return packaging._archive({
        "__main__.py": (root / "ubuntu_rehearsal_report.py").read_bytes(),
        "python_capacity_review.py": (root / "python_capacity_review.py").read_bytes(),
        "report.html": (root / "ubuntu_rehearsal_report.html").read_bytes(),
        "profile.json": json.dumps(profile, sort_keys=True).encode(),
    })


PATCH_NOTES = (
    "R10.48.1은 학생 포털을 수정한 버전입니다. R10.47 사용자는 먼저 기존 R10.48 설치 도구로 R10.48까지 갱신하세요.",
    "갱신·복귀 전에 학생에게 과제별 답안을 파일로 보관하고 로그아웃하도록 안내하세요. "
    "같은 탭에서 편집 중인 코드는 서버 백업에 포함되지 않습니다.",
    "R10.48에서 갱신할 때는 9단계의 공통 절차를 따릅니다. 같은 서버 코드와 저장 형식을 사용하므로 "
    "계획에 migration_required=false가 표시되고 reviewed_transition 항목이 없습니다. "
    "R10.47과 R10.48 사이의 전환 검사는 이번 갱신에 적용되지 않습니다.",
    "갱신 후 새 탭에서 모의 계정으로 Python 코드를 수정하고 다른 파일을 선택하세요. "
    "기존 답안을 바꾸기 전에 확인을 요청하는지, 취소하면 원래 코드가 남는지 확인하세요. "
    "이어서 제출과 재제출을 확인하세요. R10.48로 복귀하면 이 수정이 적용되지 않습니다.",
)


def _patch_guide(guide):
    previous = FIELD_UPGRADES[PATCH]
    intro = ["# 학생 포털 R10.48.1 설치와 복귀", *PATCH_NOTES,
             "동일한 파일명으로 전달되므로 이전 설치본과 새 설치본을 별도 폴더에 보관하세요.",
             f"- 이전 {previous} 서버 SHA-256 `{RELEASES[previous][KIT]}`\n"
             f"- 새 {PATCH} 서버 SHA-256 `{RELEASES[PATCH][KIT]}`",
             "아래는 동봉된 서버의 공통 안내서 원문입니다. 상대 경로 링크는 압축을 푼 서버 폴더의 START-HERE.md에서 여세요.",
             "---"]
    return ("\n\n".join(intro) + "\n\n").encode() + guide


def _page(release):
    html = Path(__file__).with_name("ubuntu_rehearsal.html").read_text(encoding="utf-8")
    if release == PATCH:
        # Keep the older guide byte-identical. The grading-budget rollback
        # warning belongs to the previous storage transition only.
        note = '<p class="hint">' + '</p><p>'.join(map(escape, PATCH_NOTES)) + '</p>'
        html, changes = re.subn(r'@BUDGET@<p class="hint">.*?</p>\n@CLOSE@', note, html, flags=re.S)
        check(changes == 1 and html.count("안내서에 따라 R10.48을") == 1, "설치 안내서의 패치 전환 안내를 확인하세요.")
        html = html.replace("안내서에 따라 R10.48을", "안내서에 따라 R10.48.1을")
    html = re.sub(r"@BUDGET@(.*?)@CLOSE@", lambda m: m[1] if release in ("R10.48", PATCH) else "", html, flags=re.S)
    html = re.sub(r"@FIELD@(.*?)@PRIOR@(.*?)@DONE@", lambda m: m[1 if release in FIELD_UPGRADES else 2], html, flags=re.S)
    html = re.sub(r"@REPORT@(.*?)@LEGACY@(.*?)@END@", lambda m: m[1 if release in REPORT_RELEASES else 2], html, flags=re.S)
    for key, value in {"RELEASE": release, "KIT_SHA": RELEASES[release][KIT], "IMAGE": IMAGE,
                       "UPGRADE_FROM": FIELD_UPGRADES.get(release, ""), "INSPECTOR": INSPECTOR,
                       "IMPORT_CHECK": "term_fresh" if release == "R10.43" else "term_schedule_fresh",
                       "GRADER": amd.GRADER, "KIT": KIT, "RUNNER": RUNNER}.items():
        html = html.replace("@" + key + "@", escape(value))
    script, = re.findall("<script>(.*?)</script>", html, re.S)
    return html.replace("@HASH@", b64encode(sha256(script.encode()).digest()).decode()).encode()


def _legacy_guide():
    # The R10.46 tarball predates its corrected manual. Reproduce this one
    # historical document from the reviewed Git object instead of silently
    # placing today's upgrade instructions in last term's package.
    path = Path(__file__).with_name("deploy") / "INSTITUTION-PYTHON.md"
    expected = "b9d5d4aee3dd60411abb88441fc7e188e92cbed80f13e3a52e6c8312e24bfa27"
    data = reference._read(path.resolve(), 128 << 10)
    if digest(data) != expected:
        try:
            data = subprocess.check_output(["git", "cat-file", "blob", "ba65271478fa001294b43b0fffd96423f2af3459"],
                                           cwd=path.parent, stderr=subprocess.DEVNULL, timeout=10)
        except (OSError, subprocess.SubprocessError):
            raise ValueError("R10.46 안내서가 있는 원본 저장소에서 다시 빌드하세요.") from None
    check(digest(data) == expected, "R10.46 안내서 원본이 필요합니다.")
    return data


def build(release, kit, runner, carrier, target, *, verify=False, field=None):
    check(release in RELEASES, "검토한 배포 버전을 지정하세요.")
    target = reference.regular_path(target)
    check(target.suffix == ".zip" and (verify or not target.exists()), "새 ZIP 파일 경로를 지정하세요.")
    pins = RELEASES[release]
    files = {KIT: pinned(kit, pins[KIT], 16 << 20), RUNNER: pinned(runner, pins[RUNNER], 2 << 20)}
    check((field is not None) == (release in FIELD_UPGRADES), "R10.47·R10.48·R10.48.1에서만 --field에 실습실 점검 ZIP을 지정하세요.")
    if field is not None:
        files[FIELD] = pinned(field, FIELD_SHA, 16 << 20)
    meta = _server(files[KIT])
    portable, rows = _portable(pinned(carrier, CARRIER, 64 << 20))
    files.update(portable)
    files["START.html"] = _page(release)
    if release in REPORT_RELEASES:
        files["class-report.pyz"] = _reporter(release)
    if release == "R10.46":
        files["INSTALL-R10.46.md"] = _legacy_guide()
    if release in FIELD_UPGRADES:
        with tarfile.open(fileobj=io.BytesIO(files[KIT]), mode="r:gz") as archive:
            guide = archive.getmember("Autograde-Institution-Python/START-HERE.md")
            check(guide.isfile() and guide.size < 256 << 10, "설치 안내서 구성을 확인하세요.")
            original = archive.extractfile(guide).read()
            files[f"INSTALL-{release}.md"] = _patch_guide(original) if release == PATCH else original
    if release in ("R10.48", PATCH):
        options = {"student_continuity": True} if release == PATCH else {"grading_budget": True}
        inspector = packaging._application(packaging.ROOT / "installation_review", **options)
        expected = PATCH_INSPECTOR_SHA if release == PATCH else INSPECTOR_SHA
        check(digest(inspector) == expected, f"{release} 전용 설치 대조 도구가 변경되었습니다.")
        files[INSPECTOR] = inspector
    record = dict(schema="autograde.ubuntu-rehearsal.v1", release=release, host="Ubuntu-24.04-amd64",
                  source_commit=meta["source_commit"], wheel_sha256=meta["wheel_sha256"],
                  image=IMAGE, carrier_sha256=CARRIER, components=rows, **FLAGS,
                  notice_scope="동봉한 학생 실습실·채점기 및 채점기 내장 pip에 한정합니다. 설치할 외부 의존성은 제외합니다.",
                  files={name: digest(data) for name, data in files.items()})
    files["rehearsal.json"] = (json.dumps(record, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    files["SHA256SUMS"] = "".join(f"{digest(data)}  {name}\n" for name, data in sorted(files.items())).encode()
    content = packaging._archive(dict(sorted(files.items())), f"Autograde-Rehearsal-{release}-ubuntu-amd64/")
    if verify:
        check(reference._read(target, 80 << 20) == content, "시험 묶음이 이 환경에서 다시 만든 결과와 다릅니다.")
    else:
        packaging._publish(target, content)
    return dict(release=release, sha256=digest(content), size=len(content), files=len(files), **FLAGS)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--release", required=True, choices=RELEASES)
    parser.add_argument("--kit", required=True, type=Path, help=KIT)
    parser.add_argument("--runner", required=True, type=Path, help=RUNNER)
    parser.add_argument("--field", type=Path, help=" / ".join(FIELD_UPGRADES) + " · " + FIELD)
    parser.add_argument("--carrier", required=True, type=Path, help=PREFIX.rstrip("/") + ".zip")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--output", type=Path, help="새 ZIP 만들기")
    group.add_argument("--verify", type=Path, help="기존 ZIP을 압축 해제 없이 다시 만든 결과와 대조")
    args = parser.parse_args()
    try:
        result = build(args.release, args.kit, args.runner, args.carrier, args.verify or args.output,
                       verify=bool(args.verify), field=args.field)
    except (OSError, ValueError, KeyError, tarfile.TarError, zipfile.BadZipFile) as exc:
        parser.error(str(exc))
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
