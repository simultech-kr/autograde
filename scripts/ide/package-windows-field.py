"""Build a deterministic standalone Windows/WSL2 seat check and offline results page."""
from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent


def node(*args: str | Path) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(('NODE_', 'ELECTRON_', 'VSCODE_', 'AUTOGRADE_'))}
    raw = subprocess.check_output(['node', *args], env=env, timeout=60)
    return json.loads(raw)


def build(output: Path, *, archive0541=False) -> dict:
    output = output.absolute()
    if output.parent.resolve(strict=True) != output.parent or os.path.lexists(output):
        raise ValueError('기존 폴더 안에 아직 사용하지 않은 새 경로를 지정하세요.')
    expected = json.loads((HERE.parents[1] / 'ide/code-oss/upstream.json').read_bytes())['node']
    if node('-p', 'JSON.stringify({version:process.versions.node})')['version'] != expected:
        raise ValueError('IDE와 같은 Node.js ' + expected + '를 사용하세요.')
    with TemporaryDirectory(prefix='seat-kit-', dir=output.parent) as tmp:
        workspace = Path(tmp)
        source = workspace / 'windows-check'
        flag = '--output-0541' if archive0541 else '--output'
        receipt = node(HERE / 'package-windows-classroom-check.mjs', flag, source)
        version = receipt['extension']
        base = 'Autograde-Windows-Check-' + version + '.zip'
        buf = BytesIO()
        with ZipFile(buf, 'w') as archive:
            for file in sorted(source.rglob('*'), key=lambda x: x.as_posix()):
                info = file.lstat()
                if file.is_symlink() or file.resolve() != file:
                    raise ValueError('점검 폴더에는 링크를 포함할 수 없습니다.')
                if file.is_dir():
                    continue
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    raise ValueError('점검 도구 파일을 확인하세요.')
                item = ZipInfo(file.relative_to(workspace).as_posix())
                item.create_system = 3
                item.external_attr = (stat.S_IFREG | (0o700 if file.name == 'Start-WSL.sh' else 0o600)) << 16
                archive.writestr(item, file.read_bytes())
        package = buf.getvalue()
        unpacked = workspace / '다시 열기'
        with ZipFile(BytesIO(package)) as archive:
            if len(archive.namelist()) != receipt['files'] or archive.testzip() is not None:
                raise ValueError('배포할 ZIP 내부 파일을 확인하세요.')
            archive.extractall(unpacked)
        kit = unpacked / 'windows-check'
        verified = node('--use-system-ca', kit / 'Check.mjs', '--verify-only', '--json')
        if (verified.get('code') != 'kit_verified' or verified.get('extension') != version or
                sha256((kit / 'SHA256SUMS').read_bytes()).hexdigest() != receipt['sums_sha256']):
            raise ValueError('압축 해제 후 점검 도구를 확인하지 못했습니다.')
        materials = {base: package, 'RESULTS.html': (kit / 'RESULTS.html').read_bytes(),
                     'README.md': (kit / 'README.md').read_bytes()}
        hashes = {k: sha256(v).hexdigest() for k, v in materials.items()}
        materials['SHA256SUMS'] = ''.join(f'{digest}  {name}\n' for name, digest in hashes.items()).encode()
        output.mkdir(mode=0o700)
        try:
            for name, data in materials.items():
                with (output / name).open('xb') as writer:
                    writer.write(data)
        except BaseException:
            shutil.rmtree(output)
            raise
        return dict(revision=json.loads((kit / 'manifest.json').read_bytes())['revision'], extension=version,
                    files=receipt['files'], sha256=hashes, kit_verified=True, production_approved=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    try:
        print(json.dumps(build(parser.parse_args().output), indent=2))
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))
