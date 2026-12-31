"""Build a same-edition classroom maintenance kit for the selected target release."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))
from scripts.classroom_maintenance import PRIOR, CURRENT, RECEIPT, PORTAL, FEEDBACK, TOOLS, checked, read_file
from scripts.classroom_update_legacy import checked_source, issued_tool
from scripts.classroom_web_policy import PRACTICE
from scripts.classroom_coaching_policy import COACHING
from scripts.classroom_bicycle_policy import BICYCLE
from scripts.classroom_semester_policy import SEMESTER
from scripts.classroom_publication_policy import PUBLICATION
from scripts.classroom_performance_policy import PERFORMANCE

TARGETS = {27: CURRENT, 28: RECEIPT, 29: PORTAL, 30: FEEDBACK, 31: PRACTICE, 32: COACHING, 36: BICYCLE,
           37: SEMESTER, 38: PUBLICATION, 39: PERFORMANCE}


def install_tool(folder, *, target=28):
    if target not in TARGETS:
        raise ValueError('지원하는 설치판을 선택하세요.')
    if target in (31, 32, 36, 37, 38, 39):
        from scripts import build_web_maintenance
        assets = build_web_maintenance.assets(target=target)
        if target in (36, 37, 38, 39):
            if target == 36:
                from scripts import bicycle_proxy_review as proxy
            elif target in (38, 39):
                from scripts import publication_proxy_review as proxy
            else:
                from scripts import gradebook_proxy_review as proxy
                from scripts import semester_restore_cli as recovery
                assets['restore-checked.py'] = read_file(Path(recovery.__file__))
                # The issued restore CLI and its bundled wheel require the
                # exact guard reviewed with R10.49.37, independent of HEAD.
                assets['scripts/restore_students.py'] = checked(
                    ROOT / 'scripts/classroom_releases/r10.49.37/restore_students.py', recovery.GUARD_SHA)
            assets['proxy-review.py'] = proxy.program(target=target) if target in (38, 39) else read_file(Path(proxy.__file__))
            compile(assets['proxy-review.py'], 'proxy-review.py', 'exec')
            for name, pin in proxy.PINS.items():
                path = ROOT / ('scripts/deploy' if name == 'deployment_config.py' else '') / name
                if name == 'config/nginx-autograde-portal.conf.example':
                    # Reproduce the reviewed template for each issued updater
                    # even as the current portal adds new request budgets.
                    generation = 36 if target == 36 else 37
                    path = ROOT / f'scripts/classroom_releases/r10.49.{generation}' / name
                assets['proxy/' + name] = checked(path, pin)
    else:
        assets = {'maintain.py': read_file(ROOT / 'scripts/classroom_maintenance.py')}
        for name, pin in TOOLS.items():
            key = 'scripts/deploy/' + name
            assets[key] = checked_source(ROOT / key, pin)
    if target < 30:
        assets = {key: issued_tool(key, data, target=target) for key, data in assets.items()}
    for key, data in assets.items():
        path = folder / key
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as stream:
            stream.write(data)


def manual(target, *, inspected):
    markdown = read_file(ROOT / f'docs/operations/python-classroom-update-1049-{target}.md')
    if inspected and target == 28:
        # Keep the previously shipped, upgrade-only ZIP reproducible. This
        # edition is paired with a separate, newer professor demonstration.
        old = '기존 R10.49.27 교수자 ZIP을 그대로 사용합니다.'.encode()
        new = '첫 시연은 R10.49.28.1 교수자 ZIP으로 시작하세요. 기존 R10.49.27 실습도 사용할 수 있습니다.'.encode()
        if markdown.count(old) != 1:
            raise ValueError('갱신 절차와 교수자용 ZIP 안내를 확인하세요.')
        markdown = markdown.replace(old, new)
        markdown += b'\n' + read_file(ROOT / 'docs/operations/python-operations-1049-28.md')
    return markdown


def build(server: Path, out: Path, *, inspection=None, sources=None, target=27) -> str:
    """Create a reproducible offline package with no local profiles, credentials or files from the site."""
    from hashlib import sha256
    from tempfile import TemporaryDirectory
    import os
    from zipfile import ZipFile, ZipInfo

    if (out.suffix != '.zip' or os.path.lexists(out)
            or out.parent.resolve(strict=True) != out.absolute().parent):
        raise ValueError('기존 폴더의 새 ZIP 경로를 지정하세요.')
    if target not in TARGETS:
        raise ValueError('지원하는 설치판을 선택하세요.')
    if (inspection is None) != (sources is None):
        raise ValueError('설치 검사 결과와 실습 환경 출처를 함께 지정하세요.')
    if target >= 29 and inspection is not None:
        raise ValueError(f'이전 버전의 검사 결과를 R10.49.{target}에서 재사용할 수 없습니다.')
    pins = TARGETS[target]
    server = server.absolute()
    with TemporaryDirectory(dir=out.parent) as tmp:
        dest = Path(tmp) / 'release'
        install_tool(dest, target=target)
        (dest / 'server').mkdir()
        for edition, pin in pins.items():
            name = f'{edition}.tar.gz'
            (dest / 'server' / name).write_bytes(checked(server / name, pin, 16 << 20))
        markdown = manual(target, inspected=inspection is not None)
        (dest / 'README.md').write_bytes(markdown)
        if inspection is not None:
            from scripts.classroom_operations import collect
            for key, data in collect(inspection, sources, markdown, target=target).items():
                with (dest / key).open('xb') as stream:
                    stream.write(data)
        files = {p.relative_to(dest).as_posix(): p for p in sorted(dest.rglob('*')) if p.is_file()}
        sums = ''.join(f'{sha256(p.read_bytes()).hexdigest()}  {key}\n' for key, p in files.items())
        files['SHA256SUMS'] = dest / 'SHA256SUMS'
        files['SHA256SUMS'].write_bytes(sums.encode())
        archive = Path(tmp) / 'update.zip'
        with ZipFile(archive, 'x') as z:
            for key, p in files.items():
                info = ZipInfo(key)
                info.create_system = 3
                info.external_attr = 0o100600 << 16
                z.writestr(info, p.read_bytes())
        with ZipFile(archive) as z:
            if z.namelist() != list(files) or any(z.read(k) != p.read_bytes() for k, p in files.items()):
                raise ValueError('갱신 도구 원본과 ZIP 파일이 다릅니다.')
        archive.chmod(0o600)
        digest = sha256(archive.read_bytes()).hexdigest()
        os.link(archive, out)
        return digest


if __name__ == '__main__':
    import argparse
    import os
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--server', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--target', type=int, choices=tuple(TARGETS), default=27)
    parser.add_argument('--inspection', type=Path, help='Verified Mac and Ubuntu comparison directory')
    parser.add_argument('--sources', type=Path, help='Verified browser-sources.json for this release')
    args = parser.parse_args()
    try:
        print(build(args.server, args.output, inspection=args.inspection, sources=args.sources, target=args.target),
              args.output.name)
    except (OSError, ValueError) as error:
        parser.error(str(error))
