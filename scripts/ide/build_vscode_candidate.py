"""Build an unsigned, source-pinned VS Code preview twice in separate private trials."""
import argparse
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import stat
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.ide import build_receipt_vsix as previous
from scripts.maintenance import ide_receipt_preview as preview, lab_node62, stable_run
from scripts.qa_files import _cli_path, _read


VERSION = "0.5.44"
NAME = f"autograde-vscode-{VERSION}-local-preview.vsix"
MIN_TESTS = 941
NOTES = f"""## {VERSION} · VS Code 전용 내부 시험판

- 직접 제출하거나 교수자의 저장·제출 요청을 수락하면 최신 접수와 답안 파일을 대조합니다. 같은 답안의 채점 결과가 이미 공개됐을 때도 기존 접수를 확인할 수 있습니다.
- 확인창을 연 뒤 다른 창에서 새 답안을 제출한 경우, 이번 시험판과 함께 제공한 서버가 이전 확인에 따른 추가 접수를 막습니다.
- 최신 접수의 상태가 바뀌면 과제 목록을 새로고침해 확인하세요. 이번 서버에서 공개한 최신 점수와 이전 최고점을 구분합니다.

"""
_COMMON_GUIDE = """같은 답안을 여러 창에서 제출할 때

직접 제출할 때와 교수자의 저장·제출 요청을 수락했을 때 모두 과제명과 폴더를 확인하세요.
이미 접수된 답안과 같은 파일이면 ‘기존 접수 확인’을 누르세요.
파일을 다시 보내지 않습니다. ‘같은 답안 새로 제출’을 선택하면 제출 횟수가 늘어날 수 있습니다.

확인하는 동안 다른 창에서 새로 제출했다면 과제 목록을 새로고침하고 최신 접수번호와 상태를 확인하세요.
‘접수 확인 필요’가 보이면 창을 그대로 두고 연결이 돌아온 뒤 학습 홈에서 ‘접수 여부 확인’을 누르세요.
교수자 요청이 만료되어도 이미 보낸 답안은 접수될 수 있습니다. 제출 이력을 먼저 확인하세요.

"""
GUIDE = _COMMON_GUIDE + """여러 창에서 이전 확인으로 제출하는 일을 막고 공개 점수를 새로고침하려면 이번 확장과 짝을 이룬 서버가 필요합니다.
이전 서버에서는 한 창에서만 제출하고 해당 접수번호의 결과를 직접 여세요.
최신 제출 점수가 이전 최고점보다 낮을 수 있습니다.
"""


def _readme(version, guide):
    return f"""Autograde {version} · 일반 VS Code 전용 내부 시험판

서명과 Marketplace 게시를 거치지 않았습니다. 기관에서 허용한 별도 시험 환경에서만 사용하세요.
설치 전 SHA256SUMS와 담당자에게 받은 지문을 대조하세요. 정책이 설치를 차단하면 시험을 중단하세요.
시험용 프로필의 확장 보기에서 더 보기 메뉴를 열고 ‘VSIX에서 설치’로 이 폴더의 파일을 선택하세요.
합성 계정과 빈 시험 폴더를 사용하세요. 일반 VS Code는 로그아웃 후에도 작업 파일을 남깁니다.

{guide}
시험을 마치면 로그아웃하고 기관 방침에 따라 시험용 프로필과 사본을 정리하세요.
""".encode()


@dataclass(frozen=True)
class Release:
    version: str
    guide: str
    notes: str
    readme: bytes

    @property
    def filename(self):
        return f"autograde-vscode-{self.version}-local-preview.vsix"


