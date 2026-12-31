"""Offline instructor walkthrough. Include only the reviewed practice and example answers."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from html import escape
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_python_acceptance as pack
from scripts import build_python_rehearsal as rehearsal
from scripts import faculty_pack_notices as notices
from scripts.build_cohort_portable import _manifest, _replace


FACULTY = '2a873c734931930284f59960f27c7630d64f39d6f0bdf73e831f165600bc757d'
GUIDED_PRACTICE = '847dd992c0bf8d73d37a09e2a1d6caeac2528190918a80f9521bf5c85a7273ae'
PRIVATE = '7579278a36842ea40aedae89e73289e5810011271616f4d12c98fb2e6374af90'
LESSON = 'bicycle-120/instructor-only/Autograde-Instructor-Python.zip'
EXAMPLES = {
    'partial': 'b33e4bdeed80d7cfc354081c41e2c64fd617cee7dd6e380f356edc7c35e3755d',
    'solution': 'e535bba9015f24849c9fa98b565a36a09a1e6051309063579c874abed01ade89',
}
PANELS = {
    'result-3': 'e457a6161befa599c88d408b1a00ea4cbea9712ce54afcebd984c6030a87ff7c',
    'teacher': '0f00335dfd5938eaea3b2c34fb38ea6c0d7e495fbac9a3758ec71ad85c931b38',
}


def _checked(path, expected, maximum):
    path = path.absolute()
    if path.resolve(strict=True) != path or not path.is_file() or path.stat().st_size > maximum:
        raise ValueError("원본 파일과 실제 경로를 확인하세요.")
    with path.open('rb') as stream:
        raw = stream.read(maximum + 1)
    if sha256(raw).hexdigest() != expected:
        raise ValueError("검증된 교수자용 실습 파일과 다릅니다.")
    return raw


def render(template, examples, *, guided=False):
    template = _replace(template, '@@release@@', notices.GUIDED_RELEASE if guided else 'R10.49.28')
    instruction = '처음 코드로 모의 제출 후 한 줄 수정 적용을 눌러 보세요.<br>'
    template = _replace(template, '@@next_step@@', instruction if guided else '')
    for key in examples:
        template = template.replace('@@' + key + '@@', escape(examples[key].decode('utf-8')))
    for tag in ('script', 'style'):
        fragment, = re.findall(f'<{tag}>(.*?)</{tag}>', template, re.S)
        digest = b64encode(sha256(fragment.encode('utf-8')).digest()).decode('ascii')
        template = template.replace('@@' + tag + '@@', 'sha256-' + digest)
    if '@@' in template:
        raise ValueError("시연 안내서에 채우지 않은 항목이 있습니다.")
    return template.encode()


def _guide(pages):
    # Rebuild the exercise and its own inventory together. Retain all grade
    # inputs, student files and the editor from the reviewed faculty pack.
    teacher = pages[LESSON]
    with ZipFile(BytesIO(teacher)) as z:
        document = json.loads(z.read('document.json'))
    practice = rehearsal.render(pages[notices.EDITOR], teacher, featured=document, guided=True)
    if sha256(practice).hexdigest() != GUIDED_PRACTICE:
        raise ValueError('검토한 단계별 실습 화면과 다릅니다.')
    pages[notices.PRACTICE] = practice
    pages['Browser-Notices.zip'] = notices.review(pages, review_points=True, guided=True)
    for name in ('START.html', '00-START-HERE.txt'):
        pages[name] = _replace(pages[name], notices.POINTS_RELEASE.encode(), notices.GUIDED_RELEASE.encode())
    del pages['SHA256SUMS']
    pages['SHA256SUMS'] = _manifest(pages)


def assemble(faculty, *, guided=False):
    raw = _checked(faculty, FACULTY, 32 << 20)
    with ZipFile(BytesIO(raw)) as z:
        pages = {name: z.read(name) for name in z.namelist()}
    if sha256(pages[LESSON]).hexdigest() != PRIVATE:
        raise ValueError('7개 항목이 있는 120점 과제를 확인하세요.')
    if guided:
        _guide(pages)
    files = {'lab/' + name: data for name, data in pages.items()}
    root = pack.ROOT / 'src/autograde/workshops/python_bicycle/instructor'
    examples = {name: _checked(root / (name + '.py'), pin, 1 << 14) for name, pin in EXAMPLES.items()}
    # Match three distinct official submissions in test_institution_bulk_class.
    examples['revision'] = examples['partial'] + b'\n# independent revision\n'
    for i, key in enumerate(('partial', 'solution', 'revision'), 1):
        files[f'instructor-only/attempt-{i}/main.py'] = examples[key]
    panels = pack.ROOT / 'docs/testing/assets/python-portal-1049-28'
    for key, digest in PANELS.items():
        files[f'panels/{key}.png'] = _checked(panels / (key + '.png'), digest, 128 << 10)
    files['START.html'] = render(pack._source(pack.ROOT, 'scripts/python_professor_demo.html').decode(),
                                 examples, guided=guided)
    links = re.findall(r'(?:href|src)="([^"]+)"', files['START.html'].decode())
    if not links or any(link not in files for link in links):
        raise ValueError("시연 안내서에서 열 수 없는 파일이 있습니다.")
    files['SHA256SUMS'] = _manifest(files)
    return files


def build(faculty, target, *, guided=False):
    path = target.absolute()
    if path.suffix != '.zip' or path.parent.resolve(strict=True) != path.parent or os.path.lexists(path):
        raise ValueError('기존 폴더 아래에 새 ZIP 이름을 지정하세요.')
    files = assemble(faculty, guided=guided)
    raw = pack._archive(files)
    with TemporaryDirectory(dir=path.parent) as stage:
        tmp = Path(stage) / 'demo.zip'
        tmp.write_bytes(raw)
        tmp.chmod(0o600)
        with ZipFile(tmp) as z:
            if z.testzip() or set(z.namelist()) != set(files) or any(z.read(k) != v for k, v in files.items()):
                raise ValueError('교수자용 실습 파일 대조에 실패했습니다.')
        os.link(tmp, path)
    return sha256(raw).hexdigest()


if __name__ == '__main__':
    ap = ArgumentParser(allow_abbrev=False, description=__doc__)
    ap.add_argument('--faculty', type=Path, required=True)
    ap.add_argument('--output', type=Path, required=True)
    ap.add_argument('--guided', action='store_true', help='Build the guided R10.49.28.1 professor edition')
    args = ap.parse_args()
    try:
        print(build(args.faculty, args.output, guided=args.guided), args.output.name)
    except (ValueError, OSError) as exc:
        ap.error(str(exc))
