"""Verify the browser Python runtime against pinned release, SDK and build inputs.

A component inventory, not an assertion that the linker used every source.
Never run downloaded executables, shell scripts or Python configuration.
"""
import argparse
from base64 import b64decode
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
import sys
import tarfile
from zipfile import ZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.portal_provenance import scope

RELEASE = 'R10.49.56'
INDEX = 'f73c00db5e9d3050015f9b8b64c4603cb63b3a8f029b69f02c537689d283c588'
LOCK = '8ce512ca0b44c6835e6ee15b500b7e6c00fe0af0861f46028b1a84137661831e'
VENDOR = 'bb3d0dc8d9d15a5cd51094d5b69e70aa09005ff0'
SDK = 'a41843e0860e52c948c1fce20307933c6631c800'
LLVM = '0a8cd1ed1f4f35905df318015b0dbcb69d81d7c2'
CORE = 'pyodide-core-0.27.7.tar.bz2'
STATIC = 'static-libraries-0.27.7.tar.bz2'
XBUILD = 'xbuildenv-0.27.7.tar.bz2'
CPY = 'Python-3.12.7.tgz'
SOURCE = 'pyodide.tar.gz'
NPM = 'pyodide.tgz'
EM = 'emscripten.tar.gz'
CONFIG = '_sysconfigdata__emscripten_wasm32-emscripten.py'
ASSETS = ('pyodide.asm.js', 'pyodide.js', 'pyodide.asm.wasm', 'pyodide-lock.json', 'python_stdlib.zip')
IDs = {n: f'component-{n:04d}' for n in (1, 6, 7, 8, 10, 12)}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(data):
    return sha256(data).hexdigest()


def read(path, pin, limit):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= limit, str(path))
    data = path.read_bytes()
    require(sha(data) == pin, 'SHA-256 mismatch ' + path.name)
    return data


def inventory():
    path = Path(__file__).with_name('browser_packages') / 'inputs.json'
    return json.loads(read(path, LOCK, 8192))


def source(cache, key, fetch):
    pin = inventory()[key]
    dst = cache / key
    if fetch and not dst.exists():
        cache.mkdir(mode=0o700, parents=True, exist_ok=True)
        raw = subprocess.check_output([
            'curl', '-q', '-fsSL', '--proto', '=https', '--proto-redir', '=https',
            '--max-time', '120', '--max-filesize', str(pin['bytes']), pin['url']])
        require(len(raw) == pin['bytes'] and sha(raw) == pin['sha256'], key)
        with dst.open('xb') as stream:
            stream.write(raw)
    return read(dst, pin['sha256'], pin['bytes'])


def members(data, accept, strip=True):
    result = {}
    # Every archive has already been checked against a digest before parsing.
    with tarfile.open(fileobj=BytesIO(data), mode='r:*') as archive:
        for item in archive:
            path = item.name.partition('/')[2] if strip else item.name
            if item.isfile() and accept(path):
                require(path not in result, 'Duplicate archive member ' + path)
                result[path] = archive.extractfile(item).read()
    return result


def objects(data):
    """Read archive member names, including the long-name table used by LLVM ar."""
    require(data.startswith(b'!<arch>\n'), 'ar signature')
    result, table, pos = {}, b'', 8
    while pos < len(data):
        header = data[pos:pos + 60]
        require(len(header) == 60 and header[58:] == b'`\n', 'ar header')
        name = header[:16].rstrip()
        size = int(header[48:58])
        pos += 60
        require(0 <= size <= len(data) - pos, 'ar size')
        payload = data[pos:pos + size]
        pos += size + size % 2
        if name == b'//':
            table = payload
        elif name != b'/':
            if name.startswith(b'/'):
                index = int(name[1:])
                require(0 <= index < len(table), 'ar name')
                name = table[index:].split(b'\n', 1)[0]
            key = name.rstrip(b'/').decode('ascii')
            require(key, 'ar empty name')
            result.setdefault(key, []).append(sha(payload))
    require(pos == len(data), 'ar padding')
    return result


