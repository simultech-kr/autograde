"""Assemble a reproducible R10.49.46 installation, classroom and recovery walkthrough."""
from argparse import ArgumentParser
from hashlib import sha256
from html import unescape
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import pack_quiz_restore as prior, python_source_4946 as release

VERSION = "R10.49.46"
NAME = "Autograde-Python-Setup-" + VERSION
SERVER = {
    "README.md": "4f9bfa64333e89545b60ad0de5b2aa95d4b8d36ce3de1d8855d9bea1e10fe335",
    "CHECK.json": "709c1067bf8ec804792347fce3fc0cb59ea3afb9b1288a9cdd7709504adc1268",
    **{f"server/{edition}.tar.gz": pin for edition, (_, pin) in release.ARCHIVES.items()},
}
RECOVERY = {
    "python_source_4930.py": release.ENGINE,
    "python_source_4946.py": "8c49da622d622d28bc1f8f6336ddfc4435c59ed91c9a2c18161e0a1b8fab6afa",
    "python_source_base_4946.json": release.BASE_HASH,
}
BOUNDARY = ("신규 시험 설치 전용입니다. 기존 서버에 덮어쓰지 마세요. 복원할 때는 R10.49.46에서 만든 백업을 "
            "사용하고 설치 판과 기관 설치 ID, 설치 경로가 모두 일치하는지 확인하세요.")
once = prior.once


def guide(raw):
    parts = raw.decode().split("\n## ")
    if len(parts) != 11 or not parts[3].startswith("채점 작업자 설정 확인\n"):
        raise ValueError("새 평가판의 설치 지침을 확인하세요.")
    # Fold the worker recommendation into the first of the six teaching steps.
    _, workers = parts.pop(3).split("\n", 1)
    parts[1] = parts[1].rstrip() + "\n\n" + workers.strip() + "\n\n" + BOUNDARY + "\n"
    markdown, page = prior.guide_and_start("\n## ".join(parts).encode())
    page = once(page.decode(), "기관 평가판 · R10.49.45", "기관 평가판 · " + VERSION)
    page = once(page, "R10.49.45 · 공용 실습실", VERSION + " · 공용 실습실")
    page = once(page, "기존 수업 폴더에는 덮어쓰지 마세요.", BOUNDARY)
    page = once(page, "수업 보관이나 삭제는", "다른 판 또는 이전 버전의 백업은 사용하지 마세요. 수업 보관이나 삭제는")
    lab = "Autograde-Ubuntu-Field-"
    markdown = once(markdown.decode(), "R10.49.44`는", VERSION + "`은")
    return markdown.encode(), once(page, lab + "R10.49.44", lab + VERSION).encode()


def operator():
    # Preserve the reviewed CLI invocations and compare again after rendering.
    raw = prior.pin(ROOT / "docs/operations/python-quiz-recovery-operator.md", prior.OPERATOR)
    note = ("3단계 A에서는 최신 사본과 과제 이력도 대조합니다. 3단계 B에서는 교수자와 담당자가 "
            "별도 기록으로 직접 확인해야 합니다. " + BOUNDARY)
    pages = []
    for text in (raw.decode(), prior.runbook(raw).decode()):
        text = once(text, "R10.49.44·R10.49.45를", VERSION + "을")
        original, = re.findall(r"R10\.49\.44는 A에서 .*?직접 복원하지 마세요\.", text)
        text = once(text, original, note)
        text = once(text, ".45는 이때", "이 버전은 이때")
        text = once(text, ".45에서는 ", "")
        text = once(text, " .44에는 이 항목이 없습니다.", "")
        pages.append(text.replace("(.45)", ""))
    commands = re.findall(r'<pre class="bash" tabindex="0"><code>(.*?)</code></pre>', pages[1], re.S)
    if len(commands) != 9 or [unescape(c) for c in commands] != re.findall(r"\x60{3}bash\n(.*?)\n\x60{3}", pages[0], re.S):
        raise ValueError("운영 명령이 안내서와 다릅니다.")
    return tuple(text.encode() for text in pages)


