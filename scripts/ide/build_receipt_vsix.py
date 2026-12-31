"""Build the unsigned VS Code receipt preview offline, leaving the classroom IDE at 0.5.42."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import sys

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.maintenance import ide_receipt_preview as preview, lab_node62, stable_run
from scripts.qa_files import _cli_path, _read


VERSION = "0.5.43"
NAME = f"autograde-vscode-{VERSION}-local-preview.vsix"
VSIX_PIN = "79e51591af2aefc4e3cd9ba3acd292f3de9241dab207911b37deb16063c759ac"
FOLDER = f"Autograde-VSCode-{VERSION}-{VSIX_PIN[:8]}"
SOURCE = "29098d19fccfeb09561583f72f21ff307d5fd32496504c1bea5ac0ef07f2a77c"
NOTES = """## 0.5.43 · VS Code 전용 내부 시험판

- 답안 전송 후 접수 응답이 없으면 학습 홈에서 서버 점검이 끝난 뒤 같은 창에서 접수 여부를 확인하도록 안내합니다.
- 접수 조회 중 연결이 끊기면 답안을 다시 보내지 않고 복구 후 확인하는 방법과 마감이 임박했을 때 교수자에게 전달할 내용을 안내합니다.

"""
README = """Autograde 0.5.43 · 일반 VS Code 전용 내부 시험판

서명과 Marketplace 게시를 거치지 않았습니다. 조직 정책이 허용하는 별도 시험 환경에서만 사용하세요.
설치 전에 SHA256SUMS와 담당자에게 받은 지문을 대조하세요. 정책이 설치를 차단하면 시험을 중단하세요.
시험용 프로필에서 확장 보기의 더 보기 메뉴를 열어 ‘VSIX에서 설치’로 이 폴더의 파일을 선택하세요.
합성 계정과 빈 시험 폴더를 사용하세요. 공용 좌석에서 작업 파일을 자동 정리하는 기능은 없습니다.

