"""Build and apply an isolated Next.js 16.4.6 semver derivative for review.

  python3 -IB scripts/next_semver_rebuild.py build --output ./candidate
  # In a disposable web copy, after npm ci --ignore-scripts and BEFORE next build:
  python3 -IB scripts/next_semver_rebuild.py apply --web ./isolated-web --candidate ./candidate
  python3 -IB scripts/next_semver_rebuild.py verify --web ./isolated-web --candidate ./candidate

Only build needs Node 26 and the repository tools. For an offline build, use
--inputs DIR with taskfile.js, pnpm-lock.yaml, ncc-0.38.4.tgz, semver-7.3.2.tgz
and semver-7.8.6.tgz. apply and verify are standalone, offline, use no package
scripts and write a JSON receipt to stdout. Save it outside web.
The original lock, distribution archives and upstream SBOM stay unchanged.
Do not use on a live server. Reinstall from the original lock to revert.
"""
from __future__ import annotations

import argparse
from base64 import b64decode
import ctypes
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile

NEXT = "https://raw.githubusercontent.com/vercel/next.js/54b876b6b161b0ecda19562eb264bec637e60d6d/"
NPM = "https://registry.npmjs.org/"
INPUTS = {
    NEXT + "packages/next/taskfile.js": "07a09b731c54c8fb34bbf2fd8a6b461a84f1360043692d98bb4cdbf50daf86dd",
    NEXT + "pnpm-lock.yaml": "0088a7882b8dbf35ecc9b828ead837bba4ac1d1f23f31adfed119515840f4924",
    NPM + "@vercel/ncc/-/ncc-0.38.4.tgz": "288fd3538e04a96df50fea256e849ada51c9dfcf4541a6f637c4b6eb5facb845",
    NPM + "semver/-/semver-7.3.2.tgz": "a16a584af6fd9984d2d9e9c2adcd6adaf1ebfadf6a94a46ceee540e84ee91989",
    NPM + "semver/-/semver-7.8.6.tgz": "c6584c324e8b1e5d0403c6c16ee2b25dd61567c13f0449a58820350c21cd71bf",
}
NEXT_SRI = "sha512-QZJiYhaZLJMo2KpkQGQIwvmd79WVsAWeYIU554a8d7zArS3si/IRy3lBNV/rtYhE70oLwdLYhPAXLPx8HwcwtA=="
SEMVER_SRI = "sha512-9lpSSU4Mly3mrtruwLs1eLK6+gzbzqeBFwRNjIjE+9LuDpWdYctrQlQ3ej1Ilgi7gknpsTRnPoLP8DpCHqHIJw=="
NEXT_MANIFEST = "ed29e68845a44d4cd30518dd0df0554fcf6f6ada99b81f4e8798d26dc6964f82"
TARGET = Path("node_modules/next/dist/compiled/semver")
ORIGINAL = {
    "index.js": "06aae39c6ddd702bd80a5e1e6bdaf954f515fe00e29293fd4484970a5c839423",
    "package.json": "3b7c2da335e6f7d178a13d32917fc6ad85d62e6ca2cda2513e52815aa7ca95e9",
    "LICENSE": "4ec3d4c66cd87f5c8d8ad911b10f99bf27cb00cdfcff82621956e379186b016b",
}
UPDATED = {
    "index.js": "4543a279af825d1726631a9a771b5dd01f7cfe082d834cecb2bc647fb347d4da",
    "package.json": "3718b73180a4d594d8f40aee5595a1156da3b070fce30b70c5aa3a5116d769bf",
    "LICENSE": ORIGINAL["LICENSE"],
}
STAGE = ".autograde-semver-7.8.6"

# Read-only compiler in an isolated pnpm layout. Never invoke upstream tasks,
# package entry points or install scripts. Emit only the requested three files.
DRIVER = r"""
const fs = require('node:fs')
const assert = require('node:assert/strict')
const root = process.cwd()
assert(process.permission && !process.permission.has('fs.write', root))
const ncc = require(root + '/node_modules/.pnpm/@vercel+ncc@0.38.4/node_modules/@vercel/ncc')
async function run() {
  const {spec, options} = JSON.parse(fs.readFileSync('plan.json'))
  const dir = root + '/node_modules/.pnpm/' + spec + '/node_modules/semver/'
  const {name, main, license, author} = JSON.parse(fs.readFileSync(dir + 'package.json'))
  assert(name === 'semver' && main === 'index.js' && license === 'ISC')
  process.chdir(root + '/packages/next')
  const {code, assets} = await ncc(dir + main, {
    filename: main, minify: true, assetBuilds: true, cache: false, quiet: true, packageName: name, ...options
  })
  assert.deepEqual(Object.keys(assets), [])
  const files = {
    'index.js': code,
    'package.json': JSON.stringify({name, main, ...(author && {author}), license}) + '\n',
    LICENSE: fs.readFileSync(dir + 'LICENSE')
  }
  for (const key in files) files[key] = Buffer.from(files[key]).toString('base64')
  process.stdout.write(JSON.stringify(files))
}
run().catch(e => { console.error(String(e).slice(0,400)); process.exitCode = 1 })
"""


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def provenance():
    return dict(schema="autograde.next-semver-derivative.v1", production_approved=False,
                scope=str(TARGET), upstream="next@16.4.6", upstream_integrity=NEXT_SRI,
                upstream_manifest_sha256=NEXT_MANIFEST, license="ISC",
                compiler="@vercel/ncc@0.38.4", driver_sha256=digest(DRIVER.encode()),
                sources_sha256=INPUTS, replacement_integrity=SEMVER_SRI,
                original=dict(component="semver@7.3.2", files_sha256=ORIGINAL),
                replacement=dict(component="semver@7.8.6", files_sha256=UPDATED))