def prepare():
    base = prior.old.prepare().decode()
    for edition, (_, digest) in release.ARCHIVES.items():
        name = f"server/{edition}.tar.gz"
        base = once(base, prior.old.PINS[name] + "  " + name, digest + "  " + name)
    # The archive hashes above remain independent of the user-visible checksum list.
    return once(base, "if ! verify_archives <<'ARCHIVES'", """for part in server recovery SHA256SUMS server/standard.tar.gz server/google.tar.gz; do
    if [ -L "$part" ]; then
        echo "연결된 파일을 사용할 수 없습니다. 새 폴더에 원본 ZIP을 풀어 주세요." >&2
        exit 1
    fi
done
if ! verify_archives <<'ARCHIVES'""").encode()


def assemble(folder):
    files = {name: prior.pin(folder.absolute() / name, digest) for name, digest in SERVER.items()}
    check = json.loads(files["CHECK.json"])
    if (check["candidate"] != VERSION or check["new_install_only"] is not True
            or set(check["editions"]) != {"standard", "google"}
            or any(meta["source_commit"] != release.BASE or meta["production_approved"] is not False
                   or meta["trial"] is not True or meta["sha256"] != SERVER[f"server/{key}.tar.gz"]
                   for key, meta in check["editions"].items())):
        raise ValueError("기관 시험용 설치본의 원본을 확인하세요.")
    files["README.md"], files["START.html"] = guide(files["README.md"])
    files["BACKUP.md"], files["BACKUP.html"] = operator()
    files["CHECK.html"] = once(prior.dashboard().decode(), "기관 평가판 R10.49.45", "기관 평가판 " + VERSION).encode()
    files["Python-Class.html"] = once(prior.old.walkthrough(), "기관 평가판 R10.49.44 ·",
                                      VERSION + " 수업 안내 · R10.49.44에서 촬영한 화면입니다.").encode()
    files["prepare.sh"] = prepare()
    for name, digest in RECOVERY.items():
        files["recovery/" + name] = prior.pin(ROOT / "scripts" / name, digest)
    recovery = prior.support("RECOVER.md").decode()
    recovery = once(recovery, "R10.49.45", VERSION).replace("python_source_4945.py", "python_source_4946.py")
    files["recovery/RECOVER.md"] = once(recovery, prior.release.BASE, release.BASE).encode()
    files["SHA256SUMS"] = "".join(f"{sha256(data).hexdigest()}  {name}\n"
                                  for name, data in sorted(files.items())).encode("ascii")
    return files


def pack(folder, output):
    output = output.absolute()
    if (output.name != NAME + ".zip" or output.parent.resolve(strict=True) != output.parent
            or os.path.lexists(output)):
        raise ValueError("빈 위치에 새 파일을 지정하세요. " + NAME + ".zip")
    files = assemble(folder)
    with TemporaryDirectory(dir=output.parent) as tmp:
        path = Path(tmp) / output.name
        with ZipFile(path, "x") as archive:
            for name, data in sorted(files.items()):
                item = ZipInfo(NAME + "/" + name)
                item.create_system = 3
                item.external_attr = 0o100600 << 16
                item.compress_type = ZIP_STORED if name.endswith(".gz") else ZIP_DEFLATED
                archive.writestr(item, data)
        with ZipFile(path) as archive:
            if len(files) != len(archive.namelist()) or any(archive.read(NAME + "/" + n) != b for n, b in files.items()):
                raise ValueError("ZIP에 들어간 파일과 원본이 다릅니다.")
        digest = sha256(path.read_bytes()).hexdigest()
        path.chmod(0o600)
        os.link(path, output)
    return digest


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--server", type=Path, required=True, help="Folder containing README.md, CHECK.json and server/")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        print(pack(args.server, args.output), args.output.name, sep="  ")
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