def media_runtime(media, entry, *, number=56):
    """Check each complete installation archive and both payloads of the updater."""
    spec, _ = scope.selected(number)
    found = {}
    results = {}
    for name, pin in sorted(spec.DELIVERIES.items()):
        update = name == spec.UPDATE
        path = media / ('Autograde-' + ('Portal-Update-' if update else 'Server-') + spec.VERSION) / name
        editions = ['google', 'standard'] if update else [name.split(spec.VERSION + '-')[1].split('-')[0]]
        with ZipFile(BytesIO(read(path, pin, 160 << 20))) as archive:
            for edition in editions:
                if update:
                    blob = archive.read(f'server/{edition}.tar.gz')
                else:
                    inner = name.replace('Server-' + spec.VERSION, 'Compact')
                    with ZipFile(BytesIO(archive.read(inner))) as compact:
                        blob = compact.read('server.tar.gz')
                require(sha(blob) == spec.ARCHIVES[edition], name)
                found.setdefault(edition, blob)
        results[name] = dict(sha256=pin, editions=editions)
    require(len(results) == 7 and set(found) == {'google', 'standard'}, 'release files')
    base = 'Autograde-Institution-Python/source/release/'
    lab = base + 'Autograde-Python-Lab.zip'
    wheel = base + 'school_autograde-0.1.0-py3-none-any.whl'
    a, b = [members(payload, (lab, wheel).__contains__, False) for payload in found.values()]
    require(a == b and sha(a[wheel]) == spec.WHEEL, 'edition disagreement')
    with ZipFile(BytesIO(a[lab])) as archive:
        page = archive.read('Autograde-Python-Lab.html')
    with ZipFile(BytesIO(a[wheel])) as archive:
        extra = json.loads(archive.read('autograde/workshops/faculty/studio_notices.json'))
    marker = b'<script type="application/json" id="data">'
    require(page.count(marker) == 1, 'lab data')
    data = json.loads(page.split(marker)[1].split(b'</script>')[0])
    texts = {sha(i['text'].encode()): i['text'].encode() for i in data['notices'] + extra}
    notices = {n: texts[entry[key]['sha256']] for n, key in IDs.items()}
    return data, notices, dict(archives=results, lab=sha(a[lab]), wheel=sha(a[wheel]),
                               notices={key: sha(notices[n]) for n, key in IDs.items()})


def check_runtime(data, core, npm):
    worker = data['worker'].encode()
    for name in ASSETS:
        raw = core[name]
        require(raw == npm[name], 'npm ' + name)
        if name.endswith('.js'):
            require(worker.count(raw) == 1, name)
        else:
            require(b64decode(data['assets'][name], validate=True) == raw, name)
    lock = json.loads(core['pyodide-lock.json'])['info']
    require(lock['platform'] == 'emscripten_3_1_58' and lock['arch'] == 'wasm32'
            and lock['python'] == '3.12.7' and lock['version'] == '0.27.7', 'runtime lock')
    return dict(lock=lock, files={k: sha(core[k]) for k in ASSETS})


def patches(repo, directory, excluded):
    selected = {}
    for path, raw in repo.items():
        if path.startswith(directory + '/patches/') and path.endswith('.patch'):
            changes = sorted(set(re.findall(r'^diff --git [ab]/(\S+) [ab]/(\S+)$', raw.decode(), re.M)))
            require(changes and len(changes) == raw.count(b'diff --git '), path)
            touched = sorted({p for pair in changes for p in pair})
            require(not any(p.startswith(excluded) for p in touched), 'patched input ' + path)
            selected[path] = dict(sha256=sha(raw), touched=touched)
    require(len(selected) == {'cpython': 10, 'emsdk': 7}[directory], 'patch count')
    return selected


def stack(repo, npm, original, notice):
    path = 'src/js/vendor/stackframe/'
    require(repo[path + 'LICENSE'] == notice, 'stack notice')
    mapping = json.loads(npm['pyodide.js.map'])
    sources = dict(zip(mapping['sources'], mapping['sourcesContent'], strict=True))
    require(mapping['version'] == 3 and len(mapping['sources']) == len(sources), 'map')
    for name in ('stackframe.ts', 'error-stack-parser.ts'):
        require(sources['../' + path + name].encode() == repo[path + name], 'mapped ' + name)
    require(repo[path + 'stackframe.ts'] == original, 'original port')
    return {k: sha(v) for k, v in repo.items() if k.startswith(path)} | {
        'pyodide.js.map': sha(npm['pyodide.js.map'])}


