"""Build the offline classroom rehearsal guide. No network or browser scripts."""
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
import re

from scripts.qa_files import _read


_ARCHES = ("amd64", "arm64")
_EDITIONS = ("standard", "google")


def _validate(values, keys):
    if (type(values) is not dict or values.keys() != set(keys)
            or any(type(pin) is not str or not re.fullmatch("[0-9a-f]{64}", pin)
                   for pin in values.values())):
        raise ValueError("검사 도구와 설치판의 SHA-256 지문을 확인하세요.")


def _commands(arch, edition):
    tool = f"Autograde-Check-ubuntu-{arch}.pyz"
    archive = f"Autograde-Portal-{edition}.zip"
    output = f"result-{edition}-{arch}"
    cli = f"python3.12 -ISB {tool} --archive {archive}"
    yield "hash", f"sha256sum {tool} {archive}", ""
    yield "verify", f"{cli} --verify-only", ""
    yield "check", f"{cli} --check", ""
    yield "run", f"{cli} --run --output {output}", "reuse"
    yield "run", f"{cli} --run --output {output} --install-grader", "register"
    yield "report", f"{cli} --verify-report {output}", ""


def render(pins: dict[str, str], archives: dict[str, str]) -> bytes:
    """Render from approved digests only. Filenames and shell arguments are fixed."""
    _validate(pins, _ARCHES)
    _validate(archives, _EDITIONS)
    page = _read(Path(__file__).with_name("field.html"), 64 << 10).decode("utf-8")
    styles = page.split("<style>", 1)[1].split("</style>", 1)[0]
    page = page.replace("@CSP@", b64encode(sha256(styles.encode()).digest()).decode("ascii"))
    for key, digest in (pins | archives).items():
        page = page.replace(f"@{key}@", digest)
    sections = {}
    for arch in _ARCHES:
        for edition in _EDITIONS:
            for step, value, image in _commands(arch, edition):
                attrs = f'data-step="{step}" data-arch="{arch}" data-edition="{edition}"'
                if image:
                    attrs += f' data-image="{image}"'
                sections.setdefault(step, []).append(f'<code {attrs}>{value}</code>')
    for step, commands in sections.items():
        page = page.replace(f"@{step}@", "\n".join(commands))
    if re.search(r"@[a-zA-Z]+@", page):
        raise ValueError("점검 안내에 남은 표시를 확인하세요.")
    return page.encode("utf-8")
