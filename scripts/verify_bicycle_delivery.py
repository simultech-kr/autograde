"""Read-only Python 3.12 check for paired desktop and institution evaluations.

Copy this script from trusted source. Never import or execute inspected packages.
"""
from __future__ import annotations

from argparse import ArgumentParser
from base64 import b64decode
from io import BytesIO
from hashlib import file_digest, sha256
from pathlib import Path
import json
import plistlib
import re
import stat
import tarfile
from typing import NamedTuple
from zipfile import BadZipFile, ZipFile

# Both manifests have to belong to the same tested pair. Folder names and
# unverified CHECK.json values cannot select or supply the expected digest.
REFERENCE = '2fed9660006d6b55ec001e0a940590e4f6c9ffb8fd85db2b8d983f83dff83f4e'
PAIRS = {
    ('966ffeb672a7a5992217a7ee70b1ed1b8d477392d3edce90380d24a9acfc43f2',
     '7a995de93feda5238c4b7a2b29fa7c4201822c62de5f129b8daccbd656fbc104'): ('1.5.0', 'R10.49.36'),
    ('8dd7feb7e39ed5e4d61f4645ca5e681609b84abe462529457f2c8780c4d4e501',
     '18c9bcd6b7f42d63574a6558f9660b64c19858238de165e52e99dae4e5a69636'): ('1.6.0', 'R10.49.37'),
    ('f4efd180f1d282cb669e5e79a2d61d9bcbc4f14eb29211ffa001e773ca18228d',
     '49742adb8a4dfe6e52d8950e92919ab026b6ae32e3c72aff5ca43ff8f6393fdd'): ('1.7.0', 'R10.49.38'),
    ('b6bdeb89f3849fe75c4a58c9f39b7bd088025d799ce5ec458df598c00682c554',
     'c692dc0c65a6a3b14576e956d357b21c591f1d5063fe131ca6dca69d8ba2a191'): ('1.8.0', 'R10.49.39'),
    ('c61cef955af5f189b657734cba107a188a4262435020b72dde9934d971e4e72e',
     'ee87089fa0ea211c1e128652096aeafb564df7467ba947ed54a5ce6b3536bfb5'): ('1.9.0', 'R10.49.40'),
    ('ec0f9bbf8b660f33c33206c18ec5dd8471bb1c09d0c0435bff11c73dca20e6b9',
     '52127418df4d3ad17ec8f71c77b33ae483528308330e50cfad7e2832bd81da82'): ('1.10.0', 'R10.49.41'),
    ('a1f831e04935818061de48602229356a4e801dae30211885c92e55e5ed1f373d',
     '2faef7c4579818c0da13771d0e372b7b01b15c3b3f01367627a1728c71fd451e'): ('1.11.0', 'R10.49.43'),
    ('2bbd2ab11cd6a956fee5dad37e04be1a91937c4c9468818767525de0df759b57',
     '2cbdf9f69caf990283a29c8cf2587e0c77b97987cce06cc253948104ec3e7480'): ('1.12.0', 'R10.49.44'),
}
SECTION_RELEASE = ('1.9.0', 'R10.49.40')
PRACTICE_RELEASE = ('1.10.0', 'R10.49.41')
WORKBOOK_RELEASE = ('1.11.0', 'R10.49.43')
QUIZ_RELEASE = ('1.12.0', 'R10.49.44')
WORKBOOK_RELEASES = {WORKBOOK_RELEASE, QUIZ_RELEASE}
PRACTICE_RELEASES = {PRACTICE_RELEASE, *WORKBOOK_RELEASES}
SECTION_BUILDS = {SECTION_RELEASE: '10', PRACTICE_RELEASE: '11', WORKBOOK_RELEASE: '12', QUIZ_RELEASE: '13'}
FACULTY_RELEASES = {('1.8.0', 'R10.49.39'), *SECTION_BUILDS}
FACULTY = 'Contents/Resources/Faculty/'
ROOM = 'Contents/Resources/Room/'
SECTION_FILES = ('section_lesson.py', 'section_rehearsal.py', 'section_rehearsal.html',
                 'check_section_rehearsal.py', 'section_student_journey.py',
                 'section_teacher_journey.py', 'section_room.py')