def configuration(config, static, cross, repo):
    cfg = 'python-3.12.7/sysconfigdata/' + CONFIG
    require(config == static[cfg] == cross['pyodide-root/cpython/installs/' + cfg], 'configuration')
    require(cross['pyodide-root/Makefile.envs'] == repo['Makefile.envs'], 'xbuild Makefile')
    # Read only string-valued build fields. Never import or evaluate downloaded modules.
    def field(key):
        matches = re.findall(r"'" + key + r"': '([^']*)'", config.decode())
        require(len(matches) == 1, key)
        return matches[0]
    libs = static['python-3.12.7/lib/libpython3.12.a']
    archive = objects(libs)
    selected = [x for x in field('MODOBJS').split() if x.startswith(('Modules/_hacl/', 'Modules/_blake2/'))]
    require(len(selected) == 6 and 'Modules/_hacl/libHacl_Hash_SHA2.a' in field('LOCALMODLIBS')
            and '-I./Modules/_hacl/include' in field('LIBHACL_CFLAGS'), 'module selection')
    require(all(field('MODULE__' + key + '_STATE') == 'yes'
                for key in ('MD5', 'SHA1', 'SHA2', 'SHA3', 'BLAKE2')), 'module state')
    require(all(len(archive.get(Path(x).name, ())) == 1 for x in selected), 'ambiguous object')
    return dict(config_sha256=sha(config), static_library=sha(libs),
                objects={x: archive[Path(x).name][0] for x in selected},
                separate_dependency=field('LIBHACL_SHA2_A'))


def python_sources(py, upstream, notices):
    ref = 'Modules/_blake2/impl/'
    names = [ref + f'blake2{k}-ref.c' for k in ('b', 's')]
    require(all(py[f].startswith(notices[1].split(b'*/')[0] + b'*/') for f in names), 'notice header')
    prefix = 'Modules/_hacl/'
    script = py[prefix + 'refresh.sh']
    require(b'expected_hacl_star_rev=' + VENDOR.encode() in script and b'dist/gcc-compatible' in script,
            'CPython vendor reference')
    compare = {}
    for name, data in py.items():
        if name.startswith(prefix + 'Hacl_Hash_') and name.endswith('.c'):
            origin = 'dist/gcc-compatible/' + Path(name).name
            require(notices[6].strip() in data, name + ' notice')
        elif name.startswith(prefix + 'include/krml/') and name.endswith('.h'):
            require(name.encode() in py['Makefile.pre.in'], 'Makefile header ' + name)
            if name.endswith('/types.h'):
                require(b'cat > include/krml/types.h' in script, 'generated types')
                compare[name] = dict(sha256=sha(data), generated_by=prefix + 'refresh.sh')
                continue
            relative = name.removeprefix(prefix)
            if ("dist/karamel/" + relative) not in upstream:
                relative = 'krmllib/dist/minimal/' + Path(relative).name
            require(relative.encode() in script, 'header vendor ' + relative)
            origin = 'dist/karamel/' + relative
        else:
            continue
        compare[name] = dict(sha256=sha(data), path=origin, vendor_sha256=sha(upstream[origin]),
                             identical=data == upstream[origin])
    require(len(compare) == 10 and sum(row.get('identical', False) for row in compare.values()) == 5,
            'vendor inventory')
    require(py[prefix + 'include/krml/internal/target.h'].startswith(notices[7].split(b'*/')[0] + b'*/'),
            'header notice')
    return dict(vendor_revision=VENDOR, vendor_files=compare, refresh_sha256=sha(script),
                blake2_notice_headers={k: sha(py[k]) for k in names})


def toolchain(tags, deps, wasm, sdk, fork, notices):
    manifest = json.loads(tags)['releases']['3.1.58']
    require(manifest == 'a4d4afb626c5010f6ccda4638b8d77579a63782e', 'release manifest')
    text = b64decode(deps, validate=True).decode()
    require(f"'emscripten_revision': '{SDK}'" in text and f"'llvm_project_revision': '{LLVM}'" in text,
            'DEPS revisions')
    clang = b'Clang 19.0.0git (https:/github.com/llvm/llvm-project ' + LLVM.encode() + b')'
    require(wasm.count(clang) == 1, 'WASM compiler marker')
    root = 'system/lib/compiler-rt/'
    observed = sorted(set(re.findall(rb'\.\./\.\./\.\./system/lib/compiler-rt/([^\x00]{1,100})\x00', wasm)))
    require(len(observed) == 14 and sdk[root + 'LICENSE.TXT'] == notices[8], 'compiler-rt evidence')
    libc = 'system/lib/libc/musl/'
    musl = {name[len(libc):]: value for name, value in sdk.items() if name.startswith(libc)}
    require(musl['COPYRIGHT'] == fork['COPYRIGHT'] == notices[12], 'musl notice')
    changed = {k: dict(sdk=sha(v), fork=sha(fork[k]) if k in fork else None)
               for k, v in musl.items() if fork.get(k) != v}
    require(len(musl) == 1628 and len(changed) == 9, 'libc files')
    rules = sdk['tools/system_libs.py']
    require(b"'statx.c'" in rules and b"'pow_small.c', 'log_small.c', 'log2_small.c'" in rules,
            'musl build rules')
    return dict(manifest=manifest, emscripten_revision=SDK, llvm_project_revision=LLVM,
                clang_marker_offset=wasm.index(clang), libc_differences=changed,
                compiler_rt_paths={p.decode(): sha(sdk[root + p.decode()]) for p in observed},
                system_libs=sha(rules))


