"""Build-only reconstruction of issued operator tools.

Descending source line ranges are one-based, end exclusive. Both sides
are byte-pinned. These edits are never shipped to or run at a school.
"""
from hashlib import sha256

from scripts.classroom_maintenance import checked, read_file

_PORTAL_TOOLS = {
    'maintain.py': (
        '8fc45dd8ef8462824fe75b50476697f808becf39be4430d405a57dc6a6ed9caf',
        'e451cf61c90dd46dfec75c105ad331997394deb39961fc1d5a76cf77a37d7dfc',
        (
            (119, 121, "    if target != 29:\n        raise ValueError('R10.49.29용 도구와 같은 ZIP에 포함된 서버 압축 파일을 사용하세요.')\n"),
            (103, 105, ''),
            (96, 97, '    for version, pins in ((29, PORTAL), (28, RECEIPT), (27, CURRENT)):\n'),
            (61, 62, "        raise ValueError('지원하는 R10.49.25, .26, .27, .28, .29 기관 설치본을 확인하세요.')\n"),
            (45, 47, "    'upgrade_release.py': '5f974dbb45b34492e45f89123528efceb88d1811683ca3381622e49c72392509',\n    'upgrade_compatibility.py': '562d72241cd6e2eff18c0826589b0678f6af720a0a266ea1ee76b4445c3dd246',\n"),
            (41, 43, ''),
            (28, 30, ''),
        ),
    ),
    'scripts/deploy/upgrade_release.py': (
        '5cfdf36cea86de4412c2795166ebabac0fd3e9eef58ea33a850f430fd6efcb4d',
        '5f974dbb45b34492e45f89123528efceb88d1811683ca3381622e49c72392509',
        (
            (859, 862, ''),
            (57, 58, ''),
            (31, 32, '    _PORTAL_TRANSITION,\n'),
        ),
    ),
    'scripts/deploy/upgrade_compatibility.py': (
        'f4b1298ec568fc084ca83e695bd240cfa6ead55a241f522762d9200b46e13938',
        '562d72241cd6e2eff18c0826589b0678f6af720a0a266ea1ee76b4445c3dd246',
        (
            (792, 797, '        if portal:\n'),
            (785, 786, '    later_step = portal or points or bulk or cohort or delivery or readiness or opening or learner or vendor or maintenance or followup or batch\n'),
            (772, 773, ''),
            (766, 767, "        raise ValueError('스키마 28 전환에는 검증한 R10.49.12~R10.49.29 설치본의 원본 파일이 필요합니다.')\n"),
            (720, 722, ''),
            (664, 668, '        if digest in _PORTAL_RELEASES:\n'),
            (636, 644, ''),
        ),
    ),
}

_ISSUED = {
    'maintain.py': (
        'e451cf61c90dd46dfec75c105ad331997394deb39961fc1d5a76cf77a37d7dfc',
        'daa76a0339d9ac7fac2a217a3dc8f1855a7595c2c844d25fa31e7c2bda7ec521',
        (
            (113, 115, ''),
            (99, 101, ''),
            (92, 93, '    for version, pins in ((28, RECEIPT), (27, CURRENT)):\n'),
            (57, 58, "        raise ValueError('지원하는 R10.49.25, .26, .27, .28 기관 설치본을 확인하세요.')\n"),
            (41, 43, "    'upgrade_release.py': '6f860ae943c03919353f3ecfa88199417474a22bbb82990d01f5aca6e292e77f',\n    'upgrade_compatibility.py': 'aa1840f6cd96a70edb96eaf3e1856c94449af514a2a6148937e3f66251c46884',\n"),
            (37, 39, ''),
            (26, 28, ''),
        ),
    ),
    'scripts/deploy/upgrade_release.py': (
        '5f974dbb45b34492e45f89123528efceb88d1811683ca3381622e49c72392509',
        '6f860ae943c03919353f3ecfa88199417474a22bbb82990d01f5aca6e292e77f',
        (
            (858, 861, ''),
            (56, 57, ''),
            (31, 32, ''),
        ),
    ),
    'scripts/deploy/upgrade_compatibility.py': (
        '562d72241cd6e2eff18c0826589b0678f6af720a0a266ea1ee76b4445c3dd246',
        'aa1840f6cd96a70edb96eaf3e1856c94449af514a2a6148937e3f66251c46884',
        (
            (778, 785, '        if receipt or was_receipt:\n'),
            (771, 772, '    later_step = points or bulk or cohort or delivery or readiness or opening or learner or vendor or maintenance or followup or batch\n'),
            (759, 760, ''),
            (753, 754, "        raise ValueError('스키마 28 전환에는 검증한 R10.49.12~R10.49.28 설치본의 원본 파일이 필요합니다.')\n"),
            (727, 728, ''),
            (656, 660, '        if digest in _POINTS_RELEASES:\n'),
            (635, 645, ''),
        ),
    ),
}


_SWITCHER = 'scripts/deploy/upgrade_release.py'
_BEFORE_SETUP = {
    _SWITCHER: (
        'c00ac47502cae1711fb4b869ac921ec6f49a1d231dd293df942502d4e05d8929',
        _PORTAL_TOOLS[_SWITCHER][0],
        (
            (933, 936, '    with _maintenance(tool, root, profile):\n'),
            (200, 201, '            yield\n'),
            (174, 193, ''),
            (163, 170, '        # This lock spans metadata replacement, unlike a lock on installation.json.\n'
                       "        guard = locks.enter_context(_lock(root / 'run/supervisor.lock', create=create_lock))\n"),
            (161, 162, 'def _maintenance(tool, root, profile, *, create_lock=True):\n'),
        ),
    ),
}


def checked_source(path, pin, limit=1 << 20):
    """Only issued kits consume the pre-setup switcher. Keep both byte checks."""
    if '/'.join(path.parts[-3:]) != _SWITCHER:
        return checked(path, pin, limit)
    if pin != _BEFORE_SETUP[_SWITCHER][1]:
        raise ValueError('이전 버전 갱신 도구의 지문이 변경됐습니다.')
    data = read_file(path, limit)
    if sha256(data).hexdigest() == pin:
        return data
    return _restore(_BEFORE_SETUP, _SWITCHER, data)


def issued_tool(key: str, data: bytes, *, target=28) -> bytes:
    if target not in (27, 28, 29):
        raise ValueError('이전 패키지 번호를 확인하세요.')
    original = _restore(_PORTAL_TOOLS, key, data)
    return original if target == 29 else _restore(_ISSUED, key, original)


def _restore(patch, key, data):
    if key not in patch or sha256(data).hexdigest() != patch[key][0]:
        raise ValueError('이전 버전 갱신 도구의 원본이 변경됐습니다.')
    _, approved, edits = patch[key]
    lines = data.decode('utf-8').splitlines(keepends=True)
    for start, end, replacement in edits:
        lines[start - 1:end - 1] = [replacement]
    result = ''.join(lines).encode('utf-8')
    if sha256(result).hexdigest() != approved:
        raise ValueError('이전 버전 갱신 도구의 지문이 일치하지 않습니다.')
    return result