파일 제출 후 ‘접수 확인 필요’가 표시되면 창을 닫지 마세요. 서버 점검이나 연결 장애가 끝나면
같은 창의 학습 홈에서 ‘접수 여부 확인’을 누르세요. 조회할 때는 답안을 다시 보내지 않습니다.
번호가 아직 없다면 잠시 뒤 다시 확인하세요. 이전 서버에서 표시한 동일 파일 기록은 다른 창에서 보낸 것일 수 있습니다.
마감이 임박했다면 교수자에게 과제명과 시도 시각을 알려 주세요.
시험을 마치면 로그아웃하고 시험용 프로필과 사본을 기관 방침에 따라 정리하세요.
""".encode()


def _inputs(root, dest=None):
    """Re-use reviewed IDE assets and offline dependency pins, with a distinct source revision."""
    preview._require(root.resolve(strict=True) == root and (root / "scripts").resolve(strict=True) == root / "scripts")
    result = {}
    for paths, pin in ((preview.CONTROL, preview.PROGRESS_CONTROL), (preview.DOCS, preview.PROGRESS_DOCS),
                       (("src",), SOURCE), (("resources", "media"), preview.ASSETS_PIN),
                       (("node_modules",), preview.DEPS_PIN)):
        items = preview._index(root, paths, dest)
        if preview._digest(items) != pin:
            raise ValueError(f"미리보기 원본 지문 불일치 ({paths[0]})")
        result.update(items)
    return result


def _stage(stage, original):
    """Only rewrite the two project versions and changelog in the private copy."""
    expected = original.copy()
    for name in ("package.json", "package-lock.json", "CHANGELOG.md"):
        path = stage / name
        data = _read(path, 1 << 20)
        preview._require(sha256(data).hexdigest() == original[name])
        if name == "CHANGELOG.md":
            heading = "# 변경 기록\n\n".encode()
            preview._require(data.startswith(heading))
            data = heading + NOTES.encode() + data[len(heading):]
        else:
            obj = json.loads(data)
            for package in ([obj, obj["packages"][""]] if name == "package-lock.json" else [obj]):
                preview._require(package["version"] == preview.PROGRESS)
                package["version"] = VERSION
            data = (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode()
        path.write_bytes(data)
        expected[name] = sha256(data).hexdigest()
    return expected


def _check_stage(stage, expected):
    paths = (*preview.CONTROL, *preview.DOCS, "src", "resources", "media", "node_modules")
    preview._require(preview._index(stage, paths) == expected)


def _build(source, work, node):
    # Reduce Spotlight activity on copied dependencies. Check open handles before cleanup.
    stage, home, temp = work / "extension.noindex", work / "home", work / "tmp"
    for directory in (stage, home, temp):
        directory.mkdir(mode=0o700)
    # VSCE sorts entries and freezes their mtimes when SOURCE_DATE_EPOCH is set.
    env = dict(HOME=str(home), TMPDIR=str(temp), PATH=f"{node.parent}:/usr/bin:/bin:/usr/sbin:/sbin",
               SOURCE_DATE_EPOCH="946684800", TZ="UTC", LANG="en_US.UTF-8", NO_COLOR="1",
               npm_config_offline="true", npm_config_audit="false", npm_config_update_notifier="false",
               npm_config_userconfig=str(home / "user.npmrc"), npm_config_globalconfig=str(home / "global.npmrc"),
               npm_config_cache=str(home / "cache"))
    preview._require(node.resolve(strict=True) == node and node.with_name("npm").is_file())
    preview._require(preview._invoke(stage, env, "node", "node", "-p", "process.platform+'-'+process.arch+' '+process.version")
                     .strip() == b"darwin-arm64 v26.13.0")
    original = _inputs(source, stage)
    expected = _stage(stage, original)
    _check_stage(stage, expected)
    tap = preview._invoke(stage, env, "test", "npm", "test").replace("ℹ ".encode(), b"# ")
    count = lab_node62._count(tap, 935)
    tested = preview._compiled(stage, expected)
    path = work / NAME
    preview._invoke(stage, env, "package", "npm", "run", "package:vsix", "--", "--skip-license", "--out", str(path))
    _check_stage(stage, expected)
    preview._require(preview._compiled(stage, expected) == tested and _inputs(source) == original)
    raw = _read(path, 64 << 20)
    packages = json.loads((stage / "package-lock.json").read_bytes())["packages"]
    files = preview._verify(raw, expected, tested, packages, version=VERSION)
    return raw, dict(version=VERSION, node="v26.13.0", tests=count, test_modules=sum(k.endswith(".test.js") for k in tested),
                     typescript_sha256=SOURCE, dependencies_sha256=preview.DEPS_PIN,
                     source_sha256=preview._digest({k: v for k, v in expected.items() if not k.startswith("node_modules/")}),
                     tested_js_sha256=preview._digest(tested), vsix_bytes=len(raw), vsix_files=files,
                     vsix_sha256=sha256(raw).hexdigest())


def _store(media, raw):
    if sha256(raw).hexdigest() != VSIX_PIN:
        raise ValueError("빌드한 VSIX의 SHA-256이 검증한 시험판과 다릅니다.")
    folder = media / FOLDER
    files = {"README.txt": README, NAME: raw}
    files["SHA256SUMS"] = "".join(f"{sha256(data).hexdigest()}  {name}\n" for name, data in sorted(files.items())).encode()
    if not os.path.lexists(folder):
        folder.mkdir(mode=0o700)
        for name, data in files.items():
            with (folder / name).open("xb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
    # Rebuilding can verify identical output but can never alter an existing folder.
    preview._require(folder.resolve(strict=True) == folder and set(p.name for p in folder.iterdir()) == files.keys())
    for name, data in files.items():
        preview._require(_read(folder / name, len(data)) == data)
    return folder / NAME


def run(trial, media):
    preview._require(media.resolve(strict=True) == media and media.is_dir() and not media.is_relative_to(ROOT / "extensions/vscode")
                     and trial.parent == ROOT / "build/ide-trials" and trial.resolve() == trial)
    trial.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with stable_run.attempt(trial, media) as (work, report):
        raw, facts = _build(ROOT / "extensions/vscode", work, ROOT / lab_node62.NODE)
        saved = _store(media, raw)
        size = sum(p.lstat().st_size for p in work.rglob("*") if stat.S_ISREG(p.lstat().st_mode))
        report.update(facts, passed=True, signed=False, published=False, production_approved=False,
                      retained=str(saved.relative_to(media)), temporary_file_bytes=size)
    return json.loads(_read(trial / "summary.json", 65536))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="일반 VS Code용 내부 시험판을 오프라인으로 만들고 대조합니다.")
    parser.add_argument("--trial", required=True, type=_cli_path, help="build/ide-trials 아래 새 시험 폴더")
    parser.add_argument("--media", required=True, type=_cli_path, help="검증한 VSIX를 보관할 상위 폴더")
    args = parser.parse_args()
    os.umask(0o077)
    result = run(args.trial, args.media)
    print(json.dumps(result, sort_keys=True))
    if not result["scratch_removed"]:
        parser.exit(2, "검증은 통과했으나 사용 중인 시험 자료는 보존했습니다. summary.json을 확인하세요.\n")