FACULTY_INDEX = '15448b0d3642ddbf24df065325e0c627618dbc21602ccc131282176930805f73'
PRACTICE_FACULTY_INDEX = '0650a1cb556aabdc066ec3a58d5d5efdc3444aa8310893f100a032ed909ca753'
PRACTICE_FACULTY_ZIP = '810790468261c8a02df03d6e2d691465f46e879c625b158c4b261cff0e018459'
TOUR = 'Contents/Resources/Python-Class.html'
TOUR_SHA256 = '294d6b7735398a1b88e72f5e42358e67bd4442297d44e0ec3624a1d2dccebe01'
PRACTICE_SOURCE = 'd4af3f0295000cca66aa1624a53ef5f3e7165ddae650379744e531b91b793849'
WORKBOOK_SOURCE = '3083b4d76419d7b2ae60bf763586c11aad33aa5556e9e34c605af1db24c6e337'
QUIZ_SOURCE = '553d8688c4148dfbfd3ca9c83e6dd022cc6cdffdecb102149b57411691bac8b6'
QUIZ_FILES = ('quiz_room.py', 'quiz-desk.html')
QUIZ_CATALOG = ROOM + 'Autograde-Institution-Python/source/src/autograde/workshops/python_score_catalog.json'
WORKBOOK_FACULTY_INDEX = '158c71b6c11d4758168b797efe5825776ede3c6f9ac85450e10b8fe1eaf0b9c9'
WORKBOOK_FACULTY_ZIP = '1cb5ae6ced2d584e87090f5b7bf0f1af8200042b466bf6f3137a5ac210fa20eb'
WORKBOOK_FILE = 'Workbook-instructor.zip'
WORKBOOK_PIN = 'da9eae00e3848ac32766549f33124277dc299f841d5b18ac5c714badc006352a'
SHORTCUT = 'Contents/Resources/Open-workbook.html'
SHORTCUT_PIN = 'd32e19064439bcee82603f8a7b5e5c500a04a902684a868f57b402ed61ab4867'
FACULTY_FILES = {'START.html', 'practice.html', 'results.html', 'scores.html', 'score-input.xlsx'}
APP = 'Autograde Python.app'
ZIP = 'Autograde-Python-Mac-Preview.zip'


class InventorySize(NamedTuple):
    mac: int
    standard: int
    google: int
    backend: int
    web: int

    @property
    def servers(self):
        return {'standard': self.standard, 'google': self.google}

    @property
    def files(self):
        return {'mac-app': self.mac, **self.servers}


# Only a matched pair of independently pinned manifests selects the counts.
# Never trust a count from a supplied inventory or CHECK.json.
SIZES = {
    ('1.5.0', 'R10.49.36'): InventorySize(7820, 434, 435, 265, 87),
    ('1.6.0', 'R10.49.37'): InventorySize(7820, 434, 435, 265, 87),
    ('1.7.0', 'R10.49.38'): InventorySize(7821, 436, 437, 267, 87),
    ('1.8.0', 'R10.49.39'): InventorySize(7827, 436, 437, 267, 87),
    ('1.9.0', 'R10.49.40'): InventorySize(7836, 438, 439, 269, 87),
    ('1.10.0', 'R10.49.41'): InventorySize(7837, 438, 439, 269, 87),
    WORKBOOK_RELEASE: InventorySize(7842, 438, 439, 269, 87),
    QUIZ_RELEASE: InventorySize(7847, 441, 442, 272, 87),
}


def require(ok, name):
    if not ok:
        raise ValueError(name)


def relative(name):
    parts = name.split('/')
    require(all(x not in ('', '.', '..') and ':' not in x and '\\' not in x and x.isprintable()
                for x in parts), '파일 경로를 확인하세요.')
    return name


def fingerprint(path):
    st = path.lstat()
    require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1, '파일 링크 또는 비정규 파일입니다.')
    with path.open('rb') as stream:
        return file_digest(stream, 'sha256').hexdigest()


