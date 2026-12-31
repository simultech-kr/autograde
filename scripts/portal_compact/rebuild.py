"""Make a small offline companion for stations retaining the preceding installation ZIP.

Keep verbatim ZIP framing from each build. The only omitted ranges are the
unchanged dependency archive and the server already supplied in the update.
Recompression could otherwise give a different installer on another system.
"""
from io import BytesIO
from pathlib import Path
import struct
from zipfile import ZIP_STORED, ZipFile

from scripts.build_cohort_receiving import _read
from scripts.build_compact_portal import archive, encode
from scripts.institution_packages import digest, require
from scripts.portal_intake import catalog


def _pins(source):
    listing = _read(catalog.ASSETS / f"compact{source.VERSION[-2:]}/SHA256SUMS", 4096)
    require(digest(listing) == source.SUMS_PIN, "설치본의 지문 목록을 확인하세요.")
    return {name: h for h, name in (s.split("  ") for s in listing.decode("ascii").splitlines())
            if name.endswith(".zip")}


def _range(raw, entry):
    offset = entry.header_offset
    filename, extra = struct.unpack_from("<HH", raw, offset + 26)
    start = offset + 30 + filename + extra
    end = start + entry.file_size
    require(entry.compress_type == ZIP_STORED and entry.compress_size == entry.file_size and
            0 < offset < start < end < len(raw), "원본 설치 파일의 구성을 확인하세요.")
    return start, end


def build(media, number=53):
    require(number in catalog.SERIES, "재구성할 버전을 확인하세요.")
    release = catalog.SERIES[number]
    old, new = _pins(release.previous), _pins(release)
    require(old.keys() == new.keys() and len(new) == 6, "설치본 6개를 확인하세요.")
    inputs = catalog.expected(number)
    main = _read(Path(__file__).with_name("reassemble.py").resolve(), 32 << 10)
    if number > 53:
        main = main.replace(b".53", f".{number}".encode()).replace(b".52", f".{number - 1}".encode())
    files = {"__main__.py": main}
    records = {}
    for name, target in sorted(new.items()):
        edition = name.split("-")[2]
        outer = name.replace("Compact-", f"Server-{release.VERSION}-")
        raw = _read(catalog.source(media, outer, release=number), 160 << 20)
        require(digest(raw) == inputs[outer], "통합 설치본 지문을 확인하세요.")
        with ZipFile(BytesIO(raw)) as kit:
            inner = kit.read(name)
        del raw
        require(digest(inner) == target, "내부 설치본 지문을 확인하세요.")
        with ZipFile(BytesIO(inner)) as kit:
            first, second = _range(inner, kit.getinfo("packages.zip"))
            third, fourth = _range(inner, kit.getinfo("server.tar.gz"))
        require(second <= third and digest(inner[third:fourth]) == release.ARCHIVES[edition],
                "갱신 서버와 설치 서버가 다릅니다.")
        for pos, data in enumerate((inner[:first], inner[second:third], inner[fourth:])):
            files[f"{name}.{pos}"] = data
        del inner
        records[name] = {"input": old[name], "output": target, "edition": edition}
    files["index.json"] = encode({"kits": records, "update": inputs[release.UPDATE]})
    return archive(files)