def report(media, cache, *, fetch=False, number=56):
    spec, index_pin = scope.selected(number)
    pins = inventory()
    source_root = media / ('Autograde-Sources-' + spec.VERSION)
    review = json.loads(read(source_root / 'index.json', index_pin, 2 << 20))
    entries = {i['id']: i for i in review['cases']}
    data, notices, packages = media_runtime(media, entries, number=number)
    for n, key in IDs.items():
        require(notices[n] == read(source_root / 'review/prior/notices' / (entries[key]['sha256'] + '.txt'),
                                   entries[key]['sha256'], 64 << 10), key)

    def get(key):
        return source(cache, key, fetch)

    core = members(get(CORE), ASSETS.__contains__)
    npm = members(get(NPM), (*ASSETS, 'pyodide.js.map').__contains__)
    runtime = check_runtime(data, core, npm)
    with ZipFile(BytesIO(core['python_stdlib.zip'])) as stdlib:
        config = stdlib.read(CONFIG)
    repo = members(get(SOURCE), lambda p: p in ('Makefile.envs', 'cpython/Makefile', 'emsdk/Makefile')
                   or p.startswith(('cpython/patches/', 'emsdk/patches/', 'src/js/vendor/stackframe/')))
    require(b'PYVERSION ?= 3.12.7' in repo['Makefile.envs'] and b'PYODIDE_EMSCRIPTEN_VERSION ?= 3.1.58'
            in repo['Makefile.envs'] and b'$(PYTHON_ARCHIVE_URL)' in repo['cpython/Makefile']
            and b'$(PYODIDE_EMSCRIPTEN_VERSION)' in repo['emsdk/Makefile'], 'release pins')
    patchsets = {k: patches(repo, k, ('Modules/_blake2/', 'Modules/_hacl/', 'system/lib/', 'tools/system_libs'))
                 for k in ('cpython', 'emsdk')}
    stackframe = stack(repo, npm, get('port.ts'), notices[10])
    static = members(get(STATIC), lambda p: p.endswith(('/lib/libpython3.12.a', '/sysconfigdata/' + CONFIG)))
    cross = members(get(XBUILD), lambda p: p.endswith(('Makefile.envs', '/sysconfigdata/' + CONFIG)))
    build = configuration(config, static, cross, repo)
    py = members(get(CPY), lambda p: p == 'Makefile.pre.in' or p.startswith(('Modules/_blake2/', 'Modules/_hacl/')))
    upstream = members(get('hacl.tgz'), lambda p: p.startswith(('dist/gcc-compatible/', 'dist/karamel/')))
    vendor = python_sources(py, upstream, notices)
    sdk = members(get(EM), lambda p: p.startswith(('system/lib/compiler-rt/', 'system/lib/libc/musl/'))
                  or p == 'tools/system_libs.py')
    fork = members(get('musl.tgz'), lambda _: True)
    tools = toolchain(get('emsdk-build.json'), get('DEPS.b64'), core['pyodide.asm.wasm'], sdk, fork, notices)
    common = '설치용 6종과 갱신용 두 판의 브라우저 실습 ZIP이 같습니다. 런타임 5개는 Pyodide 0.27.7 공식 코어 및 npm과 일치합니다.'
    cpp = '배포한 표준 라이브러리의 설정 파일이 공식 static-libraries와 xbuildenv의 빌드 설정과 바이트 단위로 같습니다.'
    em = 'Emscripten 3.1.58 SDK의 DEPS가 가리키는 LLVM 리비전 0a8cd1ed와 배포 WASM의 Clang 빌드 표지가 일치합니다.'
    cases = []

    def add(number, summary, checks, remaining, extra):
        references = [CORE, NPM, SOURCE, *extra]
        cases.append(dict(id=IDs[number], summary=summary, checks=[common, *checks], remaining=remaining,
                          sources=[dict(name=k, url=pins[k]['url'], sha256=pins[k]['sha256']) for k in references]))

    py_sources = [STATIC, XBUILD, CPY]
    sdk_sources = ['emsdk-build.json', 'DEPS.b64', EM]
    add(1, '실제 배포 설정의 _blake2 객체 3개가 공식 정적 라이브러리에 같은 이름으로 있습니다.',
        [cpp, 'CPython 3.12.7 참조 원본 2개의 고지 머리말이 서버 wheel과 일치합니다. 공개 패치 10개에 해당 모듈 경로가 없습니다.'],
        '객체 목록에서 구분되지 않는 구현 선택과 추가 패치는 빌드 담당자의 컴파일 기록으로 확인하세요.', py_sources)
    add(6, '배포 설정과 정적 라이브러리에서 HACL 객체 3개, 설정에서 별도 라이브러리 의존성 1건을 확인했습니다.',
        [cpp, 'CPython이 지정한 bb3d0dc8 배포본과 파일 4개 중 3개의 지문이 같습니다. 네 파일의 고지 머리말도 대조했습니다.'],
        '다른 지문 1건과 별도 라이브러리의 실제 링크 내역을 확인하세요.', py_sources + ['hacl.tgz'])
    add(7, 'CPython 빌드 명세에 KaRaMeL 지원 헤더 6개가 있고 배포 설정에 해당 포함 경로가 있습니다.',
        [cpp, 'HACL 공급본과 2개는 동일하고 3개는 다릅니다. 나머지 1개는 CPython 갱신 스크립트의 생성 대상입니다.',
         'target.h 머리말과 배포 고지의 해당 문구가 같습니다.'],
        '개별 헤더의 실제 포함 여부와 독립 KaRaMeL 커밋은 공급자에게 확인하세요.', py_sources + ['hacl.tgz'])
    add(8, '배포 WASM의 컴파일러 표지와 SDK 릴리스의 의존성 기록을 연결했습니다.',
        [em, 'WASM에 보이는 경로 14개를 SDK 원본 지문과 연결했습니다. compiler-rt 고지 원문이 같습니다.'],
        '컴파일러 리비전과 내장 라이브러리를 구분해 최종 링크한 객체의 기록을 확인하세요.', sdk_sources)
    add(10, '공식 npm 소스 맵의 두 TypeScript 파일이 Pyodide 0.27.7 Git 원본과 같습니다.',
        ['stackframe.ts가 최초 이식 커밋 b46e4a57과 바이트 단위로 같습니다. 동봉한 고지도 Git 원문과 같습니다.',
         'npm 및 코어의 JavaScript가 실제 실습 워커에 각각 한 번씩 포함됩니다.'],
        'TypeScript 이식본의 독립 버전 표기와 최종 빌드 기록을 확인하세요.', ['port.ts'])
    add(12, 'SDK 릴리스가 지정한 Emscripten 소스와 musl 비교본의 파일 1,619개가 같습니다.',
        [em, 'SDK 1,628개 중 2개는 변경됐고 7개는 SDK 쪽에만 있습니다. 두 원본과 배포한 COPYRIGHT가 같습니다.',
         'Pyodide SDK 패치 7개에서 system/lib 또는 tools/system_libs 경로를 직접 교체한 흔적은 없습니다.'],
        '소스 트리 차이가 실제 링크 결과에 반영됐는지 최종 libc 링크 목록으로 확인하세요.', sdk_sources + ['musl.tgz'])
    return dict(release=spec.VERSION, index_sha256=index_pin, inputs_sha256=LOCK, cases=cases, packages=packages,
                runtime=runtime, patches=patchsets, compiler=tools, configuration=build,
                vendored=vendor, stackframe=stackframe, production_approved=False, redistribution_approved=False,
                signed=False, independent_binary_versions_confirmed=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('media', 'cache', 'output'):
        parser.add_argument('--' + name, required=True, type=Path)
    parser.add_argument('--fetch', action='store_true')
    parser.add_argument('--check', action='store_true')
    scope.option(parser)
    args = parser.parse_args()
    data = report(args.media, args.cache, fetch=args.fetch, number=args.release)
    raw = (json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + '\n').encode()
    if args.check:
        require(read(args.output, sha(raw), len(raw)) == raw, 'report')
    else:
        with args.output.open('xb') as stream:
            stream.write(raw)
    print(json.dumps(dict(release=data['release'], cases=len(data['cases']), sha256=sha(raw), checked=args.check)))


if __name__ == '__main__':
    main()