def files_under(root, *, omit_app=False):
    require(stat.S_ISDIR(root.lstat().st_mode), '원본 폴더를 확인하세요.')
    found = set()
    def scan(folder):
        for path in folder.iterdir():
            st = path.lstat()
            if stat.S_ISDIR(st.st_mode):
                if not (omit_app and path.parent == root and path.name == APP):
                    scan(path)
            else:
                require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1, '비정규 항목이 있습니다.')
                found.add(relative(path.relative_to(root).as_posix()))
    scan(root)
    return found


def verify_folder(folder, pin, *, omit_app=False, extra=None):
    paths = files_under(folder, omit_app=omit_app)
    index = folder / 'SHA256SUMS'
    require(fingerprint(index) == pin, 'SHA256SUMS가 검토 기준과 다릅니다.')
    expected = {}
    for line in index.read_text(encoding='utf-8').splitlines():
        digest, sep, name = line.partition('  ')
        require(sep and re.fullmatch('[a-f0-9]{64}', digest) and name not in expected,
                '잘못된 파일 목록입니다.')
        expected[relative(name)] = digest
    if extra:
        require(not expected.keys() & extra.keys(), '추가 파일과 원래 목록이 겹칩니다.')
        expected.update(extra)
    require(paths == expected.keys() | {'SHA256SUMS'}, '파일 목록과 폴더 내용이 다릅니다.')
    for name, digest in expected.items():
        require(fingerprint(folder / name) == digest, '파일 내용이 기준과 다릅니다.')
    return expected


def compare_app(mac, expected_count):
    """Only called on a release ZIP whose external digest has already matched."""
    app = mac / APP
    physical = files_under(app)
    inventory = {}
    with ZipFile(mac / ZIP) as archive:
        for info in archive.infolist():
            mode = info.external_attr >> 16
            if info.is_dir():
                require(stat.S_ISDIR(mode) and (info.filename == APP+'/' or
                        info.filename.startswith(APP+'/') and relative(info.filename[:-1])), 'ZIP 폴더 오류')
                continue
            name = relative(info.filename).removeprefix(APP+'/')
            require(stat.S_ISREG(mode) and info.filename == APP+'/'+name and name in physical
                    and name not in inventory, '앱 ZIP의 파일 목록이 다릅니다.')
            path = app / name
            with archive.open(info) as source:
                digest = file_digest(source, 'sha256').hexdigest()
            require(digest == fingerprint(path) and (mode & 0o111) == (path.lstat().st_mode & 0o111),
                    'ZIP과 앱의 파일 내용 또는 실행 권한이 다릅니다.')
            inventory[name] = digest
    require(physical == inventory.keys() and len(inventory) == expected_count, '앱 파일 수가 다릅니다.')
    return inventory


def compare_releases(mac, institution):
    pair = (fingerprint(mac / 'SHA256SUMS'), fingerprint(institution / 'SHA256SUMS'))
    require(pair in PAIRS, '함께 검증한 Mac 앱과 기관 설치본을 선택하세요.')
    mac_files = verify_folder(mac, pair[0], omit_app=True)
    server_files = verify_folder(institution, pair[1])
    versions = PAIRS[pair]
    # The original 1.5 receipt predates the version field. Read the signed
    # app metadata from the already hash-checked archive for every release.
    with ZipFile(mac / ZIP) as archive:
        metadata = plistlib.loads(archive.read(APP + '/Contents/Info.plist'))
    if versions in SECTION_BUILDS:
        require(metadata['CFBundleVersion'] == SECTION_BUILDS[versions], 'Mac 앱의 빌드 번호가 다릅니다.')
    require((metadata['CFBundleShortVersionString'],
             json.loads((institution / 'CHECK.json').read_bytes())['candidate']) == versions,
            '검증한 원본과 버전 표시가 다릅니다.')
    artifacts = {'mac-app': mac_files[ZIP], **{
        edition: server_files['server/' + edition + '.tar.gz'] for edition in SIZES[versions].servers
    }}
    pins = {'mac': pair[0], 'institution': pair[1], 'reference': REFERENCE}
    return artifacts, versions, pins


