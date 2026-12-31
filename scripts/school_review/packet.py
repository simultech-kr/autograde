"""One self-contained offline reader. The embedded ZIP contains data and original texts only."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from scripts.qa_files import _read, _require
from scripts.school_evidence.bundle import _zip, encode
from . import review

HERE = Path(__file__).resolve().parent
LIMIT = 8 << 20
ERROR = "공급사 검토용 원본과 보관 파일을 확인하세요."
QUESTIONS = {
    "env": "환경 설정 패키지에 적용되는 원문과 dotenv·dotenv-expand의 고지 범위를 확인해 주세요.",
    "images": "기종별 libvips 빌드에 실제 포함된 구성 요소, 적용 고지, 재현 가능한 소스와 패치 및 제공 절차를 알려 주세요. "
              "libnsgif의 원본과 proxy-libintl의 기종별 적용 여부도 확인해 주세요.",
    "swc": "기종별 배포 바이너리에 실제 포함된 Rust 구성 요소와 적용 고지, 빌드 명세를 확인해 주세요. "
           "아래 원문 미확인 항목과 Git 소스의 정확한 적용 범위를 함께 알려 주세요.",
    "saxes": "개발 의존성으로 제공하는 이 패키지에 저장소의 LICENSE와 AUTHORS가 적용되는지 확인해 주세요.",
}


def inquiry(r, kind):
    """No contact details, installed paths or school records. Never send messages automatically."""
    lines = ["공급자 확인 요청 초안 · " + review.TITLES[kind], "",
             "학교 설치본 " + r["release"] + " · 표준판 및 Google 연동판",
             r["markers"]["question"] if kind == "markers" else QUESTIONS[kind],
             "회신에는 대상 버전, 파일 지문, 원문 위치와 적용 범위를 구분해 주세요.", ""]
    for pin, pkg in sorted(r["packages"].items(), key=lambda v: v[1]["name"]):
        if pkg["family"] != kind:
            continue
        targets = sorted({p["target"] for p in r["profiles"].values() if p["gaps"][kind] == pin})
        lines += [pkg["name"] + " " + pkg["version"] + " · " + ", ".join(targets), "SHA-256 " + pin]
        if kind in ("swc", "images"):
            target, = targets
            key = "binary_sha256" if kind == "swc" else "native_sha256"
            lines.append("바이너리 SHA-256 " + r[kind]["targets"][target][key])
        lines.extend(item["url"] for item in pkg["references"])
        lines.append("")
    if kind == "markers":
        for copy in r[kind]["copies"]:
            lines += [copy["id"] + " · " + copy["package"] + " " + copy["package_version"],
                      copy["archive_path"], "패키지 SHA-256 " + copy["package_sha256"],
                      "사본 ID " + copy["scope_sha256"], ""]
    if kind == "swc":
        for dep in r[kind]["crates"].values():
            if dep["status"] == "unresolved":
                lines.extend([dep["name"] + " " + dep["version"], dep["url"], "SHA-256 " + dep["sha256"]])
        git = r[kind]["git"]
        lines += [git["name"] + " " + git["version"] + " · " + git["commit"], git["url"]]
    return ("\n".join(lines).rstrip() + "\n").encode()


def archive(r, texts):
    review.validate(r, texts)
    files = {"texts/" + pin + ".txt": raw for pin, raw in texts.items()}
    files.update({"requests/" + kind + ".txt": inquiry(r, kind) for kind in review.KINDS})
    files["evidence.json"] = encode(r)
    files["README.txt"] = ("Autograde 공급사 검토 자료 · 학교 설치본 " + r["release"] + "\n"
        "검토 대상 후보판 " + r["candidate"]["source_commit"][:12] + "은 설치 입력만 비교했습니다.\n"
        "evidence.json에서 profiles의 기종과 학교 설치본 지문을 확인하세요. packages의 키는 원본 npm 파일의 SHA-256입니다.\n"
        "texts/<SHA-256>.txt는 별도 출처를 가진 원문입니다. 같은 텍스트라도 적용 범위는 다를 수 있습니다.\n"
        "requests/는 발송 전 검토할 초안입니다. 미확인 원문, 참고용 저장소 문서와 파일 내 흔적을 구분하세요.\n"
        "이 자료에는 소스 코드 전체나 서명된 권한 확인서가 없습니다. 검토·배포 승인이 필요합니다.\n").encode()
    files["SHA256SUMS"] = "".join(f"{review.digest(data)}  {name}\n" for name,data in sorted(files.items())).encode()
    raw = _zip(files)
    # The files already form a single deterministic ZIP. Point the local reader
    # to the exact DEFLATE ranges instead of embedding a second copy of each text.
    index = {}
    with ZipFile(BytesIO(raw)) as z:
        for member in z.infolist():
            _require(member.compress_type == ZIP_DEFLATED and member.flag_bits == 0
                     and member.extract_version == 20 and not member.extra, ERROR)
            start = member.header_offset + 30 + len(member.filename.encode("ascii"))
            index[member.filename] = [start, member.compress_size, member.file_size, review.digest(files[member.filename])]
    return raw, index


def render(r, texts):
    raw, index = archive(r, texts)
    html = _read(HERE / "review.html", 32 << 10).decode()
    _require(all(html.count("{{" + name + "}}") == 1
                 for name in ("data", "js", "css", "js_hash", "css_hash")), ERROR)
    for ext in ("js","css"):
        data = _read(HERE / ("review." + ext), 64 << 10).decode().strip().replace("\r\n","\n")
        pin = b64encode(sha256(data.encode()).digest()).decode()
        html = html.replace("{{" + ext + "}}", data).replace("{{" + ext + "_hash}}", pin)
    record = dict(entries=index, sha256=review.digest(raw), packet=b64encode(raw).decode("ascii"))
    data = html.replace("{{data}}", json.dumps(record, sort_keys=True, separators=(",",":"))).encode()
    _require(0 < len(data) <= LIMIT and b"{{data}}" not in data, ERROR)
    stats = dict(release=r["release"], candidate=r["candidate"]["source_commit"][:12],
                 candidate_sha256=r["candidate"]["candidate_sha256"], profiles=len(r["profiles"]),
                 packages=len(r["packages"]), copies=len(r["markers"]["copies"]), originals=len(texts),
                 references=len(list(review._references(r))), swc=r["swc"]["counts"],
                 targets={key:dict(registry=len(row["ids"]), git_files=len(row["git_files"]),
                           images=r["images"]["targets"][key]["totals"]) for key,row in r["swc"]["targets"].items()},
                 zip_sha256=record["sha256"], zip_bytes=len(raw), sha256=review.digest(data), size=len(data),
                 **review.FLAGS)
    return data, stats
