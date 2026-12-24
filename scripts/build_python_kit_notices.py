"""Build a bounded R10.28 notice review from pinned local files, without installing anything."""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
from html import escape
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

sys.path.insert(0, str(Path(__file__).resolve().parent))
from delivery_signature.verify import _regular
from delivery_wheels import MANIFEST, _members, _require, _unique, inspect_wheels
from grading.build_python_runtime import PINS as GRADERS
from grading.python_runtime_inventory import inventory


# Files from the verified R10.28 run, the original lab and the R10.23 review
# archive pinned in build_python_term_delivery.py. Never take pins from inputs.
PINS = {
    "teacher": (51_473_818, "976802b4d0a62bc9c0879ac768bc430ba383ab2a168aea87d5d0e8892d585d5a"),
    "institution": (9_152_356, "8ecdc58681295ab23b0d91ffd573fe107292533e6d1483dcfc5505cd3b6949f6"),
    "starter": (1_432, "39343428f66e9cf09731628acece9f7f066cc339db141e4ff597c768eda4902c"),
    "lab": (6_851_871, "cd187fe73106f7a2394ea654b22851ce850e1146372c7cf59715aca4f73470b6"),
    "notices": (3_771_188, "43ace579e92c88b5eb60e3927c1243d8705ab6c23fbbee29d4d489ac3296f73b"),
}
PRIOR = "Autograde-Class-Notices-R10.23/"
OLD = "Autograde-Python-Class/teacher/"
REPORT = "Autograde-Python-Kit-Notices-R10.28"
WHEEL = "school_autograde-0.1.0-py3-none-any.whl"
OWN_SHA = "9988046e797c31fcebd4d416706e48d82ae9440d880b049b188e5a45c085cd89"
IMAGE = "server/offline/python-arm64.tar"
IMAGE_NOTICES = "notices/graders/arm64/"
LAB = "Autograde-Python-Lab.html"
SCOPE = {"교수자 서버": 9, "서버 내장 명세": 41, "격리 채점기": 124, "pip 내장": 18, "학생 실습실": 9}
LIMITS = [
    "교수자 ZIP에 동봉한 외부 wheel과 Linux arm64 이미지, 기관 설치본의 학생용 브라우저 실습실을 대조했습니다.",
    "자체 서버 wheel은 두 배포본의 동일성만 확인했습니다. IDE·Mac 앱 본체와 검증 도구는 대상에서 제외했습니다.",
    "기관에서 설치할 npm·Python 의존성, Next.js 빌드 결과와 별도 JavaScript 소스는 실제 설치본에서 추가 검토하세요.",
    "고지문과 상위 원문의 적용 범위, 변경 사항, 소스 제공 의무와 재배포 권한은 담당자가 확인하세요.",
    "발행자 서명·공증·기관 인수와 판매 승인이 남아 있습니다. 이 파일은 승인서가 아닙니다.",
]


def _load(path, role):
    size, digest = PINS[role]
    with _regular(path) as (stream, actual):
        _require(actual == size, f"{role} 파일 크기를 확인하세요.")
        data = stream.read(size + 1)
    _require(sha256(data).hexdigest() == digest, f"{role} SHA-256 불일치")
    return data


def _check_anchor(anchors, label, path, digest):
    item = anchors[label]
    _require(item["path"] == path and item["identical"] is True
             and item["sha256"] == item["baseline_sha256"] == digest, f"고지 대상 불일치 · {label}")


def _institution(data, lab, own):
    root = "Autograde-Institution-Python/source/"
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        def read(name):
            member = tar.getmember(root + name)
            _require(member.isfile(), "설치본의 일반 파일이 필요합니다.")
            return tar.extractfile(member).read()

        _require(read("release/" + WHEEL) == own and sha256(own).hexdigest() == OWN_SHA,
                 "교수자와 기관의 서버 wheel 불일치")
        _require(read("release/Autograde-Python-Lab.zip") == lab, "기관 실습실 원본 불일치")
        # Locks are context for subsequent post-install review, not installed components.
        return {p: sha256(read(p)).hexdigest() for p in
                ("uv.lock", "release/server-requirements.txt", "web/package.json", "web/package-lock.json")}


