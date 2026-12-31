"""Offline, unsigned VS Code preview. Neither a release builder nor a publisher."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import signal
import stat
import subprocess
import sys
from xml.etree import ElementTree
import zipfile

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.maintenance import lab_node62, qa_run
from scripts.qa_files import _read


VERSION = "0.5.39"
PREVIEW = f"autograde-vscode-{VERSION}-local-preview.vsix"
PROGRESS = "0.5.42"
PROGRESS_CONTROL = "751500d48f60c39d04a3101c5df6343cf4a373ae453be278d02c17590e4fa164"
PROGRESS_SOURCE = "822721da9d97d9af20a36bbab07d8594ef33a9c4c1f846ff4567baaaf69247ef"
PROGRESS_DOCS = "1a2351c70dc4370d2d3dcded63e16c7120a9e0602e07cb6cd590b47c2615cdc2"
CONTROL = ("package.json", "package-lock.json", ".vscodeignore", "tsconfig.json",
           "scripts/local-practice-assets.mjs")
DOCS = ("README.md", "CHANGELOG.md", "DEVELOPMENT.md")
# This workstation's reviewed package scripts, offline Python payload and installed
# Mac dependencies. npm's mutable node_modules/.package-lock.json is not an input.
CONTROL_PIN = "fef498b10dafdb390c13fff4ac034584fccb1e051c447749675cbd5fdf534c2b"
ASSETS_PIN = "efb25ec4a6bf78a486139d695fcdad7d621a64a838015fca859c4ec1c4561d2b"
DEPS_PIN = "55488b13de29c1abb1f286c79fc88b45f1d10e28bf2cab26169dcc441f42d0c8"


def _require(ok):
    if not ok:
        raise ValueError("미리보기의 원본, 시험 또는 패키지 대조에 실패했습니다.")


def _digest(items):
    return sha256(json.dumps(items, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _files(root, name):
    folder = root / name
    _require(folder.is_dir() and folder.resolve(strict=True) == folder)
    for entry in folder.iterdir():
        if stat.S_ISDIR(entry.lstat().st_mode):
            yield from _files(root, str(entry.relative_to(root)))
        else:
            yield entry


def _index(root, names, dest=None):
    """Copy exactly the bytes hashed. npm bin links must be relative and stay inside the copy."""
    result = {}
    for name in names:
        for path in _files(root, name) if (root / name).is_dir() else (root / name,):
            key = str(path.relative_to(root))
            if key == "node_modules/.package-lock.json":
                continue
            if dest:
                target = dest / key
                target.parent.mkdir(parents=True, exist_ok=True)
            meta = path.lstat()
            if stat.S_ISLNK(meta.st_mode):
                link = os.readlink(path)
                _require(key.startswith("node_modules/") and path.parent.name == ".bin"
                         and not Path(link).is_absolute() and path.is_file()
                         and path.resolve(strict=True).is_relative_to(root / "node_modules"))
                result[key] = "link:" + link
                if dest:
                    target.symlink_to(link)
                continue
            _require(stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1 and meta.st_size <= 32 << 20)
            with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
                _require(os.path.samestat(meta, os.fstat(stream.fileno())))
                data = stream.read(meta.st_size + 1)
            _require(len(data) == meta.st_size)
            result[key] = sha256(data).hexdigest()
            if dest:
                with target.open("xb") as stream:
                    stream.write(data)
                target.chmod(0o700 if meta.st_mode & stat.S_IXUSR else 0o600)
    return result


def _inputs(root, dest=None, *, version=VERSION):
    _require(root.resolve(strict=True) == root and (root / "scripts").resolve(strict=True) == root / "scripts")
    _require(version in (VERSION, PROGRESS))
    control = _index(root, CONTROL, dest)
    _require(_digest(control) == (PROGRESS_CONTROL if version == PROGRESS else CONTROL_PIN))
    assets = _index(root, ("resources", "media"), dest)
    deps = _index(root, ("node_modules",), dest)
    _require((_digest(assets), _digest(deps)) == (ASSETS_PIN, DEPS_PIN))
    sources = _index(root, ("src",), dest)
    _require(all(re.fullmatch(r"src/(?:test/)?[\w-]+(?:\.test)?\.ts", name) for name in sources))
    _require("src/extension.ts" in sources and sum(n.endswith(".test.ts") for n in sources) >= 67)
    docs = _index(root, DOCS, dest)
    if version == PROGRESS:
        _require(_digest(sources) == PROGRESS_SOURCE and _digest(docs) == PROGRESS_DOCS)
    return control | assets | sources | docs | deps


def _compiled(root, inputs):
    emitted = _index(root, ("out",))
    js = {k: v for k, v in emitted.items() if k.endswith(".js")}
    expected = {"out/" + k[4:-3] + ".js" for k in inputs if k.startswith("src/")}
    _require(js.keys() == expected and emitted.keys() == expected | {k + ".map" for k in expected})
    return js


def _verify(raw, inputs, tested, packages, *, version=VERSION):
    prod = tuple(k + "/" for k, v in packages.items() if k and not v.get("dev"))
    required = {"extension/" + k: v for k, v in (inputs | tested).items()
                if k in ("package.json", "DEVELOPMENT.md") or k.startswith(("resources/", "media/") + prod)
                or (k.startswith("out/") and not k.startswith("out/test/"))}
    generated = {"[Content_Types].xml", "extension.vsixmanifest", "extension/readme.md", "extension/changelog.md"}
    with zipfile.ZipFile(BytesIO(raw)) as z:
        _require(len(z.namelist()) == len(required) + len(generated)
                 and set(z.namelist()) == required.keys() | generated
                 and sum(i.file_size for i in z.infolist()) <= 64 << 20)
        for item in z.infolist():
            _require(stat.S_IFMT(item.external_attr >> 16) in (0, stat.S_IFREG) and not item.flag_bits & 1)
            data = z.read(item)
            if item.filename in generated:
                _require(data.strip())
            else:
                _require(sha256(data).hexdigest() == required[item.filename])
        identity = ElementTree.fromstring(z.read("extension.vsixmanifest")).find("{*}Metadata/{*}Identity")
        _require(identity is not None and [identity.get(k) for k in ("Publisher", "Id", "Version")]
                 == ["autograde", "autograde-vscode", version])
        return len(z.namelist())


def _invoke(root, env, label, *args):
    log = root.parent / (label + ".log")
    with log.open("xb") as stream:
        child = subprocess.Popen(args, cwd=root, env=env, start_new_session=True,
                                 stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT)
        try:
            _require(child.wait(timeout=300) == 0)
        except BaseException:
            if child.poll() is None:
                os.killpg(child.pid, signal.SIGKILL)
                child.wait()
            raise
    return _read(log, 16 << 20)


def _preview(source, work, node, *, version=VERSION):
    stage = work / "extension"
    home, temp = work / "home", work / "tmp"
    for directory in (stage, home, temp):
        directory.mkdir(mode=0o700)
    env = dict(HOME=str(home), TMPDIR=str(temp), PATH=f"{node.parent}:/usr/bin:/bin:/usr/sbin:/sbin",
               npm_config_offline="true", npm_config_audit="false", npm_config_update_notifier="false",
               npm_config_userconfig=str(home / "user.npmrc"), npm_config_globalconfig=str(home / "global.npmrc"),
               npm_config_cache=str(home / "cache"), NO_COLOR="1")
    _require(node.resolve(strict=True) == node and node.with_name("npm").is_file())
    _require(_invoke(stage, env, "node", "node", "-p", "process.platform+'-'+process.arch+' '+process.version")
             .strip() == b"darwin-arm64 v26.13.0")
    inputs = _inputs(source, stage, version=version)
    _require(_inputs(stage, version=version) == inputs)
    tap = _invoke(stage, env, "test", "npm", "test").replace("ℹ ".encode(), b"# ")
    count = lab_node62._count(tap, 922 if version == PROGRESS else 690)
    tested = _compiled(stage, inputs)
    package = work / f"autograde-vscode-{version}-local-preview.vsix"
    # VSCE invokes vscode:prepublish, which deletes out/ and compiles again.
    _invoke(stage, env, "package", "npm", "run", "package:vsix", "--", "--skip-license", "--out", str(package))
    _require(_compiled(stage, inputs) == tested and _inputs(stage, version=version) == inputs
             and _inputs(source, version=version) == inputs)
    raw = _read(package, 64 << 20)
    files = _verify(raw, inputs, tested, json.loads((stage / "package-lock.json").read_bytes())["packages"],
                    version=version)
    return raw, dict(node="v26.13.0", version=version, tests=count, test_modules=sum(k.endswith(".test.js") for k in tested),
                     source_sha256=_digest({k: v for k, v in inputs.items() if not k.startswith("node_modules/")}),
                     dependencies_sha256=DEPS_PIN, tested_js_sha256=_digest(tested), vsix_files=files,
                     vsix_sha256=sha256(raw).hexdigest(), vsix_bytes=len(raw))


def run(output, keep_vsix=False, *, version=VERSION):
    source = ROOT / "extensions/vscode"
    _require(not output.is_relative_to(source))
    with qa_run.attempt(output, ROOT.parent / "output") as (work, report):
        raw, facts = _preview(source, work, ROOT / lab_node62.NODE, version=version)
        name = f"autograde-vscode-{version}-local-preview.vsix"
        if keep_vsix:
            saved = output / name
            with saved.open("xb") as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            _require(_read(saved, 64 << 20) == raw)
        size = sum(p.lstat().st_size for p in work.rglob("*") if stat.S_ISREG(p.lstat().st_mode))
        report.update(facts, passed=True, signed=False, published=False, production_approved=False,
                      retained=name if keep_vsix else None, temporary_file_bytes=size)
    return dict(report, scratch_removed=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="배포 없이 현재 확장을 임시 사본에서 시험하고 VSIX와 대조합니다.")
    parser.add_argument("--output", type=Path, required=True, help="새 증빙 폴더의 절대 경로")
    parser.add_argument("--keep-vsix", action="store_true", help="검증한 내부 시험용 미서명 VSIX 보관")
    parser.add_argument("--version", choices=(VERSION, PROGRESS), default=PROGRESS)
    options = parser.parse_args()
    try:
        print(json.dumps(run(options.output, options.keep_vsix, version=options.version), sort_keys=True))
    except (Exception, KeyboardInterrupt) as error:
        sys.exit(f"확장 미리보기 검사 중단 ({type(error).__name__}). 새로 만든 작업 파일은 보존합니다.")
