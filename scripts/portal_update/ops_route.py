"""Pure routing for the operator-facing launcher. Always stage the pinned .51 input."""


def check_route(version, target, action, has_backup):
    if (type(version) is not int or version not in (50, 51) or type(target) is not int or target != 51
            or action not in ("upgrade-plan", "upgrade", "rollback-plan", "rollback", "recover-upgrade")
            or (action.startswith("rollback") and version != 51)):
        raise ValueError("같은 판의 R10.49.50 → .51 갱신 또는 직전 .50 복귀만 지원합니다.")
    if (action == "rollback" or action == "upgrade" and version == 50) and not has_backup:
        raise ValueError("현재 버전에서 중지 후 받은 최신 --backup과 --backup-sha256이 필요합니다.")


def verify_result(action, result, version, actual):
    """Bind replies to both direction and installed version before displaying success."""
    other = {50: 51, 51: 50}[version]
    expected = {
        "upgrade-plan": {"upgrade-available": 50, "up-to-date": 51},
        "upgrade": {"upgraded": 51, "up-to-date": 51},
        "rollback-plan": {"rollback-available": 51},
        "rollback": {"rolled-back": 50},
        "recover-upgrade": {"previous-restored": version, "switch-completed": other,
                            "no-pending-upgrade": version},
    }
    status = result.get("status")
    if (expected[action].get(status) != actual
            or status in ("upgrade-available", "upgraded") and version != 50
            or status == "up-to-date" and version != 51):
        raise ValueError("전환 결과와 현재 설치가 다릅니다. upgrade-plan으로 다시 확인하세요.")
    target = 51
    if action.startswith("rollback"):
        target = 50
    elif action == "recover-upgrade":
        target = actual if status == "no-pending-upgrade" else other
    result.update(installed_version=f"R10.49.{actual}", requested_version=f"R10.49.{target}")
    steps = result.setdefault("next_steps", [])
    if status in ("upgraded", "rolled-back", "previous-restored", "switch-completed"):
        steps.append("수업을 열기 전에 현재 판으로 새 백업과 복원 연습을 마치고 제출 이력과 점수를 대조하세요.")
    if actual == 50:
        steps.append("R10.49.50에서는 수업 보관·삭제 이후 백업 상태가 최신인지 관리자가 직접 확인하세요.")