# Keep the metadata for verifying the previous, already delivered media.
README = _readme(VERSION, GUIDE)
TEACHER = Release(VERSION, GUIDE, NOTES, README)
_GUARDED_NOTES = """## 0.5.45 · VS Code 전용 내부 시험판

- 제출 전 확인한 접수번호가 서버에 그대로 도착해야 제출됩니다. 제출 경로 확인에 실패하면 보호를 해제해 다시 보내지 않습니다.
- 이전 전송의 접수가 불분명한 경우 재전송해도 처음 확인한 접수번호를 기준으로 비교합니다.

"""
_GUARDED_GUIDE = """제출 경로를 확인할 수 없을 때

0.5.45는 제출 경로 점검을 지원하는 서버와 함께 사용하세요. 교수자에게 수업 준비 점검에서 IDE 최초 제출과 재제출을 확인하도록 요청하세요.
전송이 끊긴 적이 있다면 먼저 학습 홈의 ‘접수 여부 확인’과 학생 포털에서 접수 시각을 대조하세요. 확인 전까지 창과 파일을 그대로 유지하세요.

""" + _COMMON_GUIDE
GUARDED = Release("0.5.45", _GUARDED_GUIDE, _GUARDED_NOTES + NOTES,
                  _readme("0.5.45", _GUARDED_GUIDE))
_RECOVERY_NOTES = """## 0.5.46 · VS Code 전용 내부 시험판

- 서버가 최근 답안의 채점 중단을 확인하면 학생이 직접 제출하거나 교수자의 요청으로 제출할 때 기존 접수를 먼저 확인할 수 있습니다.
- 웹에서 제출한 Python 코드와 실습 폴더의 압축 형식이 달라도 기존 접수번호를 안내합니다. 파일 일치 여부를 확인하지 못한 경우에는 그 사실을 표시합니다.

"""
_RECOVERY_GUIDE = """접수한 답안의 채점이 중단됐을 때

‘기존 접수 확인’으로 접수번호와 상태를 확인하세요. 파일을 다시 보내지 않습니다.
‘채점 중단’은 점수가 확정되지 않은 상태입니다. 담당 교수자에게 과제명과 접수번호를 개별적으로 알려 주세요.
교수자가 복구를 마치면 같은 번호로 결과를 확인하세요. 새 수령 코드로 같은 실습을 다시 열 수도 있습니다.
웹과 IDE의 제출 파일 구성이나 압축 형식이 다르면 같은 코드인지 확인할 수 없습니다.
‘현재 답안 새로 제출’ 또는 ‘같은 답안 새로 제출’을 누르면 별도의 제출로 처리됩니다.
일부 구형 서버는 중단 정보를 제공하지 않습니다. 서버의 제출 이력도 확인하세요.

""" + _GUARDED_GUIDE.replace("0.5.45는", "0.5.46은")
RECOVERY = Release("0.5.46", _RECOVERY_GUIDE, _RECOVERY_NOTES + GUARDED.notes,
                   _readme("0.5.46", _RECOVERY_GUIDE))
RELEASES = {
    "79d3073e01b5722c24a08f2804e4a0f235e78af5dfb0fbcb99efbff29fa5caaf": TEACHER,
    "e1bde9f7faa6cc73d2247305c29582492db1206559e5d1cdcfda1b3291ee33b0": GUARDED,
    "a2faadeddc8936de60bd8545cab918cbc1950650e37e24d786264b2e0ebd33ac": RECOVERY,
}


def _pin(value):
    if not isinstance(value, str) or not re.fullmatch("[a-f0-9]{64}", value):
        raise ValueError("SHA-256 지문은 소문자 16진수 64자로 지정하세요.")
    return value


def _pins(typescript):
    return {("src",): _pin(typescript), preview.CONTROL: preview.PROGRESS_CONTROL,
            preview.DOCS: preview.PROGRESS_DOCS, ("resources", "media"): preview.ASSETS_PIN,
            ("node_modules",): preview.DEPS_PIN}


def _inputs(source, pins, dest=None):
    preview._require(source.resolve(strict=True) == source and (source / "scripts").resolve(strict=True) == source / "scripts")
    inputs = {}
    for paths, pin in pins.items():
        indexed = preview._index(source, paths, dest)
        if preview._digest(indexed) != pin:
            raise ValueError(f"시험판 원본 지문이 다릅니다 ({paths[0]}).")
        if paths == ("src",):
            preview._require("src/extension.ts" in indexed and
                             all(re.fullmatch(r"src/(?:test/)?[\w-]+(?:\.test)?\.ts", name) for name in indexed))
        inputs.update(indexed)
    return inputs