def receipt():
    return (json.dumps(provenance(), indent=2, sort_keys=True) + "\n").encode()


def directory(path):
    path = path.absolute()
    require(path.resolve(strict=True) == path and path.is_dir(), f"일반 디렉터리가 아닙니다. {path}")
    return path


def read_file(path, limit=128 << 10):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= limit,
            f"링크 또는 규격 외 파일입니다. {path.name}")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        require(os.path.samestat(info, os.fstat(stream.fileno())), "점검 중 파일이 바뀌었습니다.")
        data = stream.read(limit + 1)
    require(len(data) == info.st_size, "점검 중 파일 크기가 바뀌었습니다.")
    return data


def hashes(files):
    return {name: digest(data) for name, data in files.items()}


def tree(path):
    require({p.name for p in directory(path).iterdir()} == ORIGINAL.keys(), "semver 파일 목록이 다릅니다.")
    return {name: read_file(path / name) for name in ORIGINAL}


def candidate(path):
    path = directory(path)
    require({p.name for p in path.iterdir()} == {"semver", "provenance.json"}
            and read_file(path / "provenance.json") == receipt(), "파생 패키지 출처 기록이 다릅니다.")
    files = tree(path / "semver")
    require(hashes(files) == UPDATED, "파생 패키지 SHA-256이 다릅니다.")
    return files


def source(url, inputs):
    if inputs:
        data = read_file(directory(inputs) / url.rsplit("/", 1)[1], 8_000_000)
    else:
        data = subprocess.check_output(["/usr/bin/curl", "-q", "--proto", "=https", "-fsS",
                                        "--connect-timeout", "8", "--max-time", "45",
                                        "--max-filesize", "8000000", "--retry", "1", url], timeout=110)
    require(digest(data) == INPUTS[url], "빌드 입력의 SHA-256이 다릅니다.")
    return data


def compile_files(root, node, job, expected):
    (root / "plan.json").write_text(json.dumps(job))
    result = subprocess.check_output([node, "--permission", f"--allow-fs-read={root}", "--no-addons",
                                      "-e", DRIVER], cwd=root, env={"HOME": str(root)},
                                     stdin=subprocess.DEVNULL, timeout=60)
    files = {k: b64decode(v, validate=True) for k, v in json.loads(result).items()}
    require(hashes(files) == expected, "고정된 ncc 빌드 결과를 재현하지 못했습니다.")
    return files


def rebuild(root, inputs):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import collect_mac_trial_ncc as ncc
    finally:
        sys.path.pop(0)
    node = shutil.which("node")
    require(node and subprocess.check_output([node, "--version"], env={}, timeout=6).startswith(b"v26."),
            "후보를 만들려면 Node.js 26이 필요합니다.")
    data = {url.rsplit("/", 1)[1]: source(url, inputs) for url in INPUTS}
    jobs, packages, _ = ncc.plan(data["pnpm-lock.yaml"], data["taskfile.js"])
    original, = [job for job in jobs if job["directory"] == "semver"]
    require(original["spec"] == "semver@7.3.2", "원본 semver 버전이 다릅니다.")
    store = root / "node_modules/.pnpm"
    (root / "packages/next").mkdir(parents=True)
    for spec in ("@vercel/ncc@0.38.4", original["spec"], "semver@7.8.6"):
        name, version = spec.rsplit("@", 1)
        archive = data[name.split("/")[-1] + "-" + version + ".tgz"]
        sri = SEMVER_SRI if spec == "semver@7.8.6" else packages[spec.replace("/", "+")]["integrity"]
        ncc.unpack(store / spec.replace("/", "+") / "node_modules" / name, archive, sri)
    compile_files(root, node, original, ORIGINAL)
    return compile_files(root, node, dict(original, spec="semver@7.8.6"), UPDATED)


def build(output, inputs=None):
    if output.exists():
        candidate(output)
        return "already_built"
    parent = directory(output.parent)
    with tempfile.TemporaryDirectory(dir=parent) as tmp:
        root = Path(tmp)
        files = rebuild(root, inputs)
        stage = root / "candidate"
        (stage / "semver").mkdir(parents=True)
        (stage / "provenance.json").write_bytes(receipt())
        for name, data in files.items():
            (stage / "semver" / name).write_bytes(data)
        candidate(stage)
        require(not os.path.lexists(output), "출력 경로가 이미 있습니다.")
        stage.rename(output)
    return "built"


