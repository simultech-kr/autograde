"""Build just two instructor installers and their reproducible source in a private workspace.

Run portal_source_bundle.py --inspect first. Only an independently reviewed input
fingerprint permits execution of build code. No existing checkout is modified.
"""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
from scripts import portal_source_bundle as source
from scripts.institution_receiving.receive import _publish, _write
from scripts.maintenance import qa_run
from scripts.portal_installer.prepare import verified_server
from scripts.qa_files import _cli_path, _read, _require

EDITIONS = ("standard", "google")
SOURCE = {"inputs.json", "server.bundle", "source.json"}
MEDIA = {"START.html", "release.json", *("Autograde-Portal-" + k + ".zip" for k in EDITIONS)}


def _json(data):
    return (json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode()


def _inventory(directory, names):
    return "".join(f"{sha256(_read(directory / name, 80 << 20)).hexdigest()}  {name}\n"
                   for name in sorted(names)).encode()


def _contents(directory, expected, folders=False):
    _require(directory.resolve(strict=True) == directory and directory.is_dir()
             and set(directory.iterdir()) == {directory / name for name in expected}
             and all(not p.is_symlink() and (p.is_dir() if folders else p.is_file())
                     for p in directory.iterdir()), "검토용 파일 구성과 경로를 확인하세요.")


def verify(path, pin):
    """No execution of code from the candidate or the source archive."""
    _contents(path, {"source", "portal"}, folders=True)
    manifest = {}
    for name, members in (("source", SOURCE), ("portal", MEDIA)):
        folder = path / name
        _contents(folder, members | {"SHA256SUMS"})
        listing = _inventory(folder, members)
        _require(_read(folder / "SHA256SUMS", 8192) == listing, "파일 지문이 다릅니다.")
        manifest[name] = sha256(listing).hexdigest()
    _require(sha256(_json(manifest)).hexdigest() == pin, "별도 보관한 후보판 지문과 다릅니다.")
    return manifest


def _run(repo, args, log):
    env = dict(PATH=os.environ.get("PATH", os.defpath), HOME=str(repo.parent), LC_ALL="C", TZ="UTC",
               GIT_CEILING_DIRECTORIES=str(repo.parent), GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="core.hooksPath", GIT_CONFIG_VALUE_0=os.devnull,
               GIT_ALLOW_PROTOCOL="", GIT_TERMINAL_PROMPT="0", GIT_ATTR_NOSYSTEM="1", UV_OFFLINE="1")
    with log.open("xb") as output:
        subprocess.run([sys.executable, "-ISB", *args], cwd=repo, env=env, stdin=subprocess.DEVNULL,
                       stdout=output, stderr=subprocess.STDOUT, timeout=600, check=True)


def _build_pair(work, stage, info, tools, lab):
    repo = source.history._init(work, bare=False)
    bundle = stage / "source/server.bundle"
    _require(sha256(_read(bundle, 80 << 20)).hexdigest() == info["bundle_sha256"], "소스 번들을 확인하세요.")
    git = source._git
    git(repo, "bundle", "unbundle", str(bundle))
    git(repo, "update-ref", "refs/heads/main", info["source_commit"])
    git(repo, "read-tree", "HEAD")
    git(repo, "checkout-index", "--all")
    original = _read(stage / "source/inputs.json", 2 << 20)
    _require(_json(source.inspect(repo)[0]) == original, "복원한 설치 입력이 다릅니다.")
    pack = ["scripts/pack_portal_trial.py", "--server", work, "--output", stage / "portal"]
    for edition in EDITIONS:
        print(f"서버 패키지 생성 · {edition}", flush=True)
        tar = work / (edition + ".tar.gz")
        args = ["scripts/build_python_institution.py", "--trial", "--build-tools", tools,
                "--python-lab", lab, "--output", tar]
        if edition == "google":
            args.append("--with-google")
        _run(repo, args, work / (edition + ".log"))
        pack.extend(["--" + edition + "-sha256", sha256(_read(tar, 32 << 20)).hexdigest()])
    _run(repo, pack, work / "pack.log")
    _require(not git(repo, "status", "--porcelain") and _json(source.inspect(repo)[0]) == original,
             "빌드 중 소스가 변경됐습니다.")
    manifest = json.loads(_read(stage / "portal/release.json", 8192))
    _require(manifest["source_commit"] == info["source_commit"] and not manifest["modified"]
             and manifest["trial"] is True and manifest["production_approved"] is False
             and set(manifest["editions"]) == set(EDITIONS), "설치판의 소스 기록을 확인하세요.")
    for edition, item in manifest["editions"].items():
        name = f"Autograde-Portal-{edition}.zip"
        raw = _read(stage / "portal" / name, 34 << 20)
        _require(item["file"] == name and sha256(raw).hexdigest() == item["zip_sha256"], "설치 ZIP이 다릅니다.")
        verified_server(BytesIO(raw), edition, item["server_sha256"])
    return manifest


def build(output, expected, tools, lab):
    _require(output.parent.resolve(strict=True) == output.parent and not os.path.lexists(output)
             and ".git" not in output.parts and not output.is_relative_to(ROOT / "src")
             and not output.is_relative_to(ROOT / "web"), "소스 경로 밖에 새 전용 폴더를 지정하세요.")
    tools, lab = source.history._physical(tools), source.history._physical(lab)
    inputs = source.inspect(ROOT)[0]
    _require(inputs["inputs_sha256"] == expected, "검토한 입력과 현재 소스가 다릅니다.")
    with qa_run.attempt(output, tools, preserve_busy=sys.platform == "darwin") as (work, report):
        stage = work / "candidate"
        folder = stage / "source"
        folder.mkdir(parents=True, mode=0o700)
        info = source.create(ROOT, folder / "server.bundle", expected)
        _write(folder / "inputs.json", _json(inputs))
        _write(folder / "source.json", _json(info))
        _write(folder / "SHA256SUMS", _inventory(folder, SOURCE))
        manifest = _build_pair(work, stage, info, tools, lab)
        pin = sha256(_json({n: sha256(_read(stage / n / "SHA256SUMS", 8192)).hexdigest()
                            for n in ("source", "portal")})).hexdigest()
        verify(stage, pin)
        _require(source.inspect(ROOT)[0] == inputs, "작업 중 원본이 변경되어 별도로 보존합니다.")
        _publish(stage, output / "candidate")
        verify(output / "candidate", pin)
        report.update(passed=True, production_approved=False, inputs_sha256=expected,
                      source_commit=info["source_commit"], candidate_sha256=pin,
                      installers={k: v["zip_sha256"] for k, v in manifest["editions"].items()})
    saved = json.loads(_read(output / "summary.json", 8192))
    _require(saved == dict(report, scratch_removed=True), "사용 중인 파일이 있습니다. 정리 상태를 확인하세요.")
    return saved


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="action", required=True)
    make = commands.add_parser("build", allow_abbrev=False)
    for name in ("build-tools", "python-lab", "output"):
        make.add_argument("--" + name, type=_cli_path, required=True)
    make.add_argument("--expected-inputs-sha256", required=True)
    check = commands.add_parser("verify", allow_abbrev=False)
    check.add_argument("--candidate", type=_cli_path, required=True)
    check.add_argument("--candidate-sha256", required=True)
    args = parser.parse_args()
    if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and sys.platform in ("linux", "darwin")):
        parser.error("Use Python 3.12 -ISB on Ubuntu or macOS")
    os.umask(0o077)
    if args.action == "build":
        result = build(args.output, args.expected_inputs_sha256, args.build_tools, args.python_lab)
    else:
        result = verify(args.candidate, args.candidate_sha256)
    print(_json(result).decode(), end="")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.SubprocessError, RuntimeError) as error:
        reason = str(error) if isinstance(error, ValueError) else type(error).__name__
        raise SystemExit(f"기관 평가판 점검 중단 · {reason} · 새 작업 폴더의 검사 기록을 확인하세요.") from None
