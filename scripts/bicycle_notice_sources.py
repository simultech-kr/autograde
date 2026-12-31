"""Read-only, offline supplement for ten unresolved web notice rows in bicycle deliveries.

The evidence is deliberately separate from the delivery and its notice count. An
original package declaration, a repository license or a later text can help the
reviewer but none is automatically promoted to a complete bundled notice.
"""
from __future__ import annotations

import argparse
from base64 import b64encode
from hashlib import sha512
from io import BytesIO
import json
from pathlib import Path
import stat
import sys
import tarfile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_bicycle_review as delivery
from scripts import verify_bicycle_delivery as check
from scripts.build_bicycle_review import digest, encode, require

INPUTS = Path(__file__).resolve().parent / "distribution_inputs/bicycle-notices"
INPUT_PINS = {
    "next-font-package.json": "2f42225c5455a41318fa97385a140887ac297ce3644aaab39a0e934638dab192",
    "npm-receipts.json": "641f19395ff16643c03844b721bf9c8b929b4c19e8250d9b68e2fbcad7e4cbfe",
}
REPORT_PINS = {
    ("1.7.0", "R10.49.38"): "cf81edbce3bd61996557b599c00be8b49cb1fe63596931264a20c44789f8d2e9",
    ("1.8.0", "R10.49.39"): "e436de21feb2ee5d420bbf0bc6c63bb5e3d252df479a7501ac1fdf402acff08d",
    ("1.9.0", "R10.49.40"): "7d94f03d98e31b5f786353daa259ec8432bca29046f4d4af7ff5b7dd1f97e415",
    ("1.10.0", "R10.49.41"): "4a117c86c6fab48f8b0fb7f266555c60db53743b2381a54e1fd2c0ee73e4612a",
    ("1.11.0", "R10.49.43"): "edd3914e889fa4ce5d94acd40a0aad84e4b0076ae141a0d127a0c4a15ab38832",
    ("1.12.0", "R10.49.44"): "036b98529d6328788f6d5c22c9dfcf62a126919aaffadab1d98e2a6d71f9cf77",
}
NEXT = "https://raw.githubusercontent.com/vercel/next.js/54b876b6b161b0ecda19562eb264bec637e60d6d/"
NEXT_LICENSE = "ee765244e2d59f5234d474f62e0766fa0c8b99af967fdd4c0cb8dcb0c76ea224"
NEXT_TGZ = "954cc114e2e4f57464f6d2f6640ec9b7a8e493ad4373c692b2d37d135da2806a"
NEXT_PATH = "next/dist/compiled/"
WEB = delivery.APP_SOURCE + "web/"
MODULES = WEB + "node_modules/"
# IDs, targets, evidence and open status of the ten reviewed entries, never supplied by the caller.
ROWS = "b6ec65f7b6b7938f3a835cdfa4eb777e87cc927d5ba6bd9f827169d336a0cfa8"
SOURCES = {"client-only": "client-only", "server-only": "server-only",
           "unistore": "unistore", "@next/font": "font-build"}
MARKER = "배포 파일 세 개에서 MIT 선언만 확인했습니다. 저작권자와 해당 버전에 적용할 고지 원문을 확인하세요."
FOLLOW_UP = {
    "client-only": MARKER,
    "server-only": MARKER,
    "unistore": "3.4.1 README에 Jason Miller의 저작권 표시와 MIT 링크가 있습니다. 이 버전의 고지 전문을 확인하세요.",
    "@next/font": "Next.js 루트 원문과 빌드 출처를 확인했습니다. 내장 fontkit 2.0.2와 dfa 1.2.0을 포함해 "
                  "묶인 코드에 적용할 고지 범위를 확인하세요.",
}


def _read(path, expected):
    require(check.fingerprint(path) == expected, "자료 지문이 다릅니다.")
    data = path.read_bytes()
    require(digest(data) == expected, "읽는 중 자료가 변경됐습니다.")
    return data


def _inputs():
    require(check.files_under(INPUTS) == INPUT_PINS.keys(), "원본 자료 목록이 다릅니다.")
    return {name: _read(INPUTS / name, pin) for name, pin in INPUT_PINS.items()}


def verify_archives(folder: Path):
    """Replay the five pinned npm observations using a local tarball cache. No extraction."""
    require(stat.S_ISDIR(folder.lstat().st_mode), "npm 원본 폴더를 확인하세요.")
    receipts = json.loads(_inputs()["npm-receipts.json"])
    for name, record in receipts.items():
        filename = f"{name}-{record['version']}.tgz"
        raw = _read(folder / filename, record["sha256"])
        require(record["integrity"] == "sha512-" + b64encode(sha512(raw).digest()).decode()
                and record["url"] == f"https://registry.npmjs.org/{name}/-/{filename}", "npm 원본 불일치")
        files = {}
        with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as archive:
            for item in archive:
                key = check.relative(item.name.removeprefix("package/"))
                require(item.isfile() and item.name == "package/" + key and key not in files,
                        "npm 파일 경로 오류")
                files[key] = digest(archive.extractfile(item).read())
            meta = json.loads(archive.extractfile("package/package.json").read())
        require(len(files) == record["members"] and digest(encode(files)) == record["listing_sha256"]
                and files["package.json"] == record["metadata_sha256"]
                and files.get("README.md") == record["readme_sha256"]
                and (meta["name"], meta["version"], meta["license"]) == (name, record["version"], "MIT"),
                "npm 구성 또는 선언 불일치")
    return len(receipts)