def section_inputs(mac, app, versions=SECTION_RELEASE):
    """The private rehearsal lives outside the shared server source and student handout."""
    receipt = json.loads((mac / 'CHECK.json').read_bytes())
    stages = ['ENGINE', 'FILES', 'PORTAL', 'BROWSER', 'CHECKCOPY', 'CHECKPUBLISH']
    if versions in PRACTICE_RELEASES:
        stages.append('CHECKRESTORE')
    stages.extend(['CHECKRETRY', 'CHECKRESULTS', 'CLEAN', 'PASSED'])
    require(versions in SECTION_BUILDS and (receipt['version'], receipt['server']) == versions
            and receipt['build_number'] == SECTION_BUILDS[versions] and receipt['section_stages'] == stages
            and receipt['classroom_stages'] == ['ENGINE', 'FILES', 'PORTAL', 'BROWSER', 'AUTHOR',
                                                'SAVE', 'FIRST', 'RETRY', 'CLEAN', 'PASSED']
            and receipt['changed_after_trial'] is False and receipt['production_approved'] is False,
            '분반 시연 앱과 점검 기록을 확인하세요.')
    names = {name for name in app if name.rsplit('/', 1)[-1] in SECTION_FILES}
    require(names == {ROOM + name for name in SECTION_FILES}, '분반 수업 전용 파일의 위치를 확인하세요.')
    return {'files': {name: app[ROOM + name] for name in SECTION_FILES},
            'stages': receipt['section_stages'],
            'performance_release': 'R10.49.39' if versions == SECTION_RELEASE else 'R10.49.40'}


def practice_inputs(mac, app, servers, versions=PRACTICE_RELEASE):
    """Bind the private walkthrough and compare actual sources across all three archives."""
    receipt = json.loads((mac / 'CHECK.json').read_bytes())
    resources = mac / APP / 'Contents/Resources'
    build = json.loads((resources / 'Build.json').read_bytes())
    require(versions in PRACTICE_RELEASES, '수업 자료의 버전을 확인하세요.')
    demo = WORKBOOK_FACULTY_ZIP if versions in WORKBOOK_RELEASES else PRACTICE_FACULTY_ZIP
    require([key for key in app if key.rsplit('/', 1)[-1] == 'Python-Class.html'] == [TOUR]
            and app[TOUR] == receipt['classroom_tour_sha256'] == build['classroom_tour_sha256'] == TOUR_SHA256
            and receipt['faculty_sha256'] == build['faculty_sha256'] == demo
            and build['production_approved'] is False and build['server'] == versions[1],
            '첫 수업 시연 자료와 원본 지문을 확인하세요.')
    prefix = 'Autograde-Institution-Python/source/'
    support = {'scripts/deploy/deploy.py', 'scripts/deploy/deployment_config.py', 'scripts/deploy/supervisor.py',
               'config/nginx-autograde-portal.conf.example', 'config/nginx-autograde-next.locations.conf.example',
               'web/package.json', 'web/package-lock.json', 'web/next-env.d.ts', 'web/next.config.ts',
               'web/tsconfig.json', 'web/tests/fixtures.ts'}

    def shared(entries, root):
        files = {}
        for path, digest in entries.items():
            if path.startswith(root):
                name = path.removeprefix(root)
                if name in support or name.startswith(('src/autograde/', 'web/src/')):
                    files[name] = digest
        return files

    common = shared(app, ROOM + prefix)
    pin = sha256(json.dumps(common, sort_keys=True).encode()).hexdigest()
    count, reference = {PRACTICE_RELEASE: (367, PRACTICE_SOURCE), WORKBOOK_RELEASE: (367, WORKBOOK_SOURCE),
                        QUIZ_RELEASE: (370, QUIZ_SOURCE)}[versions]
    require(len(common) == count and build['shared_source_sha256'] == pin == reference
            and common == shared(servers['standard'], prefix) == shared(servers['google'], prefix),
            '공통 수업 소스와 기관판의 일치 여부를 확인하세요.')
    return {'file': TOUR, 'sha256': TOUR_SHA256, 'shared_source_sha256': pin, 'shared_files': len(common)}


