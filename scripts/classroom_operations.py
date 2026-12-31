"""Offline operator pages for classroom upgrades and verified installation reports."""
from __future__ import annotations

from base64 import b64encode
from html import unescape
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
from zipfile import ZipFile

from scripts import build_school_intake as desk
from scripts import build_cohort_intake as prior
from scripts import build_receipt_comparison as receipt
from scripts.build_classroom_comparison import ADDED, BULK_INDEX, CHANGED, RELEASE, SERVERS
from scripts.institution_packages import digest, require
from scripts.prepare_offline_classroom import Stop

TOOL = '65e14325126cd3a081c316bb3c2a85335a11757b42eb0dac8c7b4f56d0c14793'
INDEX = 'fb92d79d5a39e4b9472f965c9b0b468faf3864b580731f9b734771ff3a01e775'
SOURCES = '8da5d6e73dbaf1380745ee99682e560a8694ab4ac5e833dc06a61102389f5556'
RECEIPT_TOOL = 'e9032b8737eb37eab29cdcf4023c6bbfaf0d0a4d83b7f49e7b0f9077a5d20d9d'
RECEIPT_INDEX = '1036a5ef5809ba3e01f33b878e176a2ce65589aec2c81800ae5d48c64cdb3192'
RECEIPT_SOURCES = 'f875f75a214533a3c9ab63cb33a49ced77cceed410721bd9e4be80f88a682f39'
TEMPLATE = Path(__file__).with_name('classroom_operations.html')
EXTRA = (('recovery', '학생에게 안내할 제출 복구 방법', '학생 제출 복구'),
         ('install', '처음 설치하는 경우', '처음 설치'),
         ('verify', '설치 파일이 원본과 같은지 확인하기', '설치 결과 확인'))


def guide(markdown, *, target=27):
    # Pandoc is used only on the release desk. Do not render server or school input.
    generated = subprocess.run(
        ['pandoc', '-f', 'gfm-raw_html', '-t', 'html5', '--wrap=none', '--syntax-highlighting=none'],
        input=markdown, capture_output=True, check=True, timeout=30).stdout.decode()
    commands = re.findall(r'^```bash\n(.+?)\n```', markdown.decode(), flags=re.M | re.S)
    blocks = re.findall(r'<pre class="bash"><code>(.*?)</code></pre>', generated, flags=re.S)
    require(target in (27, 28) and len(commands) == (10 if target == 28 else 9)
            and [unescape(block) for block in blocks] == commands,
            "운영 안내와 복사용 명령의 줄바꿈을 대조하세요.")
    sections = re.split(r'<h2 id="[^"]+">[1-4]\. ([^<]+)</h2>', generated)
    require(len(sections) == 9, "운영 절차 네 단계를 확인하세요.")
    body = [sections[0]]
    links = []
    if target == 28:
        parts = re.split(r'<h2 id="[^"]+">([^<]+)</h2>', sections[-1])
        require(parts[1::2] == [row[1] for row in EXTRA] and 'server/standard.tar.gz' in commands[-1],
                '제출 복구와 신규 설치, 설치 대조 안내를 확인하세요.')
        sections[-1] = parts[0]
        links = [f'<a href="#{key}">{label}</a>' for key, _, label in EXTRA]
    for i in range(1, 5):
        title, text = sections[i * 2 - 1:i * 2 + 1]
        body.append(f'<section id="step{i}"><h2><span>0{i}</span>{title}</h2>{text}</section>')
    if target == 28:
        for (key, title, _), text in zip(EXTRA, parts[2::2], strict=True):
            if key == 'verify':
                text += '<a href="CHECK.html">설치판 선택과 결과 대조 →</a>'
            body.append(f'<section id="{key}"><h2>{title}</h2>{text}</section>')
    page = TEMPLATE.read_text(encoding='utf-8').replace('@@STEPS@@', ''.join(body))
    page = page.replace('@@EXTRA_NAV@@', ''.join(links))
    page = page.replace('@@INSTALL_LABEL@@', ",'일반형 신규 설치 안내 열기'" if links else '')
    for tag in ('style', 'script'):
        content, = re.findall(f'<{tag}>(.*?)</{tag}>', page, flags=re.S)
        pin = b64encode(bytes.fromhex(digest(content.encode()))).decode()
        page = page.replace('@@' + tag.upper() + '@@', 'sha256-' + pin)
    require('@@' not in page, "운영 화면을 확인하세요.")
    return page.encode()


