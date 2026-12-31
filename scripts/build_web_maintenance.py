"""Assemble the classroom maintenance packages without modifying either installer.

The field CLI is assembled here, never on a customer machine. Only adapt the
reviewed schema-28 program at its three policy registration sites. The staging,
release switch, snapshot checks and crash recovery remain the issued code.
"""
from hashlib import sha256
from pathlib import Path

from scripts.classroom_maintenance import checked, read_file
from scripts.classroom_update_legacy import checked_source
from scripts import classroom_publication_policy, classroom_performance_upgrade
from scripts.classroom_performance_policy import PERFORMANCE
from scripts import classroom_bicycle_policy, classroom_coaching_policy, classroom_semester_policy, classroom_web_policy

ROOT = Path(__file__).resolve().parents[1]
BASE = "8fc45dd8ef8462824fe75b50476697f808becf39be4430d405a57dc6a6ed9caf"
POLICIES = {31: classroom_web_policy, 32: classroom_coaching_policy, 36: classroom_bicycle_policy,
            37: classroom_semester_policy, 38: classroom_publication_policy, 39: classroom_performance_upgrade}


def replace_once(text, before, after):
    if text.count(before) != 1:
        raise ValueError("갱신 도구의 기준 버전이 달라졌습니다.")
    return text.replace(before, after)


def build_release(text, *, target=31):
    if target in (36, 37, 38, 39):
        starts = (38,) if target == 39 else tuple(range(32, target))
        # Each permitted source has distinct installed files and a distinct
        # wheel. Register the same transitions in the schema and backup guards.
        text = replace_once(text, "_server as _wheel_payload, check_compatibility,\n)",
                            "_server as _wheel_payload,\n)\nfrom upgrade_web import transition, check_compatibility")
        return replace_once(text, "_SCHEMA_28_STEPS = {", f"""_SCHEMA_28_STEPS = {{
    **{{transition(v): (f'R10.49.{{v}} → R10.49.{target}', f'R10.49.{{v}} 기동과 스키마 28 확인')
       for v in {starts!r}}},""")
    previous = target - 1
    text = replace_once(text, "_server as _wheel_payload, check_compatibility,\n)",
                        "_server as _wheel_payload,\n)\nfrom upgrade_web import TRANSITION, check_compatibility")
    text = replace_once(text, "_SCHEMA_28_STEPS = {", f"""_SCHEMA_28_STEPS = {{
    TRANSITION: ('R10.49.{previous} → R10.49.{target}', 'R10.49.{previous} 기동과 스키마 28 확인'),""")
    # .31 only changed web assets. .32 changes the Python wheel, too. Keep
    # the deployer's distinct-server digest check for that transition.
    if target == 32:
        return text
    return replace_once(text, "same_server = transition in (_SEAT_TRANSITION,",
                        "same_server = transition in (TRANSITION, _SEAT_TRANSITION,")


