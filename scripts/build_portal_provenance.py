"""Augment a release's review board without altering its evidence or response identity."""
import argparse
from base64 import b64encode
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_portal_sources as sources
from scripts.build_compact_portal import archive, encode, sums
from scripts.portal_provenance.swc_inputs import digest, read_file, require
from scripts.portal_provenance import scope
from scripts.portal_provenance.web_packages import INDEX, RELEASE

HERE = ROOT / "docs/testing/assets/provenance56"
BASE = "83a1625c51df82c6c4ad4b9c7342025fc89cdab54f6dc2f5c4a232f5e0db1277"
REPORTS = {
    "browser": (6, "3281bff09d08dd8456568caa2bfa4f4ed4eaacdd97492d53e234ca8ad5d35190"),
    "image": (4, "7ba5c0bb1cb2c746c26d2474b347969d7096f5f95f5e752c727fbb87b6d73d7f"),
    "python": (7, "e2364dae03e830b79cd537eba2aedaeab2c519848bf4155336a36c3b93bbc2cd"),
    "web": (26, "ab747083a5ae85970bce4ea38207a918fec44488fc561ee14344d9dab9820cc5"),
}
ZIP = f"Autograde-Provenance-{RELEASE}.zip"
BASE57 = "2cf49c91b34dd0c86e463618f6b468eab0b75cc44808c29bc8f1883be1c3a915"
REPORTS57 = {
    "browser": (6, "35b69598e9a62d40b3c231f73c466b89475143e3890f0d93f36d36f88a46305f"),
    "image": (4, "27117f9a2853e366ed58486cdc0a66665a9deecc8860804ff0445f762dd27f39"),
    "python": (7, "3fb82b6dcdba1f47bf1083f33ff849032894ad94ba04590dd50953b4ebca7558"),
    "web": (26, "0a4f7ab346f4a6b88667f7e7077d7aae2f10b97ee45866fbbf4eccd009baafaa"),
}
BASE58 = "935043aa067e526c4ab56ba99f227c5abae41e1ff153fc8ceaa779b394c0283e"
REPORTS58 = {
    "browser": (6, "4b123f89409e1fe9d75d0a7f7499fb1888a7ab7d45a3c30c6ba3469b28dea639"),
    "image": (4, "93a0b63941513c589c7a95b30340aab5562c05cbb01f19a073331e4039879aeb"),
    "python": (7, "3f122f1f73a3237177169a02839434dd3de6ae9d17534e1a6b3f61072e5e2665"),
    "web": (26, "be8d9e8a6568d1f41f2ff2210d26eb1185c97c9bd1d8e39a0397fdb320b6e1e6"),
}

BASE59 = "4e56e7f638ed477bcda6c48473967e04567cf8f8171b843be3753a8918ddb71c"
REPORTS59 = {
    "browser": (6, "da9b5d1dea06c75fb009e4d2f6cefa41ef4155c50ba41a7fffb17564a572a040"),
    "image": (4, "22c41999ca414ce54a75cb5237bb93d64a94aad6643201bf6bc82b4bcb4f075e"),
    "python": (7, "385ec106ef9d0cd3aeea66c41459b082d9c5f261b54ea2de503d94816c2f3554"),
    "web": (26, "7314849841939a8e36a9b482d79336061b773f303f0a82d55b4fe69c0d6f6859"),
}


BASE60 = "17f99b994ee4ee86dd7da6ae5dcff57df43e266c018739800300b20936611bbf"
REPORTS60 = {
    "browser": (6, "60843240e2d9d0c86bdf29af484f293374267fb053d8a49e20e837b7e55a016f"),
    "image": (4, "7a8d72366b5106f8c90ea6319e84d9a0a19ef99553b6ae66f968fff6e8c2d6ba"),
    "python": (7, "cb2b856f9cdc536c3fd13b44f548641a51b13d399ff1c16777d7c489219d250f"),
    "web": (26, "c8afa4b0addd4244310b422bf80058176b141f680b6ab56fbe3c066d694ab397"),
}


def inputs(number):
    spec, pin = scope.selected(number)
    if number == 56:
        return spec.VERSION, pin, HERE, BASE, REPORTS
    if number == 57:
        return spec.VERSION, pin, HERE.with_name("provenance57"), BASE57, REPORTS57
    if number == 58:
        return spec.VERSION, pin, HERE.with_name("provenance58"), BASE58, REPORTS58
    if number == 59:
        return spec.VERSION, pin, HERE.with_name("provenance59"), BASE59, REPORTS59
    if number == 60:
        return spec.VERSION, pin, HERE.with_name("provenance60"), BASE60, REPORTS60
    raise ValueError("이 판에는 검증된 기술 대조 기록이 없습니다.")


def memo(row, evidence, reference, files, *, release=RELEASE, pin=INDEX):
    lines = [f"{release}   |   {row['title']}   |   {row['id']}",
             "기술 검토 메모 · 내부용 · 미발송 · 승인 효력 없음", "",
             "담당 분야    " + row["worklist"]["team"], "대조 대상    " + row["basis"]["path"],
             "SHA-256      " + row["sha256"], "검토 목록    " + pin, "분야별 기록  " + reference, "",
             "1. 추가 확인할 내용", evidence["remaining"], "",
             "2. 대조 결과", evidence["summary"], *["- " + t for t in evidence["checks"]], "",
             "3. 관련 설치·갱신 파일", *files, "", "4. 원본과 비교 자료"]
    for item in evidence["sources"]:
        lines.extend([item["name"], item["url"], item["sha256"]])
    lines += ["", "연결된 근거는 기술 대조용입니다. 이전 버전의 고지, 정적 경로, 패키지 표기는 단독 승인 근거가 아닙니다.",
              "적용한 버전·대상·근거를 확인하고 회신 등록 절차를 따르세요. 개인정보와 인증 자료를 포함하지 마세요."]
    return ("\n".join(lines) + "\n").encode()