def collect(inspection, sources, markdown, *, target=27):
    require(target in (27, 28), '지원하는 설치판을 선택하세요.')
    if target == 28:
        tool_pin, index_pin, sources_pin = RECEIPT_TOOL, RECEIPT_INDEX, RECEIPT_SOURCES
        release, servers = receipt.RELEASE, receipt.SERVERS
        parent, parent_pin = receipt.PREVIOUS_RELEASE, receipt.PREVIOUS_INDEX
        message = ('학생 포털과 갱신 도구, 설명서와 시험 파일이 변경됐습니다. 서버 Python 모듈은 같습니다.',
                   '변경된 파일 7개의 지문과 제출 복구 동작, 기관별 배포 범위를 확인하세요.')
    else:
        tool_pin, index_pin, sources_pin = TOOL, INDEX, SOURCES
        release, servers = RELEASE, SERVERS
        parent, parent_pin = prior.BULK_VERSION, BULK_INDEX
        message = ('R10.49.25에서 서버 패키지 파일 15개를 수정하고 2개를 추가했습니다.',
                   '과제 배점과 공개 정책을 확인하고 설치 범위와 배포 조건을 검토하세요.')
    try:
        pyz = desk.local(inspection / desk.TOOL, 2 << 20)
        raw = desk.local(inspection / prior.INDEX, 128 << 10)
        proof = desk.local(sources, 64 << 10)
    except (OSError, Stop) as e:
        raise ValueError(f'{release} 검사 원본과 기록을 확인하세요. 이전 판 자료는 재사용할 수 없습니다.') from e
    require(digest(pyz) == tool_pin, f'{release} 검사 도구를 확인하세요. 다른 설치판의 도구를 재사용할 수 없습니다.')
    with ZipFile(BytesIO(pyz)) as archive:
        require(digest(raw) == index_pin and archive.read(prior.INDEX) == raw,
                '검토 목록과 검사 도구가 다릅니다.')
    require(digest(proof) == sources_pin, '실습 환경 고지와 원문 대조 기록을 확인하세요.')
    index = json.loads(raw)
    require(index['schema'] == 'autograde.review-targets.v1' and index['release'] == release
            and index['kits'] == servers and index['target_list_source'] == dict(release=parent, sha256=parent_pin)
            and all(index[k] is False for k in ('signed', 'license_review_complete', 'production_approved')),
            '서버 변경 범위와 검토 목록을 대조하세요.')
    if target == 28:
        origin = json.loads(proof)
        require(origin['release'] == release and origin['server_sha256'] == servers
                and origin['source_review_sha256'] == SOURCES
                and origin['production_approved'] is False and origin['license_review_complete'] is False
                and not index['changed_server_modules'] and set(index['changed_source_files']) == receipt.CHANGED,
                '실습 자료와 제출 복구 서버의 원본을 대조하세요.')
    else:
        require(set(index['changed_server_modules']) == CHANGED | ADDED, '서버 변경 범위를 대조하세요.')
    try:
        cases = desk.stage_reports(inspection, pyz, pin=tool_pin, release=release,
                                   portal_name='result.json', review_digest=index_pin)
    except (Stop, OSError, KeyError, TypeError) as e:
        raise ValueError(f'{release} Mac과 Ubuntu의 두 설치판 시험 기록을 확인하세요.') from e
    notes = {**prior.NOTES, 'school-autograde': message}
    context = dict(tool=tool_pin, release=release, cases=cases, report_sha256=index_pin,
                   rows=prior.pending_rows(index, cases, notes), signed=False,
                   production_approved=False, license_review_complete=False)
    page = {**prior.PAGE, 'RELEASE': release,
            'FILES': '<a href="review-targets.json">검토 대상 원본</a><a href="browser-sources.json">실습 환경 출처</a>',
            'FOOTER': f'{parent}의 미검토 목록을 이번 판과 대조했습니다. '
                      '파일 일치와 사용권 승인은 별도입니다. <a href="START.html">갱신 안내로</a>'}
    return {desk.TOOL: pyz, prior.INDEX: raw, 'browser-sources.json': proof,
            'comparison.json': desk.encode(context), 'CHECK.html': desk.render(context, page=page, maintenance=True),
            'START.html': guide(markdown, target=target)}
