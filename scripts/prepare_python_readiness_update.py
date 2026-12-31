"""Produce a self-contained one-step preparation tool from the reviewed .21 template.

Keep earlier standalone kits byte reproducible. Only the current and previous
builds of one edition can be used together. The installer checks both the
old and new manifests again before switching source trees.
"""
from hashlib import sha256
from pathlib import Path

TEMPLATE = Path(__file__).with_name('prepare_python_feedback_update.py')
TEMPLATE_PIN = 'd98aadf2c2db114c974421a4f82468b61c50ac65d8f462884fc7a7772b4260d9'
READINESS = {
    'standard': 'f9b7cb67e9f7d71a6619a40e12a8559f8b8a60e15a5aae265766c709e9708d26',
    'google': 'c568602d91a96e40d749069d50d6c381c9af5474d69a78846f83ee17d91d1b5f',
}
MANIFESTS = {
    '0f9ed83843c70fdc17a67d6e67a59d6b0368bc95fe6ad43943bc92736475e08a': ('standard', 22),
    '28d37cb61e409afe955dd2ffa28bfe6911a5e005db4b4ffd23dc015f94cc041a': ('google', 22),
}
TRANSITION = 'course-readiness-r10.49.21-r10.49.22'
DELIVERY = {
    'standard': 'd3819332c343aa02a308ccd925a05118a7a9184682be2119c28f7f457284dd73',
    'google': '923ebd97d59d6bb103614df418a20a6b64ae18400900ae73a6dcc38929cf6756',
}
DELIVERY_MANIFESTS = {
    'f13183aba91953ae431e3b2cc302ad6f1b6f1b6ad430db213bfb9bc0e3130065': ('standard', 23),
    'c7a7a276e0c7d5118b144fec030defdc2d9d4b908621f4e43768ce0618247884': ('google', 23),
}
DELIVERY_TRANSITION = 'student-delivery-r10.49.22-r10.49.23'


COHORT_TRANSITION = 'feedback-cohort-r10.49.23-r10.49.24'
COHORT = {
    'standard': 'e281a3c83dbe233e4a086955a4d9ad43c5c96bca27281d43088e7030cdc1a46f',
    'google': '2c60b22a45b8f5d34d78a60ce40da324b1b45ae529bb33439c3dacb1314bd5df',
}
COHORT_MANIFESTS = {
    'bafe0edc8b52dcd07aa240cbb880bdafbd5aaee19a843a094ba62617808b5ffc': ('standard', 24),
    '3f50acb9160c82a68f0b1b6137b38471a96992c25733564af6e4e014ffd29961': ('google', 24),
}


BULK_TRANSITION = 'bulk-studio-r10.49.24-r10.49.25'
BULK = {
    'standard': 'f1a8a2fcab94e18daf55cf9b9b25db468907e8970827cd90272c015518642bc3',
    'google': 'd20582e14cb0ff77e2e642dbdfd90e549f47d9b26a327bec9ba661a6fa96f8a4',
}
BULK_MANIFESTS = {
    '3191d4629883f3206341924f1837fc8110e45ee9771daea4ea83127b0baf1f04': ('standard', 25),
    '2c44358e2632b62a44f3ce36ef345ca3be02ecdcbfd6f42e6fb77e7cd0619d11': ('google', 25),
}


def source(*, delivery=False, cohort=False, bulk=False) -> bytes:
    if sum((delivery, cohort, bulk)) > 1:
        raise ValueError('기관 평가판 한 개만 선택하세요.')
    raw = TEMPLATE.read_bytes()
    if sha256(raw).hexdigest() != TEMPLATE_PIN:
        raise ValueError('수업 준비 평가판의 설치 도구 원본을 확인하세요.')
    text = raw.decode('utf-8')
    # Reuse the path, file and unpack checks exactly. Do not permit a kit
    # substitution that happens to be recognized by an older installer.
    header, _, rest = text.partition('\nMANIFESTS = ')
    _, _, functions = rest.partition('\ndef _read(')
    if not functions:
        raise ValueError('기관 설치 도구의 구조를 확인하세요.')
    previous = {
        'bc1398765eb6efd54672d09ac9ff1fd2a17cc11d466516dcfcc5e5a24d91647b': ('standard', 21),
        'bb2ac67ba712985a044c6b6f7cef6b11050390bb7621136d953fa6a42cbef881': ('google', 21),
    }
    if bulk:
        version, allowed, kits, step = 25, COHORT_MANIFESTS | BULK_MANIFESTS, BULK, BULK_TRANSITION
    elif cohort:
        version, allowed, kits, step = 24, DELIVERY_MANIFESTS | COHORT_MANIFESTS, COHORT, COHORT_TRANSITION
    elif delivery:
        version, allowed, kits, step = 23, MANIFESTS | DELIVERY_MANIFESTS, DELIVERY, DELIVERY_TRANSITION
    else:
        version, allowed, kits, step = 22, previous | MANIFESTS, READINESS, TRANSITION
    settings = (f'\nMANIFESTS = {allowed!r}\n'
                f'TARGETS = {{{version}: {kits!r}}}\n'
                f'TRANSITIONS = {{{version}: {step!r}}}\n')
    generated = header + settings + '\ndef _read(' + functions
    generated = generated.replace('R10.49.11~{max(TARGETS)}', f'R10.49.{version - 1}~{{max(TARGETS)}}')
    return generated.encode('utf-8')