def _local_image(config_id, layers):
    # No pull, load, container execution or user-specified image reference.
    name = "autograde-kit-python-312-457e0286fc132c45@sha256:" + GRADERS["arm64"][0]
    raw = subprocess.check_output(["docker", "image", "inspect", "docker.io/library/" + name],
                                  timeout=15, stderr=subprocess.DEVNULL)
    record, = json.loads(raw)
    _require(record["Os"] == "linux" and record["Architecture"] == "arm64"
             and any(d in {name, "docker.io/library/" + name} for d in record["RepoDigests"])
             and record["Id"] in {"sha256:" + config_id, "sha256:" + GRADERS["arm64"][0]}
             and record["RootFS"]["Layers"] == layers, "로컬 채점 이미지가 동봉한 arm64 이미지와 다릅니다.")


def _image(teacher, anchors, local):
    manifest, digest = GRADERS["arm64"]
    for label in ("격리 채점기", "pip 내장"):
        _check_anchor(anchors, label, OLD + IMAGE, digest)
    # Only a private temporary file is materialized, never an OCI filesystem.
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "grader.tar"
        path.write_bytes(teacher.read(IMAGE))
        facts, originals = inventory(path, archive_sha256=digest, manifest_sha256=manifest, arch="arm64")
        _require(not facts["missing_notices"], "채점 이미지의 고지가 누락되었습니다.")
        if local:
            with tarfile.open(path, "r:") as tar:
                config = json.load(tar.extractfile("blobs/sha256/" + facts["config_sha256"]))
            _local_image(facts["config_sha256"], config["rootfs"]["diff_ids"])
    return facts, {IMAGE_NOTICES + name: raw for name, raw in originals.items()}


def _teacher(teacher, anchors, starter):
    files = _members(teacher)
    manifest = json.loads(teacher.read(MANIFEST), object_pairs_hook=_unique)
    # The three operator guides are pinned by the outer ZIP, not by the runtime manifest.
    docs = {"server/docs/operations/python-class-demo.md", "server/docs/testing/python-feedback.md",
            "server/docs/testing/python-instructor-evaluation.md"}
    server = {n for n in files if n.startswith("server/") and n != MANIFEST and n not in docs}
    _require(server == {"server/" + k for k in manifest} and teacher.read("student/starter.zip") == starter,
             "교수자 서버 파일 또는 학생 시작 파일 불일치")
    for path in server:
        _require(sha256(teacher.read(path)).hexdigest() == manifest[path[7:]], "서버 내부 해시 불일치")
    wheels, originals = inspect_wheels(teacher)
    paths = {}
    for wheel in wheels["components"]:
        path = wheel["path"]
        if wheel["first_party"]:
            _require(path == "server/" + WHEEL and wheel["sha256"] == OWN_SHA, "자체 서버 wheel 불일치")
            continue
        _check_anchor(anchors, OLD + path, OLD + path, wheel["sha256"])
        paths[OLD + path] = path
        if wheel["name"] == "cryptography":
            _check_anchor(anchors, "서버 내장 명세", OLD + path, wheel["sha256"])
            paths["서버 내장 명세"] = path
    _require(len(paths) == 10 and "서버 내장 명세" in paths, "외부 wheel 검토 대상이 다릅니다.")
    paths.update({"격리 채점기": IMAGE, "pip 내장": IMAGE, "학생 실습실": "release/Autograde-Python-Lab.zip!/" + LAB})
    return paths, wheels["components"], originals


def _select(review, archive, paths, direct):
    rows, texts = [], {}
    for item in review["components"]:
        if item["group"] == "Mac 학생 IDE" or item["status"] == "자체 제품":
            continue
        _require(item["group"] in SCOPE and item["links"], "고지 원문을 확인할 수 없습니다.")
        for _, name in item["links"]:
            _require(name.startswith("notices/") and name.endswith(".txt") and
                     name.split("/")[1] in {"browser", "graders", "wheels", "native", "pip-source"}
                     and all(piece not in ("", ".", "..") for piece in name.split("/"))
                     and "\\" not in name and ":" not in name, "고지 경로 불일치")
            if name not in texts:
                raw = archive.read(PRIOR + name)
                _require(sha256(raw).hexdigest() == review["notices"][name], "원문 해시 불일치")
                texts[name] = raw
        rows.append(dict(item, payload=paths[item["evidence"]]))
    _require(Counter(r["group"] for r in rows) == SCOPE and len(texts) == 228,
             "배포 대상 구성요소와 검토 원문 수를 확인하세요.")
    _require(all(texts.get(k) == v for k, v in direct.items()), "동봉 고지 원문이 이전 검토 자료와 다릅니다.")
    return rows, texts


