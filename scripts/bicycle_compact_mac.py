"""Offline, trace-selected Mac classroom. Build only from the checked 1.12 application.

No upstream JS is rewritten. The two web views, app metadata and launcher are new.
The original installation and full evidence remain read-only. No signing credentials.
"""
from __future__ import annotations

import argparse
from hashlib import file_digest
import json
import os
from pathlib import Path
import platform
import posixpath
import subprocess
import sys
import tempfile
from zipfile import ZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_bicycle_mac as mac
from scripts import verify_bicycle_delivery as check
from scripts.bicycle_mac_payload import identify, _pin
from scripts.build_bicycle_review import APP_SOURCE, digest, encode
from scripts.verify_bicycle_delivery import require

PARENT = "2bbd2ab11cd6a956fee5dad37e04be1a91937c4c9468818767525de0df759b57"
REVIEW = "e52516a873f1d45d4d9408299f0736c2514c8452c7985030ae79fe3e81594a29"
QUIZ_GUIDE = "f1ca7b6448527ea3dcd238b48b1d0f6861657f085f03673ab7f020ded34eff5e"
CLI_PIN = "54cc33cd9bc66b7da84b4b8645097359bffff68523677f75bae56cde8df56208"
CLI = Path(__file__).with_name("next-16.4.6.classroom.json")
RES = "Contents/Resources/"
WEB = APP_SOURCE + "web/"
MODULES = WEB + "node_modules/"
EXCLUDED = tuple(f"next/dist/compiled/{name}/" for name in (
    "@next/font", "babel-packages", "client-only", "server-only", "unistore"))
SCOPE = "ClassroomRuntime.json"
MODULE_PIN = "34678845589ceabe50f9941b080a6ecf529d9c7e46fb22de97ec96f8204fb3c6"
SCOPE_PIN = "4c495b454a6ba276e73f8b57eedf656170b3e5af49f7d89d5329175e3afb9f0d"
NOTICE_PIN = "7b35b5b553b0f64ac7e1afca88406f8f94b56767b7bf3fcdb72d3fa5cb722874"
OBSERVED = "0bae8b11458a84fb7393735d9629a264ffcfc76243055c7a1d903c7759e5351a"


def guide():
    original = (mac.TOOLS / "README.md").read_text(encoding="utf-8")
    require(original.startswith("# Autograde Python 1.12.0 "), "기본 시연 안내를 확인하세요.")
    intro = """# Autograde Python 1.13.0 · 교수자용 Mac 경량판

첫 시연은 앱 상단 **5분 시연 안내**를 여세요. 퀴즈 점수 실습의 첫 풀이와 수정용 코드를 복사할 수 있습니다.
정답을 펼치기 전에 학생 대상 화면 공유를 중단하세요. 오프라인 안내 탭과 클립보드는 직접 정리하세요.
**구성품 고지**에서 기존 Mac 앱의 고지 원문과 이번 실행본에 남은 웹 모듈을 확인할 수 있습니다.
실행 파일을 줄인 교수자용 앱으로 기관 서버와는 별개입니다. 기관 설치본이나 학생용 파일을 교체하지 마세요.
"""
    return (intro + original[original.index("\n"):]).encode()


def presenter():
    data = (mac.TOOLS / "quiz-presenter.html").read_bytes()
    require(digest(data) == QUIZ_GUIDE and data.count(b"Mac 1.12") == 1, "시연 안내가 변경되었습니다.")
    return data.replace(b"Mac 1.12", b"Mac 1.13")


def start_files():
    raw = CLI.read_bytes()
    require(digest(raw) == CLI_PIN, "시작 경로 검증 자료가 바뀌었습니다.")
    data = json.loads(raw)
    require((data["node"], data["next"]) == ("26.15.0", "16.4.6"), "시작 경로 버전이 다릅니다.")
    # This app uses a precompiled JS config without the build host's native SWC.
    return set(data["files"]) - {"@next/swc-darwin-arm64/next-swc.darwin-arm64.node",
                                 "@next/swc-darwin-arm64/package.json"}


def trace(files, manifests):
    """Resolve relative NFT entries strictly inside the previously verified web root."""
    require(".next/next-server.js.nft.json" in manifests and
            ".next/next-minimal-server.js.nft.json" in manifests, "서버 파일 추적 목록이 없습니다.")
    found = set()
    for name, raw in manifests.items():
        check.relative(name)
        data = json.loads(raw)
        require(name.startswith(".next/") and name.endswith(".nft.json") and
                data.get("version") == 1 and isinstance(data.get("files"), list), "추적 자료의 형식이 다릅니다.")
        for file in data["files"]:
            require(isinstance(file, str) and file and not file.startswith("/") and "\\" not in file
                    and ":" not in file and file.isprintable(), "잘못된 추적 파일 이름입니다.")
            resolved = check.relative(posixpath.normpath(posixpath.join(posixpath.dirname(name), file)))
            require(resolved in files, "추적한 파일이 원본에 없습니다.")
            if resolved.startswith("node_modules/"):
                found.add(resolved.removeprefix("node_modules/"))
    require(found, "웹 실행 파일이 없습니다.")
    return found


def select(modules, traced, cli):
    """Never exclude a traced dependency to meet a size budget."""
    keep = traced | cli
    require(keep <= modules and "next/dist/bin/next" in keep, "시작 파일이 빠져 있습니다.")
    keep.update(k for k in modules if k.startswith(("next/dist/compiled/webpack/", "client-only/"))
                or k.endswith((".node", ".dylib", ".wasm")))
    ancestors = {str(parent) for file in keep for parent in Path(file).parents}
    for name in modules:
        folder, leaf = posixpath.split(name)
        if folder in ancestors and (leaf == "package.json" or
                leaf.lower().startswith(("license", "licence", "notice", "copyright", "copying", "authors"))):
            keep.add(name)
    require(not any(k.startswith(EXCLUDED) for k in keep), "실행에 새로 필요한 내장 모듈을 검토하세요.")
    return keep