def _quiz_inputs(mac, app, rows):
    """Match every offline instructor variant against the installed server's private catalog."""
    locations = {ROOM + name for name in QUIZ_FILES} | {QUIZ_CATALOG}
    names = set(QUIZ_FILES) | {'python_score_catalog.json'}
    require({k for k in app if k.rsplit('/', 1)[-1] in names} == locations,
            '수업 전환 화면과 서버 문제 자료의 위치를 확인하세요.')
    path = mac / APP / QUIZ_CATALOG
    catalog = json.loads(path.read_bytes())
    expected = {f"{row['kind']}-{row['value']}": row['instructor'] for row in rows}
    require(len(expected) == len(rows) == 22 and catalog == expected and fingerprint(path) == app[QUIZ_CATALOG],
            '교수자용 오프라인 예제와 수업 서버의 22개 문제가 다릅니다.')
    return {key: app[key] for key in sorted(locations)}


def workbook_inputs(mac, app, versions=WORKBOOK_RELEASE):
    """Keep the instructor-only ZIP outside the web server. Verify the actual published exercises."""
    resources = mac / APP / 'Contents/Resources'
    receipt = json.loads((mac / 'CHECK.json').read_bytes())
    build = json.loads((resources / 'Build.json').read_bytes())
    trace = ['ENGINE', 'FILES', 'PORTAL', 'BROWSER', 'PREVIEW', 'CHECKDRAFT', 'CHECKGRADE',
             'CHECKRESULTS', 'CLEAN', 'PASSED']
    require(versions in WORKBOOK_RELEASES and receipt.get('workbook_stages') == trace
            and (receipt['version'], build['server']) == versions
            and build.get('workbook_sha256') == receipt.get('workbook_sha256') == WORKBOOK_PIN
            and build.get('trial') is True and build.get('production_approved') is False,
            '수업 묶음의 점검 기록이 다릅니다.')
    require([name for name, value in app.items() if value == WORKBOOK_PIN] == [FACULTY + WORKBOOK_FILE]
            and app.get(SHORTCUT) == SHORTCUT_PIN and ROOM + 'workbook_room.py' in app,
            '교수자 전용 수업 묶음의 위치를 확인하세요.')
    chooser = _embedded((resources / 'Faculty/workshop.html').read_bytes(),
                        b'<script id="workshopData" type="application/json">')
    rows = chooser['rows']
    selected = {('count', 75), ('streak', 80), ('best', 4)}
    originals = {f"Autograde-Python-{r['kind']}-{r['value']}-instructor.zip":
                 b64decode(r['instructor'], validate=True)
                 for r in rows if (r['kind'], r['value']) in selected}
    require(len(rows) == 22 and len(originals) == 3, '수업 묶음의 기본 문제를 확인하세요.')
    with ZipFile(resources / 'Faculty' / WORKBOOK_FILE) as archive:
        require(archive.namelist() == ['READ-ME.txt', *originals]
                and all(archive.read(name) == raw for name, raw in originals.items()),
                '교수자 등록 ZIP과 실습 자료가 다릅니다.')
    # The chooser injects a public lessons array immediately before this common tail.
    runtime = json.loads('{"lessons":[]' + chooser['tail'])
    practice = _embedded((resources / 'Practice.html').read_bytes(), b'<script type="application/json" id="data">')
    require(runtime == {**practice, 'lessons': []} and len(runtime['notices']) == 14,
            '학생 연습장과 앱의 실행 환경 및 고지가 다릅니다.')
    files = {path: app[path] for path in (SHORTCUT, ROOM + 'workbook_room.py')}
    if versions == QUIZ_RELEASE:
        files.update(_quiz_inputs(mac, app, rows))
    return {'files': files,
            'stages': trace, 'exercises': len(originals), 'variants': len(rows), 'shared_runtime': True}


def compare_server(installation, review, expected_counts):
    inventories = {}
    for edition, count in expected_counts.items():
        found = {}
        path = installation / 'server' / (edition + '.tar.gz')
        with tarfile.open(path, 'r:gz') as archive:
            for member in archive:
                name = relative(member.name)
                require(member.isfile() and member.size <= 32 << 20 and name not in found, '서버 파일 목록 오류')
                with archive.extractfile(member) as data:
                    found[name] = file_digest(data, 'sha256').hexdigest()
        index = review / 'inventory' / (edition + '.json')
        require(len(found) == count and json.loads(index.read_bytes()) == found, '기관판 파일 목록 불일치')
        inventories[edition] = found
    return inventories


def _prop(name, value):
    return {'name': 'autograde:' + name, 'value': value}