def _stage(stage, original, release=TEACHER):
    """Version only the private copy. The embedded extension and prior VSIX stay untouched."""
    expected = original.copy()
    for name in ("package.json", "package-lock.json", "CHANGELOG.md", "README.md"):
        path = stage / name
        data = _read(path, 1 << 20)
        preview._require(sha256(data).hexdigest() == original[name])
        if name.endswith(".md"):
            title, sep, body = data.partition(b"\n\n")
            preview._require(title.startswith(b"# ") and sep and body)
            addition = (release.notes + previous.NOTES if name == "CHANGELOG.md"
                        else f"## {release.version} · VS Code 전용 내부 시험판\n\n{release.guide}\n")
            data = title + sep + addition.encode() + body
        else:
            obj = json.loads(data)
            for package in ([obj, obj["packages"][""]] if name == "package-lock.json" else [obj]):
                preview._require(package["version"] == preview.PROGRESS)
                package["version"] = release.version
            data = (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode()
        path.write_bytes(data)
        expected[name] = sha256(data).hexdigest()
    return expected


def _build(source, work, node, pins, invoke=preview._invoke, *, release=TEACHER):
    stage, home, temp = work / "extension.noindex", work / "home", work / "tmp"
    for directory in (stage, home, temp):
        directory.mkdir(mode=0o700)
    original = _inputs(source, pins, stage)
    expected = _stage(stage, original, release)
    previous._check_stage(stage, expected)
    env = dict(HOME=str(home), TMPDIR=str(temp), PATH=f"{node.parent}:/usr/bin:/bin:/usr/sbin:/sbin",
               SOURCE_DATE_EPOCH="946684800", TZ="UTC", LANG="en_US.UTF-8", NO_COLOR="1",
               npm_config_offline="true", npm_config_audit="false", npm_config_update_notifier="false",
               npm_config_userconfig=str(home / "user.npmrc"), npm_config_globalconfig=str(home / "global.npmrc"),
               npm_config_cache=str(home / "cache"))
    preview._require(node.resolve(strict=True) == node and node.with_name("npm").is_file())
    preview._require(invoke(stage, env, "node", "node", "-p", "process.platform+'-'+process.arch+' '+process.version")
                     .strip() == b"darwin-arm64 v26.13.0")
    tap = invoke(stage, env, "test", "npm", "test").replace("ℹ ".encode(), b"# ")
    count = lab_node62._count(tap, MIN_TESTS)
    tested = preview._compiled(stage, expected)
    path = work / release.filename
    invoke(stage, env, "package", "npm", "run", "package:vsix", "--", "--skip-license", "--out", str(path))
    # VSCE compiles again. Compare both the JavaScript and the original source after packaging.
    previous._check_stage(stage, expected)
    preview._require(preview._compiled(stage, expected) == tested and _inputs(source, pins) == original)
    raw = _read(path, 64 << 20)
    packages = json.loads(_read(stage / "package-lock.json", 1 << 20))["packages"]
    files = preview._verify(raw, expected, tested, packages, version=release.version)
    with ZipFile(BytesIO(raw)) as archive:
        preview._require(release.guide.encode() in archive.read("extension/readme.md")
                         and release.notes.encode() in archive.read("extension/changelog.md"))
    return raw, dict(version=release.version, node="v26.13.0", tests=count, test_modules=sum(k.endswith(".test.js") for k in tested),
                     typescript_sha256=pins[("src",)], dependencies_sha256=pins[("node_modules",)],
                     source_sha256=preview._digest({k: v for k, v in expected.items() if not k.startswith("node_modules/")}),
                     tested_js_sha256=preview._digest(tested), vsix_bytes=len(raw), vsix_files=files,
                     vsix_sha256=sha256(raw).hexdigest())


def _store(media, raw, expected_vsix_sha256, *, release=TEACHER):
    digest = sha256(raw).hexdigest()
    if expected_vsix_sha256 is not None and digest != _pin(expected_vsix_sha256):
        raise ValueError("빌드한 VSIX의 SHA-256이 지정한 시험판과 다릅니다.")
    folder = media / f"Autograde-VSCode-{release.version}-{digest[:8]}"
    files = {"README.txt": release.readme, release.filename: raw}
    files["SHA256SUMS"] = "".join(f"{sha256(data).hexdigest()}  {name}\n" for name, data in sorted(files.items())).encode()
    if not os.path.lexists(folder):
        folder.mkdir(mode=0o700)
        for name, data in files.items():
            with (folder / name).open("xb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
    # A collision is read-only, even if a previous build left an incomplete directory.
    preview._require(folder.resolve(strict=True) == folder and folder.is_dir()
                     and set(p.name for p in folder.iterdir()) == files.keys())
    for name, data in files.items():
        preview._require(_read(folder / name, len(data)) == data)
    return folder / release.filename


def run(trial, media, expected_typescript_sha256, expected_vsix_sha256=None):
    pins = _pins(expected_typescript_sha256)
    release = RELEASES.get(expected_typescript_sha256)
    if release is None:
        raise ValueError("검토한 원본과 확장 버전의 조합을 먼저 등록하세요.")
    if expected_vsix_sha256 is not None:
        _pin(expected_vsix_sha256)
    source = ROOT / "extensions/vscode"
    preview._require(media.resolve(strict=True) == media and media.is_dir() and not media.is_relative_to(source)
                     and trial.parent == ROOT / "build/ide-trials" and trial.resolve() == trial)
    trial.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Bind retry cleanup to this exact source/release and build mode. A
    # successful reproducibility check cannot retire an unrelated first run.
    key = sha256(json.dumps(["vsix-v1", release.version, expected_typescript_sha256,
                             expected_vsix_sha256], separators=(",", ":")).encode()).hexdigest()
    with stable_run.attempt(trial, media, retry_key=key) as (work, report):
        if work is None:
            saved = media / "Autograde-VSCode-{}-{}".format(release.version, _pin(report["vsix_sha256"])[:8])
            preview._require(report["typescript_sha256"] == expected_typescript_sha256
                             and report["expected_vsix_sha256"] == expected_vsix_sha256)
            _store(media, _read(saved / release.filename, 64 << 20), report["vsix_sha256"], release=release)
            return json.loads(_read(trial / "summary.json", 65536))
        raw, facts = _build(source, work, ROOT / lab_node62.NODE, pins, release=release)
        saved = _store(media, raw, expected_vsix_sha256, release=release)
        size = sum(p.lstat().st_size for p in work.rglob("*") if stat.S_ISREG(p.lstat().st_mode))
        report.update(facts, passed=True, signed=False, published=False, production_approved=False,
                      expected_vsix_sha256=expected_vsix_sha256,
                      retained=str(saved.relative_to(media)), temporary_file_bytes=size)
    return json.loads(_read(trial / "summary.json", 65536))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="일반 VS Code용 미서명 내부 시험판을 오프라인으로 빌드합니다.")
    parser.add_argument("--trial", required=True, type=_cli_path, help="build/ide-trials 아래 새 시험 폴더")
    parser.add_argument("--media", required=True, type=_cli_path, help="VSIX를 보관할 기존 상위 폴더")
    parser.add_argument("--expected-typescript-sha256", required=True, help="검토한 src 파일 목록의 SHA-256")
    parser.add_argument("--expected-vsix-sha256", help="재빌드할 때 대조할 첫 VSIX의 SHA-256")
    args = parser.parse_args()
    os.umask(0o077)
    result = run(args.trial, args.media, args.expected_typescript_sha256, args.expected_vsix_sha256)
    print(json.dumps(result, sort_keys=True))
    if not result["scratch_removed"]:
        parser.exit(2, "사용 중인 작업 파일을 보존했습니다. summary.json을 확인하세요.\n")