def _scope(report):
    pins = report["pinned_inputs"]
    pair = pins["mac"], pins["institution"]
    versions = report["mac_version"], report["release"]
    require(REPORT_PINS.get(versions) == digest(encode(report))
            and check.PAIRS.get(pair) == versions and pins["reference"] == check.REFERENCE
            and report["schema"] == "autograde.bicycle-review.v1"
            and report["production_approved"] is False and report["license_review_complete"] is False,
            "검토 자료 버전 또는 검토 상태가 다릅니다.")
    rows = [row for row in report["components"] if row["name"] in SOURCES]
    require(digest(encode(rows)) == ROWS and len({r["id"] for r in report["components"]})
            == len(report["components"]), "검토 대상 열 건 또는 식별자가 달라졌습니다.")
    require([r["evidence"] for r in report["components"] if r["group"] == "npm" and r["name"] == "next"
             and r["version"] == "16.4.6"] == [NEXT_TGZ], "Next.js 원본 불일치")
    return rows


def _compare_subtree(app, prefix, source):
    # The Mac runtime omits type declarations and maps, and ships the remaining files unchanged.
    expected = {key: value for key, value in source.items()
                if not key.endswith((".map", ".d.ts", ".d.mts", ".d.cts"))}
    actual = {key.removeprefix(prefix): value for key, value in app.items() if key.startswith(prefix)}
    require(expected and actual == expected, "Mac 내장 웹 파일의 내용 또는 목록이 다릅니다.")
    return len(expected)


def collect(report: dict, reference: Path, mac: Path):
    """Return a review-only document and the complete set of sidecar files in memory."""
    rows = _scope(report)
    pins = report["pinned_inputs"]
    ref = check.verify_folder(reference, check.REFERENCE)
    known = check.verify_folder(mac, pins["mac"], omit_app=True)
    require(known[check.ZIP] == report["artifacts"]["mac-app"], "Mac 원본 불일치")
    app = check.compare_app(mac, check.SIZES[report["mac_version"], report["release"]].mac)
    web = mac / check.APP / WEB
    files = _inputs()
    receipts = json.loads(files["npm-receipts.json"])
    metadata = json.loads(files["next-font-package.json"])
    lock = json.loads(_read(web / "package-lock.json", app[WEB + "package-lock.json"]))["packages"]
    require(lock["node_modules/client-only"]["integrity"] == receipts["client-only"]["integrity"]
            and lock["node_modules/next"]["version"] == metadata["version"] == "16.4.6"
            and metadata["devDependencies"]["fontkit"] == receipts["fontkit"]["version"],
            "웹 빌드 입력 불일치")
    files["next-root-license.md"] = _read(web / "node_modules/next/license.md", NEXT_LICENSE)

    def attach(path):
        files[path] = _read(reference / path, ref[path])
        return files[path]

    cases = []
    for name, key in SOURCES.items():
        path = f"web/web/{key}.json"
        source = json.loads(attach(path))
        require(source["parent_sha256"] == NEXT_TGZ and source["review_required"] is True,
                "내장 모듈 검토 근거가 다릅니다.")
        parts = [r for r in rows if r["name"] == name]
        compiled = source["compiled_files"]
        count = _compare_subtree(app, MODULES + NEXT_PATH + name + "/", compiled)
        for part in parts:
            expected = (receipts[name]["sha256"] if part["group"] == "npm" else compiled["package.json"])
            require(part["evidence"] == expected, "배포 항목과 참조 근거 불일치")
        origin = source["sources"][0]
        if name != "@next/font":
            npm = receipts[name]
            require(origin["url"] == npm["url"] and npm["sha256"] == origin["sha256"]
                    and npm["version"] == parts[0]["version"], "npm 출처 불일치")
            if name == "client-only":
                count += _compare_subtree(app, MODULES + name + "/", compiled)
            if name == "unistore":
                attach("web/web/unistore/declaration-3.4.1.txt")
            else:
                require(digest(encode(compiled)) == npm["listing_sha256"], "npm 마커 파일 불일치")
        else:
            require(origin["url"] == NEXT + "packages/font/package.json"
                    and origin["sha256"] == digest(files["next-font-package.json"])
                    and source["fontkit"]["sha256"] == compiled["dist/fontkit/index.js"],
                    "글꼴 모듈 빌드 출처 불일치")
            for dep in ("fontkit", "dfa"):
                receipt = receipts[dep]
                coord = dep + "@" + receipt["version"]
                require(source["origins"][coord]["archive"] == receipt["sha256"] and
                        source["fontkit"]["packages"][coord]["integrity"] == receipt["integrity"],
                        "글꼴 모듈 의존성 불일치")
            for attachment in source["attachments"].values():
                attach("web/" + check.relative(attachment))
            later = json.loads(attach("web/fontkit/provenance.json"))
            require(later["release_notice_confirmed"] is False and
                    digest(attach("web/fontkit/LICENSE-later.txt")) == later["comparison"]["notice_sha256"],
                    "후속 버전 참조 자료 불일치")
        cases.append(dict(name=name, version=parts[0]["version"], reference=path, origin=origin,
                          matched_mac_files=count, review_required=True, action=FOLLOW_UP[name],
                          rows=[{k: p[k] for k in ("id", "group", "targets", "evidence")} for p in parts]))

    supplement = dict(schema="autograde.bicycle-notice-sources.v1", production_approved=False,
                      license_review_complete=False, resolved_rows=0, review_required_rows=len(rows),
                      release=report["release"], mac_version=report["mac_version"],
                      input_manifests={k: pins[k] for k in ("mac", "institution", "reference")},
                      review_json_sha256=digest(encode(report)), reviewed_rows_sha256=ROWS, cases=cases,
                      next_root_reference=dict(url=NEXT + "license.md", sha256=NEXT_LICENSE),
                      evidence={k: digest(v) for k, v in files.items()})
    files["sources.json"] = encode(supplement)
    files["README.md"] = _readme(supplement)
    files["SHA256SUMS"] = delivery.manifest(files)
    return supplement, files


