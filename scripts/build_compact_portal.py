"""Build an OS-specific private portal trial with its offline dependencies and comparison tool."""
from argparse import ArgumentParser
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import BadZipFile, ZipFile, ZipInfo, ZIP_DEFLATED, ZIP_STORED

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_cohort_receiving as kit
from scripts.institution_packages import digest, require
from scripts.institution_receiving import receive
from scripts.installed_portal import baseline
from scripts.portal_compact import catalog, profile, guide
from scripts.portal_inventory import medium
from scripts.portal_update import ops_release as release
from scripts.portal_update import menu_release

SCRIPTS = ROOT / "scripts"
MODULES = {"__main__.py": "portal_compact/main.py", "receive.py": "institution_receiving/receive.py",
           "verifier.py": "delivery_signature/verify.py", "scan.py": "installed_portal/scan.py"}


def encode(data):
    return (json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()


def sums(pins):
    return "".join(f"{pins[name]}  {name}\n" for name in sorted(pins)).encode("ascii")


def archive(files):
    stream = BytesIO()
    with ZipFile(stream, "w") as z:
        for path, raw in sorted(files.items()):
            entry = ZipInfo(path, (2026, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100600 << 16
            if path.endswith((".zip", ".whl", ".tgz", ".gz", ".pyz")):
                z.writestr(entry, raw, compress_type=ZIP_STORED)
            else:
                z.writestr(entry, raw, compress_type=ZIP_DEFLATED, compresslevel=9)
    return stream.getvalue()


SUPPORTED_RELEASES = (51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61)


def select_release(number):
    if number == 51:
        return release
    if number == 52:
        return menu_release
    if number == 53:
        from scripts.portal_update import access_release
        return access_release
    if number == 54:
        from scripts.portal_update import fit_release
        return fit_release
    if number == 55:
        from scripts.portal_update import account_release
        return account_release
    if number == 56:
        from scripts.portal_update import start_release
        return start_release
    if number == 57:
        from scripts.portal_update import session_release
        return session_release
    if number == 58:
        from scripts.portal_update import board_release
        return board_release
    if number == 59:
        from scripts.portal_update import refresh_release
        return refresh_release
    if number == 60:
        from scripts.portal_update import field_release
        return field_release
    if number == 61:
        from scripts.portal_update import ide_release
        return ide_release
    raise ValueError("지원하지 않는 설치본입니다.")


def bind_literal(data, old, new):
    """Specialize one pinned source literal without changing archived .51 bytes."""
    old_literal = json.dumps(old).encode("ascii")
    require(data.count(old_literal) == 1, "도구의 배포판 고정값을 확인하세요.")
    return data.replace(old_literal, json.dumps(new).encode("ascii"))


def make_tool(manifest, rows, *, version=release.VERSION):
    modules = {name: kit._read(SCRIPTS / path, 96 << 10) for name, path in MODULES.items()}
    modules["__main__.py"] = bind_literal(modules["__main__.py"], release.VERSION, version)
    for name, code in modules.items():
        compile(code, name, "exec")
    tool = archive({**modules, "reference.json": encode(rows), "pin.txt": digest(manifest).encode()})
    require(len(tool) <= 2 << 20, "설치 도구의 크기가 한도를 초과했습니다.")
    launcher = kit._read(SCRIPTS / "portal_compact/prepare.py", 32 << 10)
    require(launcher.count(b"@TOOL_SHA256@") == 1, "설치 도구의 지문 위치를 확인하세요.")
    return {"tool.pyz": tool, "prepare.py": launcher.replace(b"@TOOL_SHA256@", digest(tool).encode())}


def package(source, key, raw, server, *, release=release):
    edition, target = key.split("/")
    tarball, core, npm, python = server
    packages, picked, omitted, selected, rows = profile.select(source, key, raw, core, npm, python)
    review, notices = profile.evidence(source, key, selected, picked, release=release)
    summary = dict(release=release.VERSION, edition=edition, target=target, included=len(picked),
                   saved_bytes=sum(r["size"] for r in omitted), review_count=len(review["rows"]))
    files = {"server.tar.gz": tarball, "packages.zip": archive(packages),
             "NOTICES.txt": notices, "review.json": encode(review),
             "START.html": guide.render({**summary, "rows": review["rows"]}),
             "README.md": kit._read(SCRIPTS / "portal_compact/README.md", 32 << 10).replace(
                 profile.release.VERSION.encode(), release.VERSION.encode())}
    manifest = dict(schema="autograde.compact-portal.v1", **summary, **profile.FLAGS,
                    packages=picked, omitted=omitted, original_packages_sha256=digest(raw),
                    previous_reference_sha256=profile.scan.REFERENCE, wheel_sha256=release.WHEEL,
                    files={name: dict(sha256=digest(blob), size=len(blob)) for name, blob in files.items()})
    files["manifest.json"] = encode(manifest)
    files.update(make_tool(files["manifest.json"], rows, version=release.VERSION))
    files["SHA256SUMS"] = sums({name: digest(blob) for name, blob in files.items()})
    result = archive(files)
    summary.update(sha256=digest(result), size=len(result), before_bytes=len(raw),
                   after_bytes=len(files["packages.zip"]), checked_files=sum(len(r["files"]) for r in rows),
                   notice_count=review["notice_count"])
    return result, summary


def build(media, trials, output, *, target=None, edition=None, check=False, release_number=51):
    release = select_release(release_number)
    media, trials, output = (p.absolute() for p in (media, trials, output))
    require(target in (None, *profile.TARGETS) and edition in (None, *release.ARCHIVES),
            "판과 운영체제를 확인하세요.")
    source = profile.previous(media)
    servers = {e: profile.server(trials, e, release=release) for e in release.ARCHIVES if not edition or e == edition}
    wanted = {e + "/" + t for e in servers for t in profile.TARGETS if not target or t == target}
    results = {}
    require(not output.is_relative_to(trials), "서버 원본 밖의 새 폴더를 사용하세요.")
    with receive.destination(None if check else output, trials) as stage:
        for key, _, raw in medium.packages(media, baseline.VERSION):
            if key not in wanted:
                continue
            wanted.remove(key)
            data, row = package(source, key, raw, servers[key.split("/")[0]], release=release)
            name = f"Autograde-Compact-{key.replace('/', '-')}.zip"
            if stage:
                receive._write(stage / name, data)
            else:
                require(digest(kit._read(output / name, 160 << 20)) == row["sha256"],
                        f"{name}과 다시 만든 파일이 다릅니다.")
            results[name] = row
            del data
        require(not wanted and results, "요청한 설치본이 누락되었습니다.")
        start = catalog.render(results, version=release.VERSION)
        listing = sums({k: r["sha256"] for k, r in results.items()} | {"START.html": digest(start)})
        if stage:
            receive._write(stage / "START.html", start)
            receive._write(stage / "SHA256SUMS", listing)
        else:
            receive._directory(output, {"SHA256SUMS", "START.html", *results})
            require(kit._read(output / "START.html", 128 << 10) == start, "설치본 선택 화면이 다릅니다.")
            require(kit._read(output / "SHA256SUMS", 4096) == listing, "외부 파일 목록이 다릅니다.")
    return dict(release=release.VERSION, results=results, checked=check, start_sha256=digest(start),
                checksums_sha256=digest(listing), **profile.FLAGS)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("media", "trials", "output"):
        p.add_argument("--" + name, type=Path, required=True)
    p.add_argument("--edition", choices=tuple(release.ARCHIVES))
    p.add_argument("--target", choices=profile.TARGETS)
    p.add_argument("--check", action="store_true")
    p.add_argument("--release", dest="release_number", type=int, choices=SUPPORTED_RELEASES, default=51)
    os.umask(0o077)
    try:
        print(encode(build(**vars(p.parse_args()))).decode(), end="")
    except (OSError, ValueError, BadZipFile, KeyError, RuntimeError) as exc:
        p.exit(1, f"설치본 준비 중단 · {exc}\n")
