"""A professor handoff should never silently change the classroom examples or import other files."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_python_professor_demo as demo
finally:
    sys.path.pop(0)


@pytest.fixture
def sample(tmp_path, monkeypatch):
    kit = tmp_path.resolve() / 'test.zip'
    payload = b'reviewed private example'
    with ZipFile(kit, 'x') as zip_file:
        for name in ['practice.html', 'START.html', 'scores.html', 'MAKE-LESSON.html']:
            zip_file.writestr(name, '<html></html>')
        zip_file.writestr(demo.LESSON, payload)
    monkeypatch.setattr(demo, 'FACULTY', sha256(kit.read_bytes()).hexdigest())
    monkeypatch.setattr(demo, 'PRIVATE', sha256(payload).hexdigest())
    return kit


def test_teacher_demo_uses_pinned_assets_and_no_unrelated_files(sample):
    root = sample.parent
    (root / 'student.csv').write_text('unrelated')
    a, b = root / 'a.zip', root / 'b.zip'
    assert demo.build(sample, a) == demo.build(sample, b)
    with ZipFile(a) as kit:
        assert 'student.csv' not in kit.namelist()
        sums = kit.read('SHA256SUMS').decode().splitlines()
        assert {line[66:] for line in sums} == set(kit.namelist()) - {'SHA256SUMS'}
        assert all(sha256(kit.read(line[66:])).hexdigest() == line[:64] for line in sums)
        html = kit.read('START.html').decode()
        for tag in ('script', 'style'):
            block, = re.findall(f'<{tag}>(.*?)</{tag}>', html, re.S)
            assert 'sha256-' + b64encode(sha256(block.encode()).digest()).decode() in html
        assert not re.search(r'(?:src|href)="(?:https?:|//)', html)
        copies = [kit.read(f'instructor-only/attempt-{i}/main.py') for i in (1, 2, 3)]
        assert len(set(copies)) == 3 and copies[2].startswith(copies[0])
        assert [sha256(c).hexdigest() for c in copies[:2]] == list(demo.EXAMPLES.values())
    with pytest.raises(ValueError):
        demo.build(sample, a)


def test_substituted_zip_or_panel_never_creates_output(sample, monkeypatch):
    out = sample.with_name('out.zip')
    monkeypatch.setitem(demo.PANELS, 'teacher', '1' * 64)
    with pytest.raises(ValueError):
        demo.build(sample, out)
    assert not out.exists()
    sample.write_bytes(b'not approved')
    with pytest.raises(ValueError):
        demo.build(sample, out)
    assert not out.exists()


def test_private_assignment_requires_second_digest(sample, monkeypatch):
    monkeypatch.setattr(demo, 'PRIVATE', '2' * 64)
    with pytest.raises(ValueError, match='120점'):
        demo.assemble(sample)


def test_guided_edition_rebuilds_practice_inventory_and_both_manifests(tmp_path, monkeypatch):
    lesson = BytesIO()
    with ZipFile(lesson, 'w') as source:
        source.writestr('document.json', '{"title":"bicycle"}')
    kit = tmp_path.resolve() / 'faculty.zip'
    with ZipFile(kit, 'x') as z:
        z.writestr(demo.LESSON, lesson.getvalue())
        for filename in ('START.html', '00-START-HERE.txt'):
            z.writestr(filename, demo.notices.POINTS_RELEASE)
        for filename in ['practice.html', 'scores.html', 'MAKE-LESSON.html', 'SHA256SUMS', 'Browser-Notices.zip']:
            z.writestr(filename, 'prior')

    def render(editor, teacher, *, featured, guided):
        assert editor == b'prior' and teacher == lesson.getvalue()
        assert featured == {'title': 'bicycle'} and guided
        return b'current'

    def review(pages, *, review_points, guided):
        assert guided and review_points and pages['practice.html'] == b'current'
        return b'new inventory'

    monkeypatch.setattr(demo, 'FACULTY', sha256(kit.read_bytes()).hexdigest())
    monkeypatch.setattr(demo, 'PRIVATE', sha256(lesson.getvalue()).hexdigest())
    monkeypatch.setattr(demo.rehearsal, 'render', render)
    monkeypatch.setattr(demo.notices, 'review', review)
    with pytest.raises(ValueError, match='단계별'):
        demo.assemble(kit, guided=True)
    monkeypatch.setattr(demo, 'GUIDED_PRACTICE', sha256(b'current').hexdigest())
    legacy = demo.assemble(kit)
    assert legacy['lab/practice.html'] == legacy['lab/SHA256SUMS'] == b'prior'
    assert 'R10.49.28</span>' in legacy['START.html'].decode()
    files = demo.assemble(kit, guided=True)
    assert files['lab/Browser-Notices.zip'] == b'new inventory'
    assert files['lab/practice.html'] == b'current'
    for label in ('START.html', 'lab/START.html', 'lab/00-START-HERE.txt'):
        assert demo.notices.GUIDED_RELEASE.encode() in files[label]
    for prefix in ('', 'lab/'):
        refs = {name.removeprefix(prefix): content for name, content in files.items()
                if name.startswith(prefix) and name != prefix + 'SHA256SUMS'}
        assert files[prefix + 'SHA256SUMS'] == demo._manifest(refs)