def plan(z, files, source_digest):
    prefix = check.APP + "/"
    web = {p.removeprefix(WEB) for p in files if p.startswith(WEB)}
    manifests = {k: z.read(prefix + WEB + k) for k in sorted(web)
                 if k.startswith(".next/") and k.endswith(".nft.json")}
    modules = {k.removeprefix(MODULES) for k in files if k.startswith(MODULES)}
    traced = trace(web, manifests)
    cli = start_files()
    kept = select(modules, traced, cli)
    require(len(manifests) == 12 and len(modules) == 5821 and len(traced) == 654 and
            all(any(name.startswith(group) for name in modules) for group in EXCLUDED),
            "1.12 웹 구성과 추적 자료를 확인하세요.")

    def stats(names):
        return dict(files=len(names), bytes=sum(z.getinfo(prefix + MODULES + n).file_size for n in names),
                    tree_sha256=_pin({n: files[MODULES+n] for n in names}))

    scope = dict(schema="autograde.mac-compact.v1", version=mac.COMPACT[0], build=mac.COMPACT[1],
                 parent_version=mac.VERSION, parent_zip_sha256=source_digest, server=mac.RELEASE,
                 notice_inventory_sha256=REVIEW, production_approved=False, license_review_complete=False,
                 cli_sha256=CLI_PIN, next="16.4.6", node="26.15.0",
                 trace_files={k: digest(v) for k, v in manifests.items()}, traced_modules=len(traced),
                 cli_extra=len(cli-traced), selected=stats(kept), omitted=stats(modules-kept),
                 original=stats(modules), excluded_directories=list(EXCLUDED))
    return kept, scope


def check_resources(app):
    resources = app / RES
    scope = resources / SCOPE
    for path, expected in [(scope, SCOPE_PIN), (resources/"Notices.html", NOTICE_PIN),
                           (resources/"QuizBrief.html", digest(presenter()))]:
        require(check.fingerprint(path) == expected, "이번 경량판의 구성 기록 또는 안내 화면과 다릅니다.")
    root = app / MODULES
    verify_modules({n: (check.fingerprint(root / n), bool((root / n).stat().st_mode & 0o111))
                    for n in check.files_under(root)})


def verify_modules(files):
    require(_pin(files) == MODULE_PIN, "경량판의 웹 실행 파일이나 권한이 다릅니다.")


def check_routes(app):
    """Repeat the same 24 HTTP checks and 33 asset comparisons on the moved app."""
    probe = mac.ROOT / "tests/isolated/check_compact_next.py"
    with tempfile.TemporaryDirectory() as tmp:
        result = Path(tmp) / "routes.json"
        subprocess.run([sys.executable, "-ISB", probe, "--app", app, "--output", result],
                       stdin=subprocess.DEVNULL, check=True, timeout=120)
        require(check.fingerprint(result) == OBSERVED, "실행 경로나 웹 응답이 Mac 1.12와 다릅니다.")


def source_files(parent, review):
    original = check.verify_folder(parent, PARENT, omit_app=True)
    check.verify_folder(review, REVIEW)
    release, _ = identify(parent / check.APP, original=True)
    require((release.version, release.build, release.server) == (mac.VERSION, mac.BUILD_NUMBER, mac.RELEASE) and
            original[check.ZIP] == release.archive, "검증한 Mac 1.12 원본이 필요합니다.")
    return check.compare_app(parent, release.files), original[check.ZIP]


def stage(parent, review, app):
    from scripts.bicycle_notice_page import render
    mac.empty_target(app)
    files, source = source_files(parent, review)
    with (parent / check.ZIP).open("rb") as stream:
        require(file_digest(stream, "sha256").hexdigest() == source, "시연 원본이 변경되었습니다.")
        stream.seek(0)
        with ZipFile(stream) as z:
            kept, scope = plan(z, files, source)
            page = render(review, kept)
            # Work in a new directory. No pruning or rewriting files in an installed app.
            app.mkdir(mode=0o700)
            for name, expected in sorted(files.items()):
                if not name.startswith(RES) or name == RES + "Autograde.icns":
                    continue
                if name.startswith(MODULES) and name.removeprefix(MODULES) not in kept:
                    continue
                info = z.getinfo(check.APP + "/" + name)
                raw = z.read(info)
                require(digest(raw) == expected, "파일을 복사하는 동안 원본이 변경되었습니다.")
                target = app / name
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("xb") as output:
                    output.write(raw)
                target.chmod(0o600 | (info.external_attr >> 16 & 0o111))
    for name, data in [("Notices.html", page), ("QuizBrief.html", presenter()), (SCOPE, encode(scope))]:
        with (app / RES / name).open("xb") as output:
            output.write(data)
    return scope


def build(parent, review, output):
    require(sys.platform == "darwin" and platform.machine() == "arm64" and os.geteuid() and
            sys.version_info[:2] == (3, 12), "Apple Silicon Mac의 일반 사용자와 Python 3.12가 필요합니다.")
    mac.empty_target(output)
    with tempfile.TemporaryDirectory(dir=mac.staging_parent(output)) as folder:
        app = Path(folder) / check.APP
        stage(parent, review, app)
        check_resources(app)
        mac.seal(app, compact=True)
        return mac.publish(app, output, compact=True)


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for arg in ("parent", "review", "output"):
        cli.add_argument("--" + arg, type=Path, required=True)
    try:
        result = build(**vars(cli.parse_args()))
    except (ValueError, OSError) as err:
        cli.error(str(err))
    print(result["sha256"])