def supplement(index, reports, *, number=56):
    release, index_pin, _, _, expected = inputs(number)
    rows = {r["id"]: r for r in index["cases"]}
    require(len(rows) == len(index["cases"]) == 43 and set(reports) == set(expected), "Missing reports")
    for area, (_, pin) in expected.items():
        require(digest(reports[area]) == pin, "Unexpected technical evidence: " + area)
    view, files = {}, {}
    for area, (size, pin) in expected.items():
        data = reports[area]
        payload = json.loads(data)
        check_scope(payload, size, number=number)
        report = f"technical/{area}/report.json"
        files[report] = data
        for ev in payload["cases"]:
            cid = ev["id"]
            require(cid in rows and cid not in view and re.fullmatch(r"component-\d{4}|file-[a-f0-9]{64}", cid),
                    "Unknown or duplicate review case")
            row = rows[cid]
            require(ev["summary"] and ev["remaining"] and ev["checks"] and all(ev["checks"]), "Incomplete case")
            for source in ev["sources"]:
                u = urlsplit(source["url"])
                require(u.scheme == "https" and u.hostname and not u.username and not u.password
                        and re.fullmatch("[0-9a-f]{64}", source["sha256"]), "Invalid reference")
            related = [p["file"] for p in index["profiles"] if cid in p["cases"]]
            require(len(related) == len(row["targets"]) + int(row["update"]), "Case delivery mismatch")
            txt, detail = "technical/" + cid + ".txt", "technical/" + cid + ".json"
            files[txt] = memo(row, ev, pin, related, release=release, pin=index_pin)
            files[detail] = encode(dict(release=release, index_sha256=index_pin, source_sha256=pin,
                                        case=ev, files=related, license_review_complete=False,
                                        production_approved=False, redistribution_approved=False))
            view[cid] = dict(area=area, summary=ev["summary"], remaining=ev["remaining"],
                             memoBytes=b64encode(files[txt]).decode("ascii"),
                             checks=ev["checks"], memo=txt, detail=detail, report=report)
    require(view.keys() == rows.keys(), "Uncovered review case")
    return view, files


def check_scope(payload, size, *, number=56):
    release, index_pin, _, _, _ = inputs(number)
    require(payload["index_sha256"] == index_pin and payload["release"] == release and len(payload["cases"]) == size,
            "Review scope mismatch")
    for field in ("production_approved", "redistribution_approved", "signed", "license_review_complete"):
        require(payload.get(field, False) is False, "Technical evidence cannot set approvals")


def build(media, output, batches=(), verify=False, *, number=56):
    release, index_pin, evidence, base, expected = inputs(number)
    name = f"Autograde-Provenance-{release}.zip"
    source = (media / ("Autograde-Sources-" + release)).resolve(strict=True)
    require(not output.resolve().is_relative_to(source) and
            not any(output.resolve().is_relative_to(Path(folder).resolve()) for folder, _, _ in batches),
            "Choose an output directory outside source and response files")
    raw = read_file(source / sources.archive_name(number), base, 8 << 20)
    files = sources.contents(raw, number=number)
    index = files["index.json"]
    require(digest(index) == index_pin, "Original index differs")
    reports = {k: read_file(evidence / k / "report.json", pin, 1 << 20) for k, (_, pin) in expected.items()}
    view, additions = supplement(json.loads(index), reports, number=number)
    require(not additions.keys() & files.keys(), "Original file collision")
    files.update(additions)
    status = None
    if batches:
        status = sources.responses.status(source / "index.json", index_pin, batches)
        files["status.json"] = encode(status)
    files["START.html"] = sources.render(index, status, number=number, technical=view)
    files["README.md"] = (ROOT / "scripts/portal_provenance/guide.md").read_bytes()
    files["README.md"] = files["README.md"].replace(RELEASE.encode(), release.encode())
    del files["SHA256SUMS"]
    files["SHA256SUMS"] = sums({k: digest(v) for k, v in files.items()})
    if not batches:
        files[name] = archive(files)
    sources.publish(output.absolute(), source, files, verify)
    return dict(release=release, original_sha256=base, index_sha256=index_pin, technical_cases=len(view),
                reports={k: pin for k, (_, pin) in expected.items()}, checked=verify,
                archive_sha256=None if batches else digest(files[name]),
                pending=len(status["pending"]) if batches else len(view),
                verified_batches=status["verified_batches"] if batches else 0, signed=False,
                production_approved=False, redistribution_approved=False, license_review_complete=False)


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--batch", nargs=3, metavar=("DIR", "PUBLIC_KEY", "FINGERPRINT"), action="append", default=[])
    cli.add_argument("--check", action="store_true")
    scope.option(cli)
    args = cli.parse_args()
    print(json.dumps(build(args.media, args.output, args.batch, args.check, number=args.release), indent=2, sort_keys=True))