def sbom(report):
    components = []
    # A hash of a license text or provenance record is NOT a hash of a binary.
    # Only verified delivery files and archives receive hashes.
    # The report is read back from canonical JSON, which sorts object keys.
    # Keep the BOM's previously issued, meaningful package order on both paths.
    for key in ('mac-app', 'standard', 'google'):
        if key not in report['artifacts']:
            continue
        sha = report['artifacts'][key]
        components.append({'bom-ref': key, 'type': 'application', 'name': 'Autograde Python ' + key,
                           'version': report['mac_version'] if key == 'mac-app' else report['release'],
                           'hashes': [{'alg': 'SHA-256', 'content': sha}]})
    if 'faculty' in report:
        # These are actual files bundled in the Mac release. Do not label a
        # notice hash or a dependency record as the digest of a binary.
        desktop, = [c for c in components if c['bom-ref'] == 'mac-app']
        desktop['components'] = [
            {'bom-ref': 'faculty/' + name, 'name': FACULTY + name, 'type': 'file',
             'hashes': [{'alg': 'SHA-256', 'content': digest}]}
            for name, digest in sorted(report['faculty']['files'].items())]
        if 'sections' in report:
            desktop['components'].extend(
                {'bom-ref': 'room/' + name, 'name': ROOM + name, 'type': 'file',
                 'hashes': [{'alg': 'SHA-256', 'content': digest}]}
                for name, digest in sorted(report['sections']['files'].items()))
        if 'practice' in report:
            desktop['components'].append(
                {'bom-ref': 'walkthrough/Python-Class.html', 'name': report['practice']['file'], 'type': 'file',
                 'hashes': [{'alg': 'SHA-256', 'content': report['practice']['sha256']}]})
        if 'workbook' in report:
            desktop['components'].extend(
                {'bom-ref': 'workbook/' + name.rsplit('/', 1)[-1], 'name': name, 'type': 'file',
                 'hashes': [{'alg': 'SHA-256', 'content': digest}]}
                for name, digest in sorted(report['workbook']['files'].items()))
    for item in report['components']:
        part = {'bom-ref': item['id'], 'type': 'library', 'name': item['name']}
        if item['version']:
            part['version'] = item['version']
        props = [_prop(key, item[key]) for key in ('group', 'origin', 'note', 'declared') if item[key]]
        props += [_prop('evidence-sha256', item['evidence'])]
        for field in ('targets','issues','notices'):
            props += [_prop(field, v) for v in item[field]]
        part['properties'] = props
        components.append(part)
    return {'$schema': 'http://cyclonedx.org/schema/bom-1.6.schema.json',
            'bomFormat': 'CycloneDX', 'specVersion': '1.6', 'version': 1,
            'metadata': {'properties': [_prop('production-approved', 'false'),
                          _prop('scope', 'Combined delivery review. No complete transitive dependency graph.')]},
            'components': components, 'compositions': [{'aggregate': 'incomplete'}]}


def _embedded(page, marker):
    _, start, payload = page.partition(marker)
    body, sep, _ = payload.partition(b'</script>')
    require(start and sep and body, '시연 실습의 데이터가 없습니다.')
    return json.loads(body)


def faculty_inputs(mac, app, versions=None):
    """Check the pinned demo assets, including the nested export, without executing them."""
    resources = mac / APP / 'Contents/Resources'
    pin = PRACTICE_FACULTY_INDEX if versions == PRACTICE_RELEASE else FACULTY_INDEX
    expected = FACULTY_FILES
    extra = None
    if versions in WORKBOOK_RELEASES:
        pin = WORKBOOK_FACULTY_INDEX
        extra = {WORKBOOK_FILE: WORKBOOK_PIN}
        expected = expected | {'workshop.html', 'classroom.html', WORKBOOK_FILE}
    files = verify_folder(resources / 'Faculty', pin, extra=extra)
    require(files.keys() == expected, '교수자 시연 자료의 구성이 다릅니다.')
    files['SHA256SUMS'] = pin
    require({k.removeprefix(FACULTY): v for k, v in app.items() if k.startswith(FACULTY)} == files,
            '시연 자료와 Mac 앱의 파일 목록이 다릅니다.')
    workshop = _embedded((resources / 'Faculty/practice.html').read_bytes(),
                         b'<script id="workshopData" type="application/json">')
    marker = b'<script type="application/json" id="data">'
    practice = _embedded((resources / 'Practice.html').read_bytes(), marker)
    runtime = workshop['runtimeData']
    with ZipFile(BytesIO(b64decode(workshop['exports']['student'], validate=True))) as student:
        require(student.namelist() == ['Autograde-Python-Lab.html'] and
                student.infolist()[0].file_size <= 20 << 20, '시연의 학생용 파일 구성을 확인하세요.')
        exported = _embedded(student.read('Autograde-Python-Lab.html'), marker)
    require(exported == runtime and len(runtime['notices']) == 14 and
            set(runtime) == {'lessons', 'worker', 'bridge', 'assets', 'notices', 'version', 'pyodide'} and
            {**practice, 'lessons': runtime['lessons']} == runtime,
            '시연, 학생용 내보내기, 앱 실습의 실행 환경과 고지를 확인하세요.')
    return {'files': files, 'shared_runtime': True, 'student_notices': len(runtime['notices'])}


