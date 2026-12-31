"""Build the original standalone station or its room-bound R10.46 edition."""
from __future__ import annotations

import argparse
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile
from zipfile import ZIP_STORED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
SOURCES = {
    "autograde/operations_public.py": "src/autograde/operations_public.py",
    "autograde/operations_probe.py": "src/autograde/operations_probe.py",
    "public_check_entry.py": "scripts/public_check_entry.py",
    "portal_station_http.py": "scripts/portal_station_http.py",
    "portal_station_browser.py": "scripts/portal_station_browser.py",
    "__main__.py": "scripts/portal_station.py",
}
RUNNER = "web/src/features/student/pythonRunner.ts"
OLD_FRAME = "84e82d6f06470a08b43c8608ffb3075494182e3ca6d0c2e9ace70a459a751a7f"
DECIMAL_FRAME = "2b3686562626696074ebc08659457149c7709f8a6b20020b95732ff23e711747"
LEGACY_RUNNER = "af331ff28dd738705794dd4f621c1b0abc877d8771f07ffad9e54c7c5b587020"
DECIMAL_RUNNER = "61134c9c18b266d40c73c47b9dcfc380cc1269892cd670670dbb0b008bba105c"
TRANSPILE = """\
const ts = require("typescript");
const source = require("node:fs").readFileSync(0, "utf8");
const {outputText, diagnostics} = ts.transpileModule(source, {
  compilerOptions: {target:ts.ScriptTarget.ES2022, module:ts.ModuleKind.ESNext, removeComments:true},
  reportDiagnostics:true,
});
const start = 'export async function runPublicExamples(';
if (diagnostics.length || outputText.split(start).length !== 2) throw Error("Unexpected portal runner");
const body = outputText.replace(start, 'async function runPublicExamples(');
if (/(^|\\s)(import|export)\\b/.test(body)) throw Error("Runner must be self-contained");
process.stdout.write(body);
"""


def source(path):
    if path.resolve() != path or not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError("점검 도구의 원본 파일을 확인하세요.")
    return path.read_bytes().replace(b"\r\n", b"\n")


def build(output: Path, *, root=ROOT, room=False):
    output = output.absolute()
    if output.suffix != ".pyz" or output.parent.resolve(strict=True) != output.parent or os.path.lexists(output):
        raise ValueError("기존 폴더 안에 새 .pyz 파일을 지정하세요.")
    files = {name: source(root / path) for name, path in SOURCES.items()}
    # Both original station editions target the pre-isolation HTTPS frame.
    # build_field_handoff binds the newer contract only to the reviewed .9 kit.
    files["portal_station_http.py"] = files["portal_station_http.py"].replace(
        DECIMAL_FRAME.encode(), OLD_FRAME.encode()).replace(
        b"Pin the public route's actual bridge.", b"Pin the R10.34 route's actual bridge.")
    if room:
        files["portal_station.py"] = files["__main__.py"]
        files["__main__.py"] = source(root / "scripts/portal_station_room.py")
    files["autograde/__init__.py"] = b""
    # One implementation for the portal and the workstation. Node is required
    # only on the release builder, never for the route-only check.
    runner = source(root / RUNNER)
    if not room and sha256(runner).hexdigest() == DECIMAL_RUNNER:
        runner = runner.replace(b"One isolated frame per invocation and a fresh worker per input.",
                                b"One invocation, one isolated frame and one worker.")
        if sha256(runner).hexdigest() != LEGACY_RUNNER:
            raise ValueError("이전 실행기 설명과 원본을 확인하세요.")
    body = subprocess.run(["node", "-e", TRANSPILE], cwd=root / "web", input=runner,
                          capture_output=True, timeout=30, check=True).stdout.decode("utf-8")
    files["station_runner.py"] = (f"SOURCE_SHA256 = '{sha256(runner).hexdigest()}'\n"
                                  f"PROGRAM = {body!r}\n").encode()
    data = io.BytesIO()
    with ZipFile(data, "w", compression=ZIP_STORED) as archive:
        for name, raw in sorted(files.items()):
            compile(raw, name, "exec", dont_inherit=True)
            info = ZipInfo(name)
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o600) << 16
            archive.writestr(info, raw)
    raw = data.getvalue()
    with tempfile.TemporaryDirectory(dir=output.parent) as stage:
        tmp = Path(stage) / "station.pyz"
        tmp.write_bytes(raw)
        tmp.chmod(0o600)
        os.link(tmp, output)
    return {"bytes": len(raw), "sha256": sha256(raw).hexdigest(),
            "runner_sha256": sha256(runner).hexdigest(), "files": len(files)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="기관 실습실 PC에서 실행하는 점검 도구 빌드")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--room", action="store_true", help="회차별 실습실 점검용 R10.46 도구를 만듭니다.")
    args = parser.parse_args()
    print(json.dumps(build(args.output, room=args.room)))
