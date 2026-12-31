"""이 Mac에서만 운영하는 일회용 Python 과제 가져오기 시연."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / name) for name in ('src', 'scripts', 'tests/isolated')]
from faculty_live import IMAGE, TrialError, certificate_flag, require, single_session


def _files(folder):
    require(folder.is_dir() and folder.resolve() == folder, '시연용 파일 경로를 확인하세요.')
    for file in folder.rglob('*'):
        require(not file.is_symlink(), '시연용 웹 입력과 빌드에는 심볼릭 링크를 사용할 수 없습니다.')
        if file.is_file() and file.name != '.DS_Store' and not any(
                part.startswith('.env') for part in file.relative_to(folder).parts):
            yield file


def _inputs(binary, modules):
    """Snapshot only the checkout inputs used by this local Next.js build."""
    sources = [ROOT / path for path in ('web/package.json', 'web/package-lock.json', 'web/tsconfig.json',
               'web/next.config.ts', 'web/tests/fixtures.ts', 'src/autograde/web_tokens.css')]
    sources.extend(_files(ROOT / 'web/src'))
    require(all(file.is_file() and file.resolve() == file for file in sources), '개발용 웹 원본을 확인하세요.')
    snapshot = {file.relative_to(ROOT).as_posix(): file.read_bytes() for file in sources}
    hashes = {name: sha256(data).hexdigest() for name, data in snapshot.items()}
    for name in ('next/dist/bin/next', 'next/package.json', '.package-lock.json'):
        file = modules / name
        if name == '.package-lock.json' and not file.exists():
            continue
        require(file.is_file() and file.resolve() == file, '개발용 web의 npm 의존성을 먼저 준비하세요.')
        hashes['web/node_modules/' + name] = sha256(file.read_bytes()).hexdigest()
    with binary.open('rb') as handle:
        hashes['node'] = file_digest(handle, 'sha256').hexdigest()
    return snapshot, sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()


def _built_digest(web, modules):
    require((web / '.next/BUILD_ID').is_file() and not any(web.glob('.env*'))
            and set(web.glob('next.config.*')) == {web / 'next.config.ts'}
            and (web / 'node_modules').is_symlink() and (web / 'node_modules').resolve() == modules,
            '시연용 웹 빌드와 npm 의존성을 확인하세요.')
    files = [web / 'package.json', web / 'next.config.ts', *_files(web / '.next')]
    require(all(file.is_file() and not file.is_symlink() for file in files), '시연용 웹 빌드를 확인하세요.')
    hashes = {file.relative_to(web).as_posix(): sha256(file.read_bytes()).hexdigest() for file in files}
    return sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()


def prepare_web():
    """Never reuse an old unversioned build or overwrite a prior presentation."""
    binary = shutil.which('node')
    require(binary, 'Node.js 실행 파일을 확인하세요.')
    binary = Path(binary).resolve(strict=True)
    modules = ROOT / 'web/node_modules'
    snapshot, identity = _inputs(binary, modules)
    cache = ROOT / 'build/python-sections-cache'
    require(cache.resolve() == cache, '시연용 빌드 경로의 심볼릭 링크를 확인하세요.')
    cache.mkdir(parents=True, mode=0o700, exist_ok=True)
    parent = cache / identity
    if os.path.lexists(parent):
        stamp = parent / 'build.sha256'
        require(parent.resolve() == parent and stamp.is_file() and not stamp.is_symlink()
                and stamp.read_text(encoding='ascii') == _built_digest(parent / 'web', modules),
                f'기존 시연 폴더를 확인하세요. 보존한 뒤 다른 경로로 옮기면 다시 빌드합니다. {parent}')
        return parent / 'web'
    print('현재 소스로 시연용 웹 화면을 준비합니다. 기존 서버와 설정 파일은 변경하지 않습니다.', flush=True)
    with TemporaryDirectory(dir=cache, prefix='sections-web-') as work:
        stage = Path(work) / 'demo'
        web = stage / 'web'
        for name, data in snapshot.items():
            file = stage / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(data)
        (web / 'node_modules').symlink_to(modules, target_is_directory=True)
        env = dict(PATH=os.environ['PATH'], HOME=work, NEXT_TELEMETRY_DISABLED='1', NODE_ENV='production')
        subprocess.run([str(binary), 'node_modules/next/dist/bin/next', 'build', '--webpack'], cwd=web,
                       env=env, timeout=240, check=True)
        shutil.rmtree(web / '.next/cache', ignore_errors=True)
        require(_inputs(binary, modules)[1] == identity, '웹 빌드 중 입력 파일이 변경되었습니다. 다시 실행하세요.')
        (stage / 'build.sha256').write_text(_built_digest(web, modules), encoding='ascii')
        require(not os.path.lexists(parent), '기존 시연 폴더를 확인하세요.')
        stage.rename(parent)
    return parent / 'web'


def preflight(web):
    require(sys.platform == 'darwin' and os.geteuid() != 0 and sys.version_info[:2] == (3, 12) and __debug__,
            'Python 3.12가 준비된 Mac에서 일반 사용자로 실행하세요.')
    # The production server launcher inherits this process's environment.
    for key in tuple(os.environ):
        if key.startswith(('NODE_', 'NEXT_')):
            del os.environ[key]
    for tool in ('node', 'nginx', 'docker'):
        require(shutil.which(tool), f'{tool} 실행 파일을 확인하세요.')
    require(not os.environ.get('DOCKER_HOST'), '이 Mac의 Docker Desktop 기본 환경을 사용하세요.')

    def docker(*args):
        try:
            return subprocess.check_output(['docker', *args], text=True, timeout=12,
                                           stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL).strip()
        except (OSError, subprocess.SubprocessError):
            raise TrialError('Docker Desktop을 실행하고 시연용 Python 채점 이미지 등록을 확인하세요.') from None

    context = docker('context', 'show')
    require(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', context)
            and docker('context', 'inspect', context, '--format', '{{.Endpoints.docker.Host}}').startswith('unix:///'),
            '이 Mac의 로컬 Docker Desktop 환경을 선택하세요.')
    os.environ['DOCKER_CONTEXT'] = context
    docker('image', 'inspect', IMAGE, '--format', '{{.Os}}')
    if web is None:
        web = prepare_web()
    require(not any(web.glob('.env*')), '운영 설정이 없는 별도 Next.js 빌드를 사용하세요.')
    require((web / '.next/BUILD_ID').is_file() and (web / 'node_modules/next/dist/bin/next').is_file(),
            '빌드한 Next.js 폴더를 --https-next-dir 옵션으로 지정하세요.')
    return web


def display(page, browser):
    from playwright.sync_api import Error

    print('02분반에서 ‘이전 과제 가져오기’ → ‘다른 수업에서 가져오기’ → 01분반을 선택하세요.\n'
          '시연 창을 닫거나 30분이 지나면 임시 수업과 변경 내용이 삭제됩니다.', flush=True)
    deadline = time.monotonic() + 30 * 60
    try:
        while browser.is_connected() and not page.is_closed() and time.monotonic() < deadline:
            page.wait_for_timeout(300)
    except Error:
        if browser.is_connected() and not page.is_closed():
            raise


def run(next_dir, check, *, evidence=None, lab=None, copy_only=False):
    from section_rehearsal import SessionDesk, add_learner, student_cookie
    from playwright.sync_api import sync_playwright
    from autograde.asgi_server import create_asgi_server
    from section_lesson import accounts_at, prepare, smoke, teacher_session
    from classroom_https import ClassroomHTTPS, check_portal
    from demo_python_class import classroom

    with TemporaryDirectory(prefix='python-sections-') as folder:
        users, password = accounts_at(Path(folder) / 'accounts.sqlite')
        proxy = ClassroomHTTPS(IMAGE, 'native', next_dir, http_server='uvicorn-asgi')
        with classroom(IMAGE, identities=users, proxy=proxy, server_factory=create_asgi_server) as session:
            web, api, source, _, _, admin, _ = session
            origin = web.public_base_url
            require(all(re.fullmatch(r'https://127\.0\.0\.1:[0-9]+', s.public_base_url) for s in (web, api)),
                    '로컬 주소만 허용합니다.')
            require(all(check_portal(web, api).values()), "시연 포털 상태를 확인하세요.")
            target, _, original = prepare(admin, source, users)
            web.facade.instructor.next_ui_policy = lambda: frozenset({source, target})
            if not copy_only:
                learner_secret = add_learner(admin, target, lab)
            # Playwright owns a separate, non-persistent profile. Never attach to the user's Chrome.
            with sync_playwright() as pw, pw.chromium.launch(
                    channel='chrome', headless=check, chromium_sandbox=True,
                    args=[certificate_flag(proxy), '--no-proxy-server'],
                    handle_sigint=False, handle_sigterm=False, handle_sighup=False) as browser:
                if not copy_only:
                    desk = SessionDesk(browser, web, admin, target, lambda: teacher_session(web, password),
                                       lambda: student_cookie(web, learner_secret), check=check)
                    if check:
                        from check_section_rehearsal import exercise
                        report = exercise(desk, smoke, source, original, evidence)
                    else:
                        desk.show()
                else:
                    ctx = browser.new_context(locale='ko-KR', timezone_id='Asia/Seoul', no_viewport=not check,
                                              service_workers='block', accept_downloads=False)
                    ctx.set_default_timeout(12000)
                    ctx.route('**/*', lambda r: r.continue_() if r.request.url.startswith(origin + '/') else r.abort())
                    ctx.add_cookies([teacher_session(web, password)])
                    page = ctx.new_page()
                    page.on('filechooser', lambda chooser: chooser.set_files([]))
                    dest = origin + f'/courses/{target}/instructor/assignments'
                    require(page.goto(dest).ok and page.url == dest, '02분반 과제 관리 화면을 확인하세요.')
                    page.get_by_role('link', name='이전 과제 가져오기', exact=True).first.wait_for()
                    if check:
                        smoke(page, admin, source, target, original)
                        # Exercise closure of the real starting tab and the cleanup path.
                        page.close()
                        require(page.is_closed(), '시연 시작 탭 종료를 확인하세요.')
                    else:
                        display(page, browser)
    require(not any(p.exists() for p in (Path(folder), proxy.ca_path, admin.paths.root)),
            '임시 수업 정리 상태를 확인하세요.')
    if check and evidence and not copy_only:
        with (evidence / 'result.json').open('x', encoding='utf-8') as handle:
            json.dump(dict(report, cleaned=True), handle, indent=2)
            handle.write('\n')


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--https-next-dir', type=Path, help='시연용으로 빌드한 Next.js 폴더')
    parser.add_argument('--check', action='store_true', help='화면 없이 과제 복사부터 실습·재제출과 정리까지 점검')
    parser.add_argument('--copy-only', action='store_true', help='학생 등록 없이 복사 화면만 열기')
    parser.add_argument('--lab', type=Path, help='검토된 Autograde-Python-Lab.zip')
    parser.add_argument('--evidence', type=Path, help='전체 점검 화면과 결과를 저장할 새 폴더')
    args = parser.parse_args()
    if args.evidence and (not args.check or args.copy_only or os.path.lexists(args.evidence)):
        parser.error('--evidence는 전체 --check에서 새 폴더로 지정하세요.')
    os.umask(0o077)

    def stop(*_):
        raise KeyboardInterrupt

    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, stop)
    try:
        with single_session(Path(__file__)):
            web = preflight(args.https_next_dir)
            print('임시 Python 수업과 로컬 HTTPS 포털을 준비합니다.', flush=True)
            run(web, args.check, evidence=args.evidence, lab=args.lab, copy_only=args.copy_only)
    except KeyboardInterrupt:
        raise SystemExit('시연을 중단했습니다.') from None
    except TrialError as error:
        message = '시연이 이미 열려 있습니다. 기존 Chrome 시연 창에서 계속하세요.' if '이미 수업을 실행' in str(error) else str(error)
        raise SystemExit(message) from None
    except Exception as error:
        if args.check:
            raise
        raise SystemExit(f'시연 중단({type(error).__name__}) · Chrome, Python 실행 환경과 웹 빌드를 확인하세요.') from None
    if args.check and not args.copy_only:
        print('점검 통과 · 과제 복사와 공개 → 학생 60점·100점 → 교수자 코드 비교 → 임시 수업 정리')
    else:
        print('점검 통과 · 과제 복사와 임시 자료 정리를 확인했습니다.' if args.check else '시연 종료 · 임시 수업을 정리했습니다.')


if __name__ == '__main__':
    main()