def compare_notices(review, manifest, report):
    """Check the partial SBOM and the notice-to-component mapping independently of rendering."""
    files = {k: v for k, v in manifest.items() if k.startswith('notices/')}
    parts = report['components']
    require(len(parts) == 628 and len(files) == report['notice_count'] == 349 and
            [part['id'] for part in parts] == [f'part-{i:04d}' for i in range(1, len(parts) + 1)] and
            all(k == 'notices/' + v + '.txt' for k, v in files.items()) and
            {k for part in parts for k in part['notices']} == files.keys(),
            '구성품과 고지 파일의 연결을 확인하세요.')
    require(json.loads((review / 'software.cdx.json').read_bytes()) == sbom(report),
            '부분 구성품 목록이 배포 자료와 다릅니다.')


def main():
    parser = ArgumentParser(description='검토 자료와 원본 배포 폴더를 오프라인에서 대조합니다.')
    parser.add_argument('--mac', required=True, type=Path)
    parser.add_argument('--installation', required=True, type=Path)
    parser.add_argument('--review', type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument('--manifest-sha256', required=True, help='별도 경로로 공유받은 검토용 SHA256SUMS의 SHA-256')
    args = parser.parse_args()
    try:
        manifest = verify_folder(args.review, args.manifest_sha256)
        artifacts, versions, pins = compare_releases(args.mac, args.installation)
        sizes = SIZES[versions]
        app = compare_app(args.mac, sizes.mac)
        servers = compare_server(args.installation, args.review, sizes.servers)
        report = json.loads((args.review / 'review.json').read_bytes())
        require((report['mac_version'], report['release']) == versions and
                all(report['pinned_inputs'][key] == value for key, value in pins.items()) and
                artifacts == report['artifacts'] and report['production_approved'] is False and
                report['license_review_complete'] is False and report['complete_sbom'] is False and
                report['file_counts'] == sizes.files and
                json.loads((args.review / 'inventory/mac-app.json').read_bytes()) == app,
                '검토 기록과 원본이 다릅니다.')
        if versions in PRACTICE_RELEASES:
            require(report.get('practice') == practice_inputs(args.mac, app, servers, versions), '첫 수업 시연 자료를 확인하세요.')
        if versions in SECTION_BUILDS:
            require(report.get('sections') == section_inputs(args.mac, app, versions), '분반 시연 자료를 확인하세요.')
        if versions in WORKBOOK_RELEASES:
            require(report.get('workbook') == workbook_inputs(args.mac, app, versions), '수업 묶음의 점검 기록을 확인하세요.')
        if versions in FACULTY_RELEASES:
            require(report.get('faculty') == faculty_inputs(args.mac, app, versions), '교수자 시연 파일을 확인하세요.')
            compare_notices(args.review, manifest, report)
        print(json.dumps(dict(matched=True, review_files=len(manifest), app_files=len(app),
                              server_editions=2, production_approved=False)))
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, BadZipFile, tarfile.TarError) as exc:
        raise SystemExit('대조 실패 · 원본 폴더와 별도 제공된 검토 지문을 확인하세요. ' + type(exc).__name__) from None


if __name__ == '__main__':
    main()