def _page(report):
    def row(item):
        links = " ".join(f'<a href="{escape(path)}">{escape(label)}</a>' for label, path in item["links"])
        return ("<tr>" + "".join(f"<td>{escape(item[k])}</td>" for k in
                ("group", "name", "version", "status", "label")) + "<td>" + links + "</td></tr>")
    local = "로컬 Docker 이미지 일치" if report["local_image_verified"] else "로컬 Docker 대조 생략"
    return ("""<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline';base-uri 'none'">
<title>Autograde · Python 구성요소 검토</title><style>
body{font:16px/1.6 system-ui;color:#18334b;margin:4vw}h1{font-size:1.65rem}a{color:#1253b6}
div{overflow:auto}table{width:100%;text-align:left;border-collapse:collapse}td,th{padding:.6rem;border-bottom:1px solid #cbd5e0}
th{background:#eef4fc}td:last-child{min-width:12rem}p{font-size:1.15rem}</style>
<h1>Python 수업용 구성요소 검토 · R10.28</h1>""" +
            f"<p>외부 구성요소 {len(report['components'])}건 · 고지 원문 {len(report['notices'])}개 · {local}</p>" +
            "<ul>" + "".join(f"<li>{escape(line)}</li>" for line in LIMITS) +
            '</ul><a href="review.json">검증 근거 JSON</a> · <a href="SHA256SUMS">파일 검증값</a>'
            '<div><table><thead><tr><th>범위<th>이름<th>버전<th>근거<th>표시<th>원문</tr></thead><tbody>' +
            "".join(map(row, report["components"])) + "</tbody></table></div></html>").encode()


def _write(files, output):
    _require(output.suffix == ".zip" and not os.path.lexists(output)
             and output.parent.resolve(strict=True) == output.absolute().parent, "새 ZIP 경로를 지정하세요.")
    files["SHA256SUMS"] = "".join(f"{sha256(v).hexdigest()}  {k}\n" for k, v in sorted(files.items())).encode()
    with tempfile.TemporaryDirectory(dir=output.parent) as folder:
        path = Path(folder) / "review.zip"
        with ZipFile(path, "x") as archive:
            for name, raw in sorted(files.items()):
                info = ZipInfo(REPORT + "/" + name, date_time=(2000, 1, 1, 0, 0, 0))
                info.create_system, info.external_attr = 3, 0o100600 << 16
                archive.writestr(info, raw, compress_type=ZIP_DEFLATED)
        path.chmod(0o600)
        digest = sha256(path.read_bytes()).hexdigest()
        os.link(path, output)
    return digest


def build(args):
    inputs = {k: _load(getattr(args, k), k) for k in PINS}
    with ZipFile(io.BytesIO(inputs["notices"])) as notices, ZipFile(io.BytesIO(inputs["teacher"])) as teacher, \
            ZipFile(io.BytesIO(inputs["lab"])) as lab:
        review = json.loads(notices.read(PRIOR + "component-continuity.json"), object_pairs_hook=_unique)
        _require(review["release"] == "R10.23" and review["production_approved"] is False
                 and review["license_review_complete"] is False, "기준 고지 검토본 불일치")
        anchors = review["anchors"]
        _check_anchor(anchors, "학생 실습실", "Autograde Class.app/Contents/Resources/Lab.html",
                      sha256(lab.read(LAB)).hexdigest())
        locks = _institution(inputs["institution"], inputs["lab"], teacher.read("server/" + WHEEL))
        paths, wheels, direct = _teacher(teacher, anchors, inputs["starter"])
        image, texts = _image(teacher, anchors, args.check_local_image)
        rows, files = _select(review, notices, paths, {**texts, **direct})
    report = dict(schema="autograde.python-kit-notices.v1", release="R10.28", baseline="R10.23",
                  license_review_complete=False, production_approved=False, publisher_signed=False,
                  limits=LIMITS, local_image_verified=args.check_local_image,
                  input_sha256={k: v[1] for k, v in PINS.items()}, installation_locks=locks,
                  browser_lab_sha256=anchors["학생 실습실"]["sha256"],
                  image=image, image_notice_root=IMAGE_NOTICES, wheels=wheels,
                  components=rows, notices={k: sha256(v).hexdigest() for k, v in sorted(files.items())})
    files["review.json"] = json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2).encode() + b"\n"
    files["START.html"] = _page(report)
    return _write(files, args.output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for role in PINS:
        parser.add_argument("--" + role, required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--check-local-image", action="store_true", help="Inspect only the pinned local Docker image")
    args = parser.parse_args()
    try:
        print(json.dumps({"sha256": build(args), "production_approved": False}))
    except (KeyError, OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"검토본 생성 실패 · {error}\n")