def check_install(web):
    lock = json.loads(read_file(web / "package-lock.json", 2 << 20))["packages"]
    for name, version, sri in (("next", "16.4.6", NEXT_SRI), ("semver", "7.8.6", SEMVER_SRI)):
        item = lock["node_modules/" + name]
        require(item["version"] == version and item["integrity"] == sri
                and item["resolved"] == f"{NPM}{name}/-/{name}-{version}.tgz",
                f"설치 잠금 파일의 {name} 원본이 다릅니다.")
    host = directory(web / "node_modules/next")
    require(digest(read_file(host / "package.json")) == NEXT_MANIFEST, "설치한 Next.js 원본 정보가 다릅니다.")


def exchange(fd):
    # Both hosts expose a single atomic directory exchange, flag value 2.
    # Never fall back to three independent writes or an unlink/rename gap.
    name = {"darwin": "renameatx_np", "linux": "renameat2"}.get(sys.platform)
    swap = getattr(ctypes.CDLL(None, use_errno=True), name, None) if name else None
    require(swap is not None, "원자적 디렉터리 교환을 지원하는 macOS 또는 Linux가 필요합니다.")
    swap.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    if swap(fd, os.fsencode(STAGE), fd, b"semver", 2) != 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))


def install(fd, target, files):
    stage = target.with_name(STAGE)
    mode = target.stat().st_mode & 0o777
    require(mode & 0o700 == 0o700, "설치본 소유자의 읽기·쓰기·실행 권한을 확인하세요.")
    os.mkdir(STAGE, mode=0o700, dir_fd=fd)
    cleanup = True
    try:
        for name, data in files.items():
            with (stage / name).open("xb") as f:
                f.write(data)
                os.fchmod(f.fileno(), (target / name).stat().st_mode & 0o777)
        stage.chmod(mode)
        require(hashes(tree(stage)) == UPDATED and hashes(tree(target)) == ORIGINAL,
                "설치 준비 중 파일이 변경되었습니다.")
        require(os.path.samestat(os.fstat(fd), target.parent.stat()), "설치 경로가 변경되었습니다.")
        exchange(fd)
        # Until both sides verify, leave the backup intact if rollback itself fails.
        cleanup = False
        try:
            require(hashes(tree(target)) == UPDATED and hashes(tree(stage)) == ORIGINAL,
                    "교체 직후 원본 또는 후보 검증에 실패했습니다.")
        except BaseException:
            exchange(fd)
            cleanup = True
            raise
        cleanup = True
    finally:
        if cleanup:
            # Only our three filenames. Never recurse into a stray directory.
            stage_fd = os.open(STAGE, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY, dir_fd=fd)
            try:
                for name in ORIGINAL:
                    try:
                        os.unlink(name, dir_fd=stage_fd)
                    except FileNotFoundError:
                        pass
            finally:
                os.close(stage_fd)
            os.rmdir(STAGE, dir_fd=fd)


def apply(web, bundle, *, verify=False):
    require(sys.platform in ("darwin", "linux"), "macOS 또는 Linux 시험 설치본만 지원합니다.")
    import fcntl

    web = directory(web)
    scripts = Path(__file__).resolve().parent
    require(verify or not (scripts / "collect_mac_trial_ncc.py").is_file() or web != scripts.parent / "web",
            "저장소의 web 원본을 변경할 수 없습니다. 격리된 npm ci 설치본에서 실행하세요.")
    files = candidate(bundle)
    target = directory(web / TARGET)
    fd = os.open(target.parent, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        check_install(web)
        require(not os.path.lexists(target.with_name(STAGE)), "이전 교체 작업 흔적이 있습니다. npm ci를 다시 실행하세요.")
        current = hashes(tree(target))
        if current == UPDATED:
            return "verified" if verify else "already_applied"
        require(current == ORIGINAL, "원본 semver SHA-256이 다릅니다. npm ci를 다시 실행하세요.")
        require(not verify, "교체 전 설치본입니다. 빌드 전에 apply를 실행하세요.")
        require(not os.path.lexists(web / ".next"), "기존 .next 빌드가 있습니다. 새 시험 설치본에서 실행하세요.")
        install(fd, target, files)
        return "applied"
    finally:
        os.close(fd)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    make = commands.add_parser("build")
    make.add_argument("--output", type=Path, required=True)
    make.add_argument("--inputs", type=Path)
    for name in ("apply", "verify"):
        command = commands.add_parser(name)
        command.add_argument("--candidate", type=Path, required=True)
        command.add_argument("--web", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "build":
            status = build(args.output, args.inputs)
        else:
            status = apply(args.web, args.candidate, verify=args.command == "verify")
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError, tarfile.TarError) as exc:
        print(json.dumps(dict(ok=False, action=args.command, error=str(exc)), ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps(dict(ok=True, action=args.command, status=status,
                          provenance_sha256=digest(receipt()), **provenance()), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