def _readme(summary):
    lines = ["# 웹 구성요소 원문 확인 자료", "",
             f"Mac {summary['mac_version']} · 기관 설치본 {summary['release']}", "",
             "**4개 패키지, 10건 모두 추가 확인이 필요합니다.** 원래 검토표와 배포 승인 상태는 그대로입니다.",
             "같은 패키지가 설치 경로나 제품에 따라 여러 번 집계됩니다. 아래 번호로 기존 검토표를 찾으세요.", ""]
    for case in summary["cases"]:
        ids = ", ".join(part["id"] for part in case["rows"])
        label = "빌드 정보 원본" if case["name"] == "@next/font" else "npm 배포 파일 다운로드 (.tgz)"
        lines.extend([f"## {case['name']} {case['version']}", "", ids, "", case["action"], "",
                      f"[검토 근거]({case['reference']}) · [{label}]({case['origin']['url']})", ""])
    lines.extend(["## 근거를 해석하는 방법", "",
                  "- [unistore 선언](web/web/unistore/declaration-3.4.1.txt)은 해당 버전의 README 발췌입니다.",
                  "- [Next.js 원문](next-root-license.md)은 같은 커밋의 저장소 루트와 앱 파일을 대조했습니다. "
                  "내장 라이브러리 전체에 자동 적용하지 않습니다.",
                  "- [fontkit 후속 버전 원문](web/fontkit/LICENSE-later.txt)은 2.0.2 이후에 추가된 참고 자료입니다. "
                  "fontkit과 dfa는 @next/font 내부 빌드에 참여하며 별도 검토 행으로 합산하지 않습니다.",
                  "- [npm 기록](npm-receipts.json)은 공식 배포 파일 내용을 지문으로 기록합니다. "
                  "기관 설치본은 검토표의 해당 행과 참조 자료를, 앱은 ZIP과 실제 파일까지 대조했습니다.",
                  "- [항목별 근거](sources.json)에서 대상 제품과 지문을 확인하세요. "
                  "이 폴더에서 `shasum -a 256 -c SHA256SUMS`로 복사 상태를 점검할 수 있습니다.", ""])
    return "\n".join(lines).encode()


def publish(review: Path, reference: Path, mac: Path, output: Path):
    require(stat.S_ISDIR(review.lstat().st_mode), "검토 폴더를 확인하세요.")
    path = review / "review.json"
    pin = check.fingerprint(path)
    require(pin in REPORT_PINS.values(), "검토표 지문이 다릅니다.")
    raw = _read(path, pin)
    report = json.loads(raw)
    require(raw == encode(report), "검토표 형식이 다릅니다.")
    require(not any(output.resolve().is_relative_to(p.resolve()) for p in (review, reference, mac, INPUTS)),
            "원본 밖에 새 폴더를 지정하세요.")
    summary, files = collect(report, reference, mac)
    delivery.publish(files, output)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("review", "reference", "mac", "output"):
        parser.add_argument("--" + arg, type=Path, required=True)
    parser.add_argument("--npm-archives", type=Path, help="선택 사항. npm 원본 5개가 있는 로컬 폴더")
    args = parser.parse_args()
    if args.npm_archives:
        verify_archives(args.npm_archives)
    result = publish(args.review, args.reference, args.mac, args.output)
    print(json.dumps({key: result[key] for key in ("release", "mac_version", "review_required_rows",
                                                   "resolved_rows", "production_approved")}))
