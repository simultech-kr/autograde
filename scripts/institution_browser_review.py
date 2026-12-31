"""Map approved teaching runtimes to the actual handouts, without running them."""
from base64 import b64decode
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile
import zlib

if __package__:
    from . import build_python_handoff as handoff
else:
    import build_python_handoff as handoff

review = handoff.review
portal = review.portal
require, digest = portal.require, portal.digest
_MAX_HTML = 20 << 20


def _member(bundle, name, limit):
    require(bundle.namelist().count(name) == 1 and 0 < bundle.getinfo(name).file_size <= limit,
            "실습실 파일 구성과 크기를 확인하세요.")
    return bundle.read(name)


def _block(page, opening, limit):
    require(page.count(opening) == 1, "실습실 자료 블록의 개수를 확인하세요.")
    body, end, _ = page.partition(opening)[2].partition(b"</script>")
    require(end and 0 < len(body) <= limit, "실습실 자료 크기와 형식을 확인하세요.")
    return body


def _seat(room):
    raw = _block(room, b'<script type="application/octet-stream" id="bundle">', 10 << 20)
    compressed = b64decode(raw, validate=True)
    require(room.count(b'const TEMPLATE_HASH=') == 1 and
            b'const TEMPLATE_HASH="' + digest(compressed).encode() + b'";' in room,
            "좌석 템플릿의 검증값이 다릅니다.")
    decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
    try:
        seat = decoder.decompress(compressed, _MAX_HTML + 1)
    except zlib.error as exc:
        raise ValueError("좌석 템플릿 압축을 확인하세요.") from exc
    require(decoder.eof and not decoder.unused_data and 0 < len(seat) <= _MAX_HTML,
            "좌석 템플릿의 범위와 크기를 확인하세요.")
    return seat


def _row(name, path, pin, count, note, inner="", payload=None):
    row = dict(name=name, path=path, sha256=pin, notices=count, note=note, inner=inner)
    if payload is not None:
        row["payload_sha256"] = payload
    return row


def _room_rows(folder, report):
    path = f"room/Autograde-Field-{handoff.RELEASE}.zip"
    size, pin = handoff.SUPPORT[path]
    raw = portal.kit._read(folder / path, size)
    require(len(raw) == size and digest(raw) == pin, "실습실 ZIP이 검토한 원본과 다릅니다.")
    lab = Path(portal.kit.LAB).name
    with ZipFile(BytesIO(raw)) as bundle:
        room = _member(bundle, "START.html", _MAX_HTML)
        stock = _member(bundle, lab, 8 << 20)
    require(digest(stock) == portal.kit.LAB_SHA256, "서버 대조용 실습 원본이 다릅니다.")
    with ZipFile(BytesIO(stock)) as bundle:
        original = _member(bundle, review.PAGE, _MAX_HTML)
    seat = _seat(room)
    items, assets, _ = review._page(seat, "runtime")
    licenses = _block(room, b'<script type="application/json" id="licenses">', 1 << 20)
    require(portal.kit._json(b'{"items":' + licenses + b'}') == {"items": items}
            and assets == report["components"], "실습실과 좌석의 실행 자료 또는 고지가 다릅니다.")
    require(digest(original) == portal.kit.PAGE_SHA256, "서버 대조용 실습 화면이 다릅니다.")
    return [
        _row("실습실 운영 화면", path, pin, len(items), "전산 담당자가 여는 좌석 점검 화면입니다.",
             "START.html", digest(room)),
        _row("좌석 점검 템플릿", path, pin, len(items), "회차를 넣기 전 좌석 화면의 압축을 풀어 대조했습니다.",
             "START.html 내 좌석 템플릿", digest(seat)),
        _row("실습실 대조용 원본", path, pin, 9, "서버와 대조하는 원본입니다. 학생에게 배포하지 마세요.",
             f"{lab}!/{review.PAGE}", digest(original)),
    ]


def collect(folder: Path) -> list[dict]:
    """Read a folder already checked with build_python_handoff.handoff(check=...)."""
    report, _ = review.inspect(folder, handoff.RELEASE)
    archives = {f["role"]: f for f in report["distribution"]}
    rows = []
    for page in report["pages"]:
        role, inner, payload = page["role"], page["location"], page["page_sha256"]
        path, pin = archives[role]["name"], archives[role]["sha256"]
        if role == "institution":
            edition = page["edition"]
            source = report["server_templates"][edition]
            prefix = f"{edition}/{portal.KIT_NAME}!/Autograde-Institution-Python/source/"
            rows.append(_row(page["title"], path, pin, page["notices"], "학생용 실습을 만들기 전의 원본입니다.",
                             prefix + portal.kit.LAB + "!/" + review.PAGE, payload))
            rows.append(_row(page["title"].removesuffix(" 서버 템플릿") + " 보충 고지", path, pin,
                             len(report["notices"]) - page["notices"], "학생용 실습을 만들 때 기본 고지에 추가합니다.",
                             prefix + source["wheel_file"] + "!/" + source["supplemental_file"],
                             source["supplemental_file_sha256"]))
        elif role == "cafe":
            raw = review._read(folder, role, handoff.RELEASE)
            expected = portal.delivery._pack_preview({inner: raw})
            archive = portal.kit._read(folder / handoff.CAFE_ZIP, len(expected))
            require(archive == expected, "카페 실습 ZIP과 미리보기가 다릅니다.")
            rows.append(_row(page["title"], handoff.CAFE_ZIP, digest(archive), page["notices"],
                             "미리보기와 같은 학생용 파일입니다.", inner, payload))
            rows.append(_row("카페 실습 미리보기", path, pin, page["notices"], "전달하기 전에 열어 봅니다."))
        elif role == "teaching":
            copy = "instructor-only/" + inner
            require(digest(portal.kit._read(folder / copy, _MAX_HTML)) == payload,
                    "교수자 ZIP과 바로 열기 화면이 다릅니다.")
            rows.append(_row(page["title"], path, pin, page["notices"], "교수자 전용 ZIP에 포함됩니다.", inner, payload))
            rows.append(_row(page["title"] + " 바로 열기", copy, payload, page["notices"], "교수자용 화면의 복사본입니다."))
        else:
            require(role == "student", "등록된 실습 배포 역할을 확인하세요.")
            rows.append(_row(page["title"], path, pin, page["notices"], "학생용 연습 파일입니다.", inner, payload))
    return rows + _room_rows(folder, report)