def build_launcher(text, pins, *, target=31):
    previous = target - 1
    policy = POLICIES[target]
    catalog = {31: "PRACTICE", 32: "COACHING", 36: "BICYCLE", 37: "SEMESTER", 38: "PUBLICATION",
               39: "PERFORMANCE"}[target]
    packages = PERFORMANCE if target == 39 else getattr(policy, catalog)
    hint = ("학생 실습에서 출력 차이 강조와 제출 재확인을 점검하세요." if target == 31 else
            "제출·채점 현황에서 실패 원인별 조회를 확인하고 학생 편집기에서 파일 저장을 점검하세요.")
    supported = f"R10.49.{previous} 또는 R10.49.{target}"
    allowed = (previous, target)
    prerequisite = f"먼저 같은 판의 R10.49.{previous}을 설치하고 기동을 확인하세요."
    if target == 36:
        supported = "R10.49.32부터 R10.49.36까지의"
        allowed = (32, 33, 34, 35, 36)
        prerequisite = "R10.49.32~35에서 같은 판의 R10.49.36으로만 갱신할 수 있습니다."
        hint = "학생의 임시 저장본과 재제출 기록, 교수자의 업로드와 채점 작업 사본 점검을 확인하세요."
    elif target == 37:
        supported = "R10.49.32부터 R10.49.37까지의"
        allowed = tuple(range(32, 38))
        prerequisite = "R10.49.32~36에서 같은 판의 R10.49.37로만 갱신할 수 있습니다."
        hint = "기존 제출·점수와 성적표 공개 항목을 대조하세요. 열려 있던 공개 화면은 새로 열어 다시 검토하세요."
    elif target == 38:
        supported = "R10.49.32부터 R10.49.38까지의"
        allowed = tuple(range(32, 39))
        prerequisite = "R10.49.32~37에서 같은 판의 R10.49.38로만 갱신할 수 있습니다."
        hint = "성적표의 기존 공개 항목과 실습 점수를 대조하고 새 백업으로 복원 연습을 진행하세요."
    elif target == 39:
        prerequisite = "먼저 같은 판의 R10.49.38을 설치하고 수업과 백업을 확인하세요."
        hint = "기존 과제로 재제출한 뒤 이번 점수와 이전 최고점, 성적표 공개 내역, 백업 복원을 대조하세요."
    # Replace the historical catalog with the current, same-edition pair.
    text = replace_once(text, text[text.index('PRIOR = {'):text.index('def read_file(')],
                        f"{catalog} = {packages!r}\nMANIFESTS = {policy.RELEASES!r}\nTOOLS = {pins!r}\n\n\n")
    text = replace_once(text, "R10.49.25, .26, .27, .28, .29, .30", supported)
    text = replace_once(text, text[text.index('def target_version('):text.index('def stage(')], f'''def target_version(data, edition):
    if sha256(data).hexdigest() != {catalog}.get(edition):
        raise ValueError('같은 갱신 ZIP 안에 있는 동일한 판의 서버 압축 파일을 확인하세요.')
    return {target}


def check_route(version, target, action, has_backup):
    if action == 'rollback-plan':
        raise ValueError('이전 버전 복귀 불가 · 중단 기록이 남은 경우에만 recover-upgrade를 사용하세요.')
    if version not in {allowed!r} or target != {target}:
        raise ValueError('{prerequisite}')
    if action == 'upgrade' and version != target and not has_backup:
        raise ValueError('중지 후 받은 최신 백업의 --backup과 --backup-sha256이 필요합니다.')


''')
    text = replace_once(text, "if target != 30:", f"if target != {target}:")
    text = replace_once(text, "R10.49.30용 도구", f"R10.49.{target}용 도구")
    text = replace_once(text, "            extra = ['--backup', args.backup.absolute(),",
                        """            backup = args.backup.absolute()
            if backup.is_relative_to(root) or backup.resolve(strict=True) != backup or not backup.is_file():
                raise ValueError('설치 폴더 밖에 저장한 백업 파일의 실제 경로를 확인하세요.')
            extra = ['--backup', backup,""")
    text = replace_once(text, "            print(json.dumps(reply, ensure_ascii=False))", """            result = reply['result']
            actual_edition, actual = installed(root, 'upgrade-plan')
            if actual_edition != edition or (result.get('status') in ('upgraded', 'up-to-date') and actual != target):
                raise ValueError('전환 결과와 현재 설치가 다릅니다. upgrade-plan을 다시 실행하세요.')
            result.update(installed_version=f'R10.49.{actual}', requested_version=f'R10.49.{target}')
            if result.get('status') == 'upgraded':
                result['next_steps'].append('@verification_hint@')
            print(json.dumps(reply, ensure_ascii=False))""".replace("@verification_hint@", hint))
    if target in (36, 37, 38, 39):
        if target in (37, 38, 39):
            text = replace_once(text, "            if result.get('status') == 'upgraded':", """            if result.get('status') in ('upgrade-available', 'upgraded', 'up-to-date'):
                result.setdefault('next_steps', []).append('자동으로 Nginx 설정을 바꾸지 않습니다. proxy-review.py로 성적표 엑셀 경로를 확인하세요.')
            if result.get('status') == 'upgraded':""")
        if target == 39:
            return text
        text = replace_once(text, "            print(json.dumps(reply, ensure_ascii=False))", """            if result.get('status') in ('upgrade-available', 'upgraded'):
                if version in (32, 33):
                    result['next_steps'].append('기존 Nginx 설정 유지 · 수업 재개 전 portal_faculty 영역과 교수자 업로드 경로 대조')
                if version == 32:
                    result['next_steps'].append('첫 기동 시 Python 임시 저장소 생성 · 학생의 저장과 복원 확인')
            print(json.dumps(reply, ensure_ascii=False))""")
    return text


def assets(*, target=31):
    if target not in POLICIES:
        raise ValueError("지원하는 웹 갱신 대상 버전을 확인하세요.")
    original = checked(ROOT / "scripts/classroom_maintenance.py", BASE)
    release = checked_source(ROOT / "scripts/deploy/upgrade_release.py",
                             "5cfdf36cea86de4412c2795166ebabac0fd3e9eef58ea33a850f430fd6efcb4d")
    programs = {
        "upgrade_compatibility.py": checked(ROOT / "scripts/deploy/upgrade_compatibility.py",
                                           "f4b1298ec568fc084ca83e695bd240cfa6ead55a241f522762d9200b46e13938"),
        "upgrade_release.py": build_release(release.decode(), target=target).encode(),
        "upgrade_web.py": (classroom_publication_policy.program() if target == 38 else
                           read_file(Path(POLICIES[target].__file__))),
    }
    if target in (37, 38, 39):
        programs['upgrade_tree.py'] = checked(Path(classroom_bicycle_policy.__file__),
            "fbfade14b6e9f3f66e7f693a5c6312cb2984bfe18c6f7f871d96d00e1294eec0")
    pins = {name: sha256(data).hexdigest() for name, data in programs.items()}
    files = {"maintain.py": build_launcher(original.decode(), pins, target=target).encode()}
    files.update({"scripts/deploy/" + name: data for name, data in programs.items()})
    for name, raw in files.items():
        compile(raw, name, "exec")
    return files
