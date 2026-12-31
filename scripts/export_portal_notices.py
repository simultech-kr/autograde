"""Assemble an offline notice review for the six verified installation profiles."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tarfile import TarError
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import export_portal_components as base
from scripts.institution_receiving.receive import _publish, _write
from scripts.portal_components import supplemental_sources
from scripts.qa_files import _cli_path, _read, _require


NAME = "Autograde-Notice-Review-" + base.VERSION + ".html"
REVIEWED = "14acae63c4a256fa012daa1899c5f2f301643d290f6b3d90c069985e9f82f944"
CHECK = "검토한 설치판과 고지 원문, 검토 화면을 다시 대조하세요."
LIMIT = 3 << 20
KINDS = {"direct": "직접 고지", "nested": "내장 자료", "supplement": "패키지 참고 자료"}
ORIGINS = {"repository": "저장소 참고", "source": "소스 원문", "unconfirmed": "원문 요청 필요"}


def digest(data):
    return sha256(data).hexdigest()


def _text(texts, pin):
    body = texts[pin]
    _require(digest(body) == pin, CHECK)
    return body.decode("utf-8")


def request_text(client):
    _require((client["name"], client["version"], client["declared"]) == ("client-only", "0.0.1", "MIT"), CHECK)
    return ("Subject: Request for the copyright and license notice of client-only 0.0.1\n\n"
            "We are reviewing third-party notices for a software distribution. "
            "The npm package declares MIT and contains no separate license text. "
            "Could you provide the attribution and license text for this version, "
            "or a public reference at a specific revision? Please also clarify whether "
            "it applies to the copy included in Next.js 16.4.6.\n\n"
            "Package  https://registry.npmjs.org/client-only/-/client-only-0.0.1.tgz\n"
            f"SHA-256  {client['sha256']}\nIntegrity  {client['integrity']}\n")


def _profile(key, inv, refs, texts):
    row = inv["profiles"][key]
    items = [inv["packages"][pin] for pin in row["dependencies"]]
    title = inv["editions"][row["edition"]] + " · " + inv["targets"][row["target"]]
    review = []
    pins = set()
    lines = [
        "Autograde   |   구성 요소와 고지 검토본   |   공급사 내부용 · 배포 승인 전",
        title + "   |   " + key, "소스  " + row["source_commit"],
        "설치 ZIP SHA-256  " + row["installer_sha256"], "의존성 묶음 SHA-256  " + row["bundle_sha256"],
        "CycloneDX 1.6 SHA-256  " + row["bom_sha256"], "",
        "설치 입력을 대조한 자료입니다. 실제 운영 환경, 운영체제, 런타임, 채점기, IDE, 모든 내장 코드까지 확인하지 않았습니다.",
        "보충 자료의 적용 범위, 소스 제공 요건과 재배포 권한은 검토가 필요합니다.",
        "", "1. 직접 고지가 없는 패키지", "",
    ]
    for pin in row["missing_direct_notice"]:
        p, info = inv["packages"][pin], refs[pin]
        review.append(dict(name=p["name"], version=p["version"], declared=p["declared"],
                           pin=pin, label=ORIGINS[info["kind"]], **info))
        lines.extend([p["name"] + " " + p["version"] + "   |   " + ORIGINS[info["kind"]],
                      "npm SHA-256  " + pin, info["explanation"]])
        for r in info["sources"]:
            pins.add(r["sha256"])
            lines += [r["title"] + "  " + r["sha256"], r["url"]]
        lines.append("")
    review.sort(key=lambda item: (item["kind"] != "unconfirmed", item["name"]))
    _require(len(review) == 5 and [r["name"] for r in review if not r["sources"]] == ["client-only"], CHECK)
    lines += ["2. 설치 입력과 패키지 내부 자료", ""]
    for p in items:
        lines += [f"{p['name']} {p['version']}   |   {p['declared'] or '미표기'}   |   {p['member']}",
                  "패키지 SHA-256  " + p["sha256"]]
        for r in p["notices"]:
            pins.add(r["sha256"])
            lines.append(f"  {KINDS[r['kind']]}  {r['path']}  {r['sha256']}")
        lines.append("")
    vendor = inv["vendor"]
    pin = vendor["files_sha256"]["LICENSE"]
    pins.add(pin)
    lines += ["3. 웹 교체 파일과 수업 자료", "",
              f"{vendor['upstream']}  {vendor['original']} → {vendor['replacement']}  {pin}"]
    for entry in inv["lab"]["notices"]:
        pin = entry["text_sha256"]
        pins.add(pin)
        lines += [f"{entry['title']}  {entry['source']}  {pin}"]
    lines += ["", "4. 원문 모음 · 같은 지문은 한 번만 수록", ""]
    for pin in sorted(pins):
        lines += [f"----- SHA-256 {pin} -----", _text(texts, pin), ""]
    report = "\n".join(lines).encode("utf-8")
    return (dict(title=title, review=review, text_count=len(pins), python=row["python"], npm=row["npm"],
                 installer=row["installer_sha256"], report_sha256=digest(report), bom_sha256=row["bom_sha256"]),
            report, pins)


def _documents(files):
    # One copy per distinct line, including empty lines, CRLFs and trailing spaces.
    pool, paths = {}, {}
    for name, b in sorted(files.items()):
        paths[name] = [pool.setdefault(line, len(pool)) for line in b.decode("utf-8").split("\n")]
    return dict(lines=list(pool), files=paths)


def _html(data):
    source = _read(base.ASSETS / "handout.html", 12 << 10).decode()
    js = _read(base.ASSETS / "handout.js", 18 << 10).decode()
    css = _read(base.ASSETS / "disclosure.css", 20 << 10) + _read(base.ASSETS / "handout.css", 8 << 10)
    _require(js.count("@DATA@") == 1, CHECK)
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True).replace("<", r"\u003c")
    # Inject user-visible data last. Contents of the third-party texts are never template directives.
    for key, body in (("CSS", css.decode()), ("JS", js.replace("@DATA@", payload))):
        body = body.replace("\r\n", "\n")
        pin = b64encode(sha256(body.encode()).digest()).decode()
        _require(source.count("@" + key + "_HASH@") == source.count("@" + key + "@") == 1, CHECK)
        source = source.replace("@" + key + "_HASH@", pin).replace("@" + key + "@", body)
    raw = source.encode()
    _require(len(raw) <= LIMIT, CHECK)
    return raw


def assemble(media):
    payload, inv = base.review(media)
    _require(digest(payload["SHA256SUMS"]) == REVIEWED and inv["release"] == base.VERSION, CHECK)
    base.verify(media / base.FOLDER, payload)
    refs, texts = supplemental_sources.collect(media, inv)
    for path, raw in payload.items():
        if path.startswith("notices/"):
            _require(texts.setdefault(Path(path).stem, raw) == raw, CHECK)
    used, docs, profiles = set(), {}, {}
    for key, row in sorted(inv["profiles"].items()):
        info, report, pins = _profile(key, inv, refs, texts)
        used.update(pins)
        docs[key + ".txt"] = report
        docs[key + ".cdx.json"] = payload[row["bom"]]
        profiles[key] = info
    _require(used == texts.keys(), CHECK)
    for pin in {r["sha256"] for item in refs.values() for r in item["sources"]}:
        docs[pin + ".txt"] = texts[pin]
    client, = [inv["packages"][pin] for pin in refs if refs[pin]["kind"] == "unconfirmed"]
    docs["request-client-only.txt"] = request_text(client).encode()
    screen = _html(dict(release=base.VERSION, editions=inv["editions"], targets=inv["targets"],
                        profiles=profiles, docs=_documents(docs)))
    return screen, dict(release=base.VERSION, reviewed_inputs_sha256=REVIEWED, bytes=len(screen), sha256=digest(screen),
                        profiles={key: {field: row[field] for field in ("text_count", "report_sha256", "bom_sha256")}
                                  for key, row in profiles.items()},
                        unique_texts=len(texts), distinct_packages_without_direct_notice=len(refs),
                        without_supplement=[client["name"]], **base.FLAGS)


def export(media, output, check=False):
    _require(output.is_absolute() and output.name == NAME and output.parent.resolve(strict=True) == output.parent
             and (check or not os.path.lexists(output)), "기존 파일은 --check로 대조하거나 새 출력 경로를 지정하세요.")
    screen, record = assemble(media)
    if not check:
        with TemporaryDirectory(dir=output.parent, prefix=".review-") as folder:
            path = Path(folder) / NAME
            _write(path, screen)
            _publish(path, output)
    _require(_read(output, LIMIT) == screen, CHECK)
    return dict(verified=True, **record)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", required=True, type=_cli_path)
    cli.add_argument("--output", type=_cli_path)
    cli.add_argument("--check", action="store_true")
    args = cli.parse_args()
    os.umask(0o077)
    try:
        sys.stdout.buffer.write(base.encode(export(args.media, args.output or args.media / NAME, args.check)))
    except (OSError, ValueError, RuntimeError, KeyError, IndexError, BadZipFile, TarError) as exc:
        cli.error(str(exc) if type(exc) is ValueError else CHECK)
