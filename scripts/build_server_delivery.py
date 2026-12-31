"""Publish the verified installer, server and offline operator together, one ZIP per profile."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_cohort_receiving as files
from scripts import build_server_setup as setup, build_server_operations as operations
from scripts.build_compact_portal import SUPPORTED_RELEASES, archive, select_release, sums
from scripts.institution_packages import digest, require
from scripts.institution_receiving import receive
from scripts.portal_compact import catalog, guide, profile
from scripts.portal_setup import page, operator_page
from scripts.portal_update import menu_release as release


class Pages:
    style = """
.workflows{display:grid;grid-template-columns:1fr 1fr;gap:6px;padding:5px;margin-bottom:16px;
  border:1px solid var(--line);border-radius:9px;background:var(--card)}
.workflows>*{display:grid;min-height:46px;place-items:center;border-radius:5px;
  text-decoration:none;font-weight:650;color:var(--text);font-size:15px}
.workflows [aria-current]{background:var(--tint);color:var(--accent);box-shadow:inset 0 -3px var(--accent)}
.field select:disabled{color:var(--ink);background:var(--tint);opacity:1;appearance:none}
"""

    def __init__(self, edition, target):
        self.target_field = self.fixed("target", "운영체제와 CPU", target, guide._TARGET,
                                       "다른 장비는 해당 장비용 ZIP을 받으세요.")
        self.edition_field = self.fixed("edition", "계정 연동", edition, guide._EDITION,
                                        "Google 연결 설정은 별도로 진행하세요." if edition == "google"
                                        else "포털 계정과 수강 명단을 사용합니다.")

    @staticmethod
    def fixed(field, title, key, labels, hint):
        label = labels[key]
        control = f'<select disabled><option value="{key}" selected>{label}</option></select>'
        return page._field(field, title, hint, control=control)

    def links(self, current):
        parts = []
        for path, label in [("START.html", "서버 설치"), ("OPERATE.html", "점검·복원")]:
            if current == path:
                parts.append(f'<span aria-current="page">{label}</span>')
            else:
                parts.append(f'<a href="{path}" target="_blank" rel="noopener" '
                             f'aria-label="{label} 새 창">{label} ↗</a>')
        return '<div class="workflows" role="navigation" aria-label="서버 업무">' + ''.join(parts) + '</div>'


def guide_for(source, name, *, release=release):
    text = setup.bundled_guide(source, name, release.VERSION).decode()
    text = text.replace("설치 도구 ZIP", "통합 ZIP").replace("운영 도구 ZIP", "통합 ZIP")
    return text.replace("예를 들어 Mac 표준판은 `Autograde-Compact-standard-macos-arm64.zip`입니다. ",
                        "이 폴더에는 이미 해당 서버 ZIP과 설치·운영 도구가 있습니다. ").encode()


def commands(release_number=52):
    # No local secrets, profiles, installer logs or user-selected files in the payload.
    release = select_release(release_number)
    setup_cmd, ops_cmd = setup.tool(release_number), operations.tool(release_number)
    require(digest(setup_cmd) == release.SETUP_PIN and digest(ops_cmd) == release.OPERATIONS_PIN,
            "검증한 설치·운영 명령이 필요합니다.")
    return {setup.TOOL: setup_cmd, operations.TOOL: ops_cmd,
            "README.md": guide_for("README.md", "START.html", release=release),
            "OPERATE.md": guide_for("OPERATE.md", "OPERATE.html", release=release)}


def assemble(kits, pins, common, edition, target, *, release=release):
    screens = Pages(edition, target)
    name = f"Autograde-Compact-{edition}-{target}.zip"
    original = files._read(kits / name, 160 << 20)
    require(digest(original) == pins[name], "서버 원본 ZIP 지문이 다릅니다.")
    with ZipFile(BytesIO(original)) as z:
        manifest = json.loads(z.read("manifest.json"))
        require((manifest["edition"], manifest["target"], manifest["release"]) == (edition, target, release.VERSION)
                and manifest["files"]["server.tar.gz"]["sha256"] == release.ARCHIVES[edition]
                and manifest["wheel_sha256"] == release.WHEEL, "설치 대상과 프로그램이 일치하지 않습니다.")
        documents = {k: z.read(k) for k in ("NOTICES.txt", "review.json")}
    payload = {**common, **documents, name: original, "START.html": page.render(release.VERSION, package=screens),
               "OPERATE.html": operator_page.render(release.VERSION, package=screens)}
    hashes = {k: digest(v) for k, v in payload.items()}
    payload["SHA256SUMS"] = sums(hashes)
    raw = archive(payload)
    return raw, dict(release=release.VERSION, edition=edition, target=target, size=len(raw),
                     sha256=digest(raw), files=hashes, review_count=manifest["review_count"])


def build(kits, output, *, edition=None, target=None, check=False, release_number=52):
    require(release_number in SUPPORTED_RELEASES[1:], "통합 설치본의 판을 확인하세요.")
    release = select_release(release_number)
    kits, output = kits.absolute(), output.absolute()
    require(edition in (None, *guide._EDITION) and target in (None, *guide._TARGET),
            "지원 장비와 판을 지정하세요.")
    listing = files._read(kits / "SHA256SUMS", 4096)
    require(sha256(listing).hexdigest() == release.SUMS_PIN, "전체 원본 지문 목록이 다릅니다.")
    pins = {n: p for p, n in (line.split("  ") for line in listing.decode("ascii").splitlines())}
    common = commands(release_number)
    results = {}
    with receive.destination(None if check else output, kits) as stage:
        def emit(name, raw):
            if stage:
                receive._write(stage / name, raw)
            else:
                require(files._read(output / name, 160 << 20) == raw, "원본과 다시 생성한 파일이 다릅니다.")
        for kind in ([edition] if edition else guide._EDITION):
            for device in ([target] if target else guide._TARGET):
                name = f"Autograde-Server-{release.VERSION}-{kind}-{device}.zip"
                data, results[name] = assemble(kits, pins, common, kind, device, release=release)
                emit(name, data)
                del data
        start = catalog.render(results, version=release.VERSION, combined=True)
        emit("START.html", start)
        checks = sums({k: r["sha256"] for k, r in results.items()} | {"START.html": digest(start)})
        emit("SHA256SUMS", checks)
        if check:
            receive._directory(output, {"START.html", "SHA256SUMS", *results})
    return dict(release=release.VERSION, checked=check, results=results, start_sha256=digest(start),
                checksums_sha256=digest(checks), **profile.FLAGS)


if __name__ == "__main__":
    p = ArgumentParser(allow_abbrev=False, description=__doc__)
    p.add_argument("--kits", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--edition", choices=tuple(guide._EDITION))
    p.add_argument("--target", choices=tuple(guide._TARGET))
    p.add_argument("--check", action="store_true")
    p.add_argument("--release", dest="release_number", type=int, choices=SUPPORTED_RELEASES[1:], default=52)
    os.umask(0o077)
    try:
        print(json.dumps(build(**vars(p.parse_args())), sort_keys=True, indent=2))
    except (OSError, KeyError, BadZipFile, ValueError, RuntimeError) as exc:
        p.exit(1, f"기관 설치본 준비 중단 · {exc}\n")
