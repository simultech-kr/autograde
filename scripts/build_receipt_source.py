"""Build and rehearse a private offline Git archive for the R10.49.62 servers."""
from argparse import ArgumentParser
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.build_compact_portal import archive, sums
from scripts.maintenance import qa_run
from scripts.receipt_source import repository as repo, replay
from scripts.qa_files import _cli_path, _read

NAME = "Autograde-Internal-Source-" + repo.RELEASE + ".zip"
TOOL = "Autograde-Replay.pyz"
SOURCE = ROOT / "scripts/receipt_source"
MODULES = ("scripts/receipt_source/repository.py", "scripts/python_trial_history.py",
           "scripts/maintenance/qa_run.py")


def contents(bundle, listing):
    repo.entries(listing)
    repo.require(repo.digest(bundle) == repo.REFERENCE["sha256"], "Git 번들 지문이 다릅니다.")
    tool = {key: _read(ROOT / key, 64 << 10) for key in MODULES}
    tool["__main__.py"] = _read(SOURCE / "replay.py", 64 << 10)
    for path, data in tool.items():
        compile(data, path, "exec")
    for folder in ("scripts", "scripts/receipt_source", "scripts/maintenance"):
        tool[folder + "/__init__.py"] = b""
    tool[repo.LIST] = listing
    files = {repo.BUNDLE: bundle, repo.LIST: listing, TOOL: archive(tool),
             "README.md": _read(ROOT / "docs/operations/server-source-62.md", 64 << 10)}
    files["SHA256SUMS"] = sums({name: repo.digest(raw) for name, raw in files.items()})
    return files


def check_zip(raw):
    with ZipFile(BytesIO(raw)) as z:
        bundle = z.read(repo.BUNDLE)
        expected = contents(bundle, z.read(repo.LIST))
    repo.require(archive(expected) == raw, "Git 보관 ZIP 전체를 다시 확인하세요.")
    return expected


def build(media, tools, output):
    update = f"Autograde-Portal-Update-{repo.RELEASE}"
    src = media / update / (update + ".zip")
    listing = repo.pinned(SOURCE / repo.LIST, 65536, repo.LIST_PIN)
    repo.require(not output.is_relative_to(tools), "빌드 도구 밖에 새 경로를 지정하세요.")
    with qa_run.attempt(output, media) as (work, report):
        reference = repo.create(ROOT, listing, work)
        repo.require(reference == repo.REFERENCE, "고정한 Git 소스와 번들 지문이 다릅니다.")
        raw = archive(contents(repo.pinned(work / repo.BUNDLE, 8 << 20, repo.REFERENCE["sha256"]), listing))
        checked = check_zip(raw)
        kit = work / "kit"
        kit.mkdir(mode=0o700)
        for name, source in checked.items():
            with (kit / name).open("xb") as out:
                out.write(source)
            repo.pinned(kit / name, 8 << 20, repo.digest(source))
        result = work / "proof"
        cmd = [sys.executable, "-ISB", str(kit / TOOL), "--bundle", str(kit / repo.BUNDLE),
               "--update", str(src), "--build-tools", str(tools), "--output", str(result)]
        subprocess.run(cmd, cwd=work, env={"PATH": os.environ.get("PATH", os.defpath), "HOME": str(work)},
                       check=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, timeout=750)
        proof = json.loads(_read(result / "summary.json", 64 << 10))
        repo.require(proof == dict(json.loads(_read(result / "verified.json", 64 << 10)), scratch_removed=True)
                     and proof["passed"] is True and proof["production_approved"] is False
                     and proof["source"] == reference and proof["update_sha256"] == replay.UPDATE
                     and set(proof["editions"]) == set(replay.ORIGINALS), "재현 검사를 완료하지 못했습니다.")
        destination = output / NAME
        with destination.open("xb") as out:
            out.write(raw)
            out.flush()
            os.fsync(out.fileno())
        check_zip(repo.pinned(destination, 8 << 20, repo.digest(raw)))
        size = sum(p.stat().st_size for p in work.rglob("*") if p.is_file() and not p.is_symlink())
        report.update(passed=True, production_approved=False, signed=False, release=repo.RELEASE,
                      temporary_file_bytes=size + proof["temporary_file_bytes"], replay=proof,
                      sha256={NAME: repo.digest(raw), **{k: repo.digest(v) for k, v in checked.items()}})
    return output / NAME


if __name__ == "__main__":
    cli = ArgumentParser(allow_abbrev=False, description=__doc__)
    for name in ("media", "build-tools", "output"):
        cli.add_argument("--" + name, type=_cli_path, required=True)
    args = cli.parse_args()
    if not (__debug__ and os.name == "posix" and sys.version_info[:2] == (3, 12)
            and os.geteuid() == os.getuid() != 0 and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode):
        cli.error("일반 계정에서 python3.12 -ISB로 실행하세요.")
    os.umask(0o077)
    print(build(args.media, args.build_tools, args.output))
