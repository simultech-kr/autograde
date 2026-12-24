"""Verify *manifest* origin for two IDE 0.5.34 packages, without changing their notice counts.

Read only the pinned Git objects, archives and review. Never load code from those
inputs. A repository-level notice is evidence for review, not a license decision.
"""
from __future__ import annotations

import argparse
from hashlib import sha1, sha256
from html import escape
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import zipfile

_old_path = sys.path[:]
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    from delivery_ides import MAC, REVIEW, _members, _pinned
    from build_python_review import IDE_PINS
finally:
    sys.path[:] = _old_path

UPSTREAM = "2d0b7506a36c1d6db9a466440131a8e01eab2289"
ROOTS = ("LICENSE.txt", "ThirdPartyNotices.txt")
# Hash of the sorted lines '<sha256>  <upstream path>\n' for only the 91
# built-in manifests without a directly associated notice in this release.
MANIFEST_PIN = "dd1c4702b640aec7c1f20154eaeff7db87d4b992a18d78190286c26efc99c8de"
LINUX = "linux-0.5.34/Autograde-IDE-0.5.34-linux-x64.tar.gz"
PACKAGES = {
    "macos-native": (MAC, "Autograde IDE.app/", "Contents/Resources/editor/app/"),
    "linux-native": (LINUX, "Autograde-IDE-0.5.34-linux-x64/", "editor/app/"),
}
BUILTIN = re.compile(r"extensions/[a-z0-9_-]+/(?:server/)?package\.json")
LIMIT = 256 << 10
# Separate the reviewed privacy rebuild from the original R9.2 kit. Its Linux
# archive and VSIX are unchanged. Do not accept a rebuilt ZIP with the old report.
REBUILD = {
    MAC: "56ecd9c76a2c8d15bf1ba856c8bd41fb84a412e4fa35558c4739671c92341054",
    REVIEW: "b800171310d82ee9fa9751662b15b802561b648227f475d240769ed2cc601caa",
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def git_objects(source, paths):
    """Read regular blobs at the fixed commit, ignoring staged and working files."""
    require((source / ".git").is_dir(), "Code-OSS Git 저장소를 확인하세요.")
    require(set(ROOTS) <= set(paths) and all(BUILTIN.fullmatch(p) or p in ROOTS for p in paths),
            "Git 경로를 확인하세요.")
    return _read_blobs(source, paths, LIMIT)


def _read_blobs(source, paths, limit):
    """Read the caller's allowlisted paths at UPSTREAM without a working tree checkout."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="", GIT_TERMINAL_PROMPT="0")

    def git(*args, data=b""):
        return subprocess.run(["git", "--no-replace-objects", "--literal-pathspecs", "--git-dir",
                               str(source / ".git"), *args], input=data, capture_output=True,
                              check=True, timeout=45, env=env).stdout

    listing = git("ls-tree", "-l", "-z", UPSTREAM, "--", *sorted(paths))
    blobs = {}
    for item in listing.rstrip(b"\0").split(b"\0"):
        meta, name = item.split(b"\t")
        mode, kind, oid, size = meta.split()
        key = name.decode("ascii")
        require(key in paths and key not in blobs and mode == b"100644" and kind == b"blob"
                and re.fullmatch(rb"[a-f0-9]{40}", oid) and 0 < int(size) <= limit, "Git 파일 형식 오류")
        blobs[key] = (oid, size)
    require(blobs.keys() == set(paths), "Git 원본에 필요한 파일이 없습니다.")
    raw = git("cat-file", "--batch", data=b"".join(oid + b"\n" for oid, _ in blobs.values()))
    result = {}
    pos = 0
    for name, (oid, size) in blobs.items():
        head = oid + b" blob " + size + b"\n"
        require(raw.startswith(head, pos), "Git 개체 정보가 다릅니다.")
        pos += len(head)
        content = raw[pos:pos + int(size)]
        pos += int(size)
        # Git's SHA-1 object IDs are checked in addition to the SHA-256 pins.
        require(raw[pos:pos + 1] == b"\n" and
                sha1(b"blob " + size + b"\0" + content, usedforsecurity=False).hexdigest() == oid.decode(),
                "Git 파일 내용이 다릅니다.")
        result[name] = content
        pos += 1
    require(pos == len(raw), "요청하지 않은 Git 개체가 있습니다.")
    return result


def _select(platform, prefix):
    rows = platform["components"]
    missing = [row for row in rows if not row["notice_paths"]]
    selected, others = {}, []
    for row in missing:
        manifest = row.get("manifest", "")
        name = manifest.removeprefix(prefix)
        if (not manifest.startswith(prefix) or not BUILTIN.fullmatch(name)
                or row["declarations"] != ["MIT"]):
            others.append(row["ref"])
            continue
        require(row["ref"] == "package:" + manifest and name not in selected
                and re.fullmatch("[0-9a-f]{64}", row["manifest_sha256"]), "설치 위치 또는 검사값 오류")
        selected[name] = row
    lines = "".join(selected[name]["manifest_sha256"] + "  " + name + "\n" for name in sorted(selected))
    require(digest(lines.encode()) == MANIFEST_PIN, "내장 구성요소 검사 목록이 다릅니다.")
    return selected, dict(components=len(rows), directly_linked=len(rows) - len(missing),
                          without_direct=len(missing), upstream_candidates=len(selected),
                          outside_selection=len(others), outside_refs=sorted(others))


def compare(files, source, rows, notice_hashes):
    """Compare both directions. The ONLY newline exception is for the root notices."""
    require(files.keys() == source.keys() == rows.keys() | set(ROOTS), "원본 대조 경로가 다릅니다.")
    for path, row in rows.items():
        raw = files[path]
        require(raw == source[path] and digest(raw) == row["manifest_sha256"], "내장 구성요소 원본 불일치")
        package = json.loads(raw)
        require((package["name"], package["version"], package["license"]) ==
                (row["name"], row["version"], "MIT"), "내장 구성요소 선언 불일치")
    notices = {}
    for name in ROOTS:
        data, original = files[name], source[name]
        require(digest(data) == notice_hashes[name] and data.replace(b"\r\n", b"\n") == original,
                "상위 프로젝트 고지 원본 불일치")
        notices[name] = dict(git_sha256=digest(original), package_sha256=digest(data),
                             match="exact" if data == original else "crlf_to_lf")
    return notices


def inspect(source, directory, *, mac_rebuild=None):
    pins = IDE_PINS if mac_rebuild is None else {**IDE_PINS, **REBUILD}
    review = (mac_rebuild or directory) / REVIEW
    _pinned(review, pins[REVIEW], 8 << 20)
    raw = review.read_bytes()
    require(digest(raw) == pins[REVIEW], "검토 파일이 변경되었습니다.")
    report = json.loads(raw)
    require(report["schema"] == "autograde.classroom-package-review.v1"
            and report["extension"] == "0.5.34" and not report["license_review_complete"]
            and not report["deployment_ready"], "기존 검토 상태를 확인하세요.")
    result = dict(schema="autograde.builtin-origin.v1", ide_version=report["extension"],
                  review_sha256=digest(raw), upstream_commit=UPSTREAM, manifest_set_sha256=MANIFEST_PIN,
                  scope="manifest_and_root_notices_only", license_review_complete=False,
                  deployment_ready=False, platforms={})
    original = None
    for key, (filename, top, prefix) in PACKAGES.items():
        platform = report["platforms"][key]
        require(platform["archive_sha256"] == pins[filename], "이전 검토 대상과 설치 파일이 다릅니다.")
        rows, summary = _select(platform, prefix)
        if original is None:
            original = git_objects(source, rows.keys() | set(ROOTS))
            result["manifests"] = [
                dict(path=name, name=rows[name]["name"], version=rows[name]["version"],
                     sha256=digest(original[name])) for name in sorted(rows)
            ]
        path = (mac_rebuild if mac_rebuild and filename == MAC else directory) / filename
        _pinned(path, pins[filename], 1 << 30)
        members = _members(path, top + prefix, {name: LIMIT for name in original})
        _pinned(path, pins[filename], 1 << 30)
        notices = compare({name: members[name] for name in original}, original, rows,
                          {name: platform["notice_sha256"][prefix + name] for name in ROOTS})
        result["platforms"][key] = dict(summary, archive_sha256=pins[filename],
                                       manifest_prefix=prefix, root_notices=notices)
    return result, {name: original[name] for name in ROOTS}


def render(report, originals):
    """All content is local text. There is no network, JS, or external asset."""
    cards, proof = [], []
    for label, key in (("macOS · arm64", "macos-native"), ("Ubuntu · x64", "linux-native")):
        p = report["platforms"][key]
        cards.append(f"""<article><h2>{label}</h2>
<strong>직접 연결 없음 {p['without_direct']}개</strong>
<p>상위 고지 후보 {p['upstream_candidates']}개 · 대조 범위 밖 {p['outside_selection']}개</p>
<small>전체 {p['components']:,}개 중 직접 연결 {p['directly_linked']:,}개</small></article>""")
        proof.append(f"<details><summary>{label} · 원본 대조와 범위 밖 목록</summary>"
                     f"<p>설치 파일 SHA-256<br><code>{escape(p['archive_sha256'])}</code></p>"
                     f"<p>아래 경로의 시작 위치 <code>{escape(p['manifest_prefix'])}</code></p>")
        for name in ROOTS:
            n = p["root_notices"][name]
            match = "바이트 일치" if n["match"] == "exact" else "줄바꿈 변환 후 일치 (CRLF → LF)"
            proof.append(f"<p><b>{name}</b> · {match}<br>패키지 SHA-256<br>"
                         f"<code>{escape(n['package_sha256'])}</code></p>")
        proof.append("<h3>직접 연결이 없고 이번 대조에서 제외한 항목</h3><pre>"
                     + escape("\n".join(p["outside_refs"])) + "</pre></details>")
    items = "".join(f'<details><summary>{escape(row["path"])}</summary>'
                    f'<p>{escape(row["name"])} · {escape(row["version"])} · MIT 선언<br>'
                    f'SHA-256 <code>{escape(row["sha256"])}</code></p></details>'
                    for row in report["manifests"])
    notices = "".join(f'<details><summary>{key}</summary><p>Git 원문 SHA-256<br>'
                      f'<code>{digest(originals[key])}</code></p><pre>{escape(originals[key].decode())}'
                      '</pre></details>' for key in ROOTS)
    return ("""<!doctype html><html lang="ko"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline';base-uri 'none';form-action 'none'">
<title>Autograde · IDE 내장 구성요소 출처</title>
<style>
:root{color-scheme:light dark;--ink:#152e4f;--dim:#445978;--line:#ccd8e6;--accent:#154c9c;--wash:#f0f6ff}
@media(prefers-color-scheme:dark){:root{--ink:#e7f0fc;--dim:#c4d5ee;--line:#425575;--accent:#b7d3ff;--wash:#1d3048}}
*{box-sizing:border-box}body{margin:0;font:16px/1.6 system-ui,sans-serif;color:var(--ink);overflow-wrap:anywhere}
main{width:min(94%,960px);margin:32px auto 80px}h1,h2,h3{line-height:1.3}
h1{font-size:clamp(26px,4vw,36px);letter-spacing:-.03em;margin:.4em 0}
h2{font-size:21px;margin:1.5em 0 .5em}article h2{margin-top:0;font-size:17px}
article{border:1px solid var(--line);border-radius:12px;padding:16px;background:var(--wash)}
strong{font-size:21px;display:block;color:var(--accent)}small{color:var(--dim);font-size:14px}
section{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(340px,100%),1fr));gap:12px}
details{border-bottom:1px solid var(--line)}summary{padding:12px 2px;cursor:pointer;color:var(--accent)}
summary:focus-visible{outline:3px solid var(--accent)}code,pre{font-size:14px;white-space:pre-wrap}
pre{max-height:50vh;overflow:auto;background:var(--wash);padding:12px}p{margin:10px 0 16px}
</style><main><small>Autograde IDE 0.5.34 · 배포 검토 보조 자료</small>
<h1>내장 구성요소의 출처 확인</h1>
<p>각 설치본의 동일한 위치에서 찾은 고지 파일은 기존 직접 연결 수에 포함됩니다.
별도로 Code-OSS 원본과 일치한 내장 확장 및 언어 서버의 package.json을 찾아 상위 프로젝트 고지를 함께 표시했습니다.</p>
<section>""" + "".join(cards) + """</section>
<p><b>검토 필요</b> · 상위 고지 후보는 직접 연결 수를 바꾸지 않습니다.
실행 코드 전체의 동일성, 개별 구성요소에 대한 고지 적용 여부와 재배포 권한은 별도로 확인하세요.</p>
<h2>Code-OSS 저장소의 고지 원문</h2>
<p>microsoft/vscode · 커밋 <code>""" + escape(report["upstream_commit"]) + """</code></p>"""
            + notices + "<h2>설치본별 확인</h2>" + "".join(proof)
            + '<h2>두 설치본과 Git 원본이 일치한 package.json</h2>'
            + '<p>경로를 펼치면 이름과 버전, 세 파일에 공통인 SHA-256이 보입니다.</p>'
            + items + "</main></html>\n").encode()


def build(source, directory, output):
    require(not os.path.lexists(output), "결과를 저장할 새 폴더를 지정하세요.")
    report, originals = inspect(source, directory)
    data = (json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    files = {"report.json": data, "index.html": render(report, originals)}
    hashes = {name: digest(content) for name, content in files.items()}
    files["SHA256SUMS"] = "".join(pin + "  " + name + "\n" for name, pin in hashes.items()).encode()
    output.mkdir(mode=0o700)
    for name, content in files.items():
        with (output / name).open("xb") as f:
            f.write(content)
    return dict(files=hashes, matched_per_platform=len(report["manifests"]), deployment_ready=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("source", "ide-dir", "output"):
        parser.add_argument("--" + arg, required=True, type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(build(args.source, args.ide_dir, args.output)))
    except (OSError, ValueError, TypeError, KeyError, tarfile.TarError, zipfile.BadZipFile,
            subprocess.SubprocessError) as exc:
        parser.exit(1, f"검증 중단 ({type(exc).__name__}). 원본 Git 개체, 고정된 IDE 설치본과 새 출력 경로를 확인하세요.\n")
