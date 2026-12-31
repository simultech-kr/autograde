"""Read-only verification of the board review and both portal ZIPs, without extracting or running them."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.build_portal_candidate import verify
from scripts.qa_files import _cli_path, _read, _require

EVIDENCE = ROOT / 'docs/testing/assets/seat135'
CANDIDATE = 'f32142dd16f5adda85e3ce437fedf7d8bb0d3752b1331ef3a7a95e7844e743b8'
COMMIT = '119301c96a60c831bffd5b1a61e0fc41cb975c35'


def receipt(folder, *, classroom=False):
    evidence = json.loads(_read(folder / 'verified.json', 65536))
    summary = json.loads(_read(folder / 'summary.json', 65536))
    removed = summary.pop('scratch_removed', None)
    held = summary.pop('retained_empty_directories', 0)
    _require(summary == evidence and evidence['passed'] is True and evidence['production_approved'] is False
             and not evidence.get('busy_scratch') and not list(folder.glob('work-*'))
             and ((removed is True and not held) or (classroom and removed is False and held == 2)),
             '시험 또는 정리 기록을 확인하세요. ' + folder.name)
    return evidence


def check(package):
    target = package / 'candidate'
    verify(target, CANDIDATE)
    build = receipt(package)
    release = json.loads(_read(target / 'portal/release.json', 8192))
    _require(build['candidate_sha256'] == CANDIDATE and release['source_commit'] == build['source_commit'] == COMMIT
             and release['trial'] is True and release['production_approved'] is False,
             '포털 검토판을 확인하세요.')
    for edition in ('standard', 'google'):
        product = release['editions'][edition]
        folder = EVIDENCE / edition
        record = receipt(folder, classroom=True)
        _require(record['edition'] == edition and record['source_commit'] == COMMIT
                 and record['archive_sha256'] == product['zip_sha256'] == build['installers'][edition]
                 and record['server_sha256'] == product['server_sha256']
                 and record['wheel_sha256'] == product['wheel_sha256']
                 and all(record[k] is True for k in ('next_build','local_https','synthetic','start_flow'))
                 and record['google_signin'] is False and record['scores'] == [60,100] and record['previous_best'] == 60
                 and len(record['checks']) == 8 and 'resubmitted 0/0/1' in record['checks'][6],
                 '판별 설치·채점 기록을 확인하세요. ' + edition)
        _require(set(record['images']) == {'assigned-1366.png', 'board-1366.png', 'board-375.png',
                                            'grant-1366.png', 'hint-375.png', 'pending-375.png', 'result-1366.png'},
                 '검증 화면 목록을 확인하세요.')
        for name, pin in record['images'].items():
            _require(Path(name).name == name and sha256(_read(folder / name, 2 << 20)).hexdigest() == pin,
                     '검증 화면을 확인하세요.')
    browser = receipt(EVIDENCE / 'browser')
    _require(all(browser[key] is True for key in (
        'synthetic','real_poll','portal_ide_api','manual_while_paused','presentation_exit','session_closed',
        'focus_outside_first_five','api_failure_recovered','inconsistent_counts_rejected','offline_recovered',
        'stable_refresh_layout')) and browser['views'] == 16 and browser['real_ide'] is False
        and browser['unavailable_fallback'] is False and browser['external_requests'] == 0
        and browser['scores'] == [100,60,0] and browser['roster'] == 2
        and all(browser[k] == 1 for k in ('accepted','submitted','resubmitted','published','unsubmitted')),
        '브라우저와 IDE API 시험 결과를 확인하세요.')
    regression = receipt(EVIDENCE / 'regression')
    _require(regression['unique_tests'] == 790 and len(set(regression['modules'])) == 56
             and all(regression[k] == 0 for k in ('errors','failures','skipped')), '회귀시험 결과를 확인하세요.')
    cleanup = receipt(EVIDENCE / 'cleanup')
    _require(cleanup['source_commit'] == COMMIT and cleanup['temporary_files'] > 0
             and cleanup['logical_bytes'] > 0 and cleanup['restored_test_checks'] == 8,
             '재시험 후 정리 기록을 확인하세요.')
    print('포털 두 판과 합성 수업·현황판·회귀시험 790건·임시 자료 정리 기록이 일치합니다.')


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--package', type=_cli_path, required=True)
    check(parser.parse_args().package)
