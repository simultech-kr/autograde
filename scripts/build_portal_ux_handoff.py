"""Prepare a private evaluation folder containing only the five verified .50 ZIPs."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
from html.parser import HTMLParser
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.build_portal_receiving import UX_OPERATOR, UX_PACKAGES, UX_RELEASE
from scripts.delivery_signature.verify import _regular

NAMES = {
    "VERIFY": f"Autograde-Portal-Verify-{UX_RELEASE}.zip",
    "OPERATOR": UX_OPERATOR,
    "FIELD": f"Autograde-Ubuntu-Field-{UX_RELEASE}.zip",
    "INVENTORY": f"Autograde-Portal-Inventory-{UX_RELEASE}.zip",
    "EVIDENCE": f"Autograde-Portal-Evidence-{UX_RELEASE}.zip",
}
PINS = {
    "VERIFY": "bb078e39150e7f7d25255ac53b82782a499df195d6f506c858c32f539f942add",
    "OPERATOR": UX_PACKAGES[UX_OPERATOR][3],
    "FIELD": "fd661fcd6a2ed4e644e41222389a2c0020eb6337a79baf21c3fda0516fa51b69",
    "INVENTORY": "325ba129839590d9f848d2b027b6825ebce2699b79ef4f8e11c91d4d002f0495",
    "EVIDENCE": "f05d257f380dda78798ad876fa18cec21ec5c708636c8cdf51c65b813f1a38c3",
}
TEMPLATE = ROOT / "scripts/portal_ux_handoff.html"
TEMPLATE_SHA = "3018b12c1df1514e9a3b66869d13fc6cd5a346bdb495f7b34887f0e118f50703"


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.targets = []

    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if tag == "a" and key == "href":
                self.targets.append(value)
            elif key in ("href", "src", "action") or tag in ("script", "form", "iframe"):
                raise ValueError("허용하지 않은 외부 연결입니다.")


def pages():
    with _regular(TEMPLATE) as (source, length):
        raw = source.read(64 << 10)
    if length != len(raw) or sha256(raw).hexdigest() != TEMPLATE_SHA:
        raise ValueError("기관용 안내 화면 원본을 확인하세요.")
    html = raw.decode()
    paths = {**NAMES, "SUMS": "SHA256SUMS"}
    for key, name in paths.items():
        marker = f"@@{key}@@"
        if html.count(marker) != 1:
            raise ValueError(f"연결 대상을 확인하세요. {key}")
        html = html.replace(marker, name)
    links = Links()
    links.feed(html)
    if sorted(links.targets) != sorted(paths.values()) or "@@" in html or UX_RELEASE not in html:
        raise ValueError("기관용 안내 화면의 링크와 버전을 확인하세요.")
    page = html.encode()
    pins = {name: PINS[key] for key, name in NAMES.items()}
    pins["START.html"] = sha256(page).hexdigest()
    sums = "".join(f"{pin}  {name}\n" for name, pin in sorted(pins.items())).encode()
    return {"START.html": page, "SHA256SUMS": sums}


def _copy(path, output):
    # On APFS a copy-on-write clone shares storage without hard-linking files.
    # Verify the independent destination even when the OS made a clone.
    with _regular(path) as (stream, length):
        if not 0 < length <= 640 << 20:
            raise ValueError("파일 크기를 확인하세요.")
        if sys.platform == "darwin":
            status = subprocess.run(["/bin/cp", "-c", str(path), str(output)],
                                    capture_output=True, timeout=90)
            if status.returncode:
                output.unlink(missing_ok=True)
        if not output.exists():
            with output.open("xb") as dest:
                shutil.copyfileobj(stream, dest, 1 << 20)
    output.chmod(0o600)


def check(folder):
    folder = folder.absolute()
    meta = pages()
    if folder.resolve(strict=True) != folder or {p.name for p in folder.iterdir()} != set(NAMES.values()) | set(meta):
        raise ValueError("기관용 폴더에는 지정한 ZIP 5개와 안내 화면, 지문 목록만 있어야 합니다.")
    for key, name in NAMES.items():
        with _regular(folder / name) as (stream, length):
            if not 0 < length <= 640 << 20 or file_digest(stream, "sha256").hexdigest() != PINS[key]:
                raise ValueError(f"확인한 판본과 다른 파일입니다. {name}")
    for name, data in meta.items():
        with _regular(folder / name) as (stream, length):
            if length != len(data) or stream.read() != data:
                raise ValueError(f"기관용 안내 파일이 다릅니다. {name}")
    return sha256(meta["SHA256SUMS"]).hexdigest()


def assemble(source, output):
    source, output = source.absolute(), output.absolute()
    if output.parent.resolve(strict=True) != output.parent or os.path.lexists(output):
        raise ValueError("기존 파일과 겹치지 않는 새 폴더를 지정하세요.")
    meta = pages()
    with TemporaryDirectory(dir=output.parent) as tmp:
        staged = Path(tmp) / "review"
        staged.mkdir(mode=0o700)
        for key, name in NAMES.items():
            parent = source if key == "OPERATOR" else source / Path(name).stem
            _copy(parent / name, staged / name)
        for name, data in meta.items():
            with (staged / name).open("xb") as dst:
                dst.write(data)
        result = check(staged)
        if os.path.lexists(output):
            raise FileExistsError("출력 경로가 이미 있습니다.")
        staged.rename(output)
    return result


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_mutually_exclusive_group(required=True)
    commands.add_argument("--prepare", nargs=2, type=Path, metavar=("INPUT", "NEW_FOLDER"), action="append")
    commands.add_argument("--check", type=Path, action="append")
    opts = parser.parse_args()
    if len(opts.prepare or opts.check) != 1:
        parser.error("경로를 한 번만 입력하세요.")
    try:
        pin = assemble(*opts.prepare[0]) if opts.prepare else check(opts.check[0])
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        parser.exit(1, f"자료 확인 중단 · {exc}\n")
    print(f"{pin}  SHA256SUMS")
