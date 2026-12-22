"""Build the no-network checker. Never embed a course, student record, CSV, or source file."""
from __future__ import annotations

from base64 import b64encode
from hashlib import sha256
from importlib.resources import files
import json
import re


def _asset(name):
    return files('autograde').joinpath('workshops').joinpath('semester').joinpath(name).read_text(encoding='utf-8')


def _hash(text):
    return 'sha256-' + b64encode(sha256(text.encode()).digest()).decode('ascii')


def _once(text, key, replacement):
    if text.count(key) != 1:
        raise ValueError('정산 대조 도구의 구성 파일을 확인하세요.')
    return text.replace(key, replacement)


def _compose(config):
    # The worker is part of the same script hash. The main window only receives
    # aggregate counts and fixed error codes. No archive member becomes script.
    worker = '\n'.join(_asset(name) for name in ('zip.js', 'reconcile.js', 'worker.js'))
    options = json.dumps(config, ensure_ascii=True, separators=(',', ':'), allow_nan=False).replace('<', r'\u003c')
    program = '\n'.join(['"use strict";', 'function analysisWorker(){', worker, '}',
                         'const settings=' + options + ';', _asset('check.js')])
    style = _asset('check.css')
    if '</script' in program.lower() or '</style' in style.lower():
        raise ValueError('정산 대조 도구의 구성을 확인하세요.')
    policy = ("default-src 'none'; base-uri 'none'; form-action 'none'; connect-src 'none'; "
              f"worker-src blob:; style-src '{_hash(style)}'; script-src '{_hash(program)}'")
    page = _once(_asset('check.html'), '@@POLICY@@', policy)
    page = _once(page, '@@STYLE@@', style)
    return _once(page, '@@PROGRAM@@', program).encode('utf-8')


def render(*, csv_digest, archive_digest, scope, policy):
    """Pin both attachments, using only digests obtained by the server itself."""
    if (scope not in ('all', 'page', 'student') or policy not in ('latest', 'best')
            or not all(isinstance(d, str) and re.fullmatch(r'sha256:[0-9a-f]{64}', d)
                       for d in (csv_digest, archive_digest))):
        raise ValueError('정산 대조 기준을 확인하세요.')
    return _compose({'expected': dict(csv=csv_digest, archive=archive_digest, scope=scope, policy=policy)})
