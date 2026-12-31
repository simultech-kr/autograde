"""A delayed exchange from another seat must not displace a working login."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
import sqlite3
from threading import Barrier

import pytest

from autograde.platform_service import PlatformAPIError, StudentPlatformService
from test_platform_service import COURSE, activation_entry, platform, register_assignment, sign_in  # noqa: F401


def approved(service, student=101):
    device = service.create_device_authorization({"device_name": "Lab workstation"})
    service.approve_user_code(user_code=device["user_code"], github_user_id=student)
    return {"device_code": device["device_code"]}


def assert_usable(service, tokens):
    assert service.get_me(tokens["access_token"])["github"]["id"] == 101
    rotated = service.refresh_tokens({"refresh_token": tokens["refresh_token"]})
    assert service.get_me(rotated["access_token"])["github"]["id"] == 101


@pytest.mark.parametrize("first", [0, 1], ids=["earlier-approval", "later-approval"])
def test_first_exchange_wins_and_preserves_acceptances_and_unused_claim(platform, first):
    state, service, clock, _, student = platform
    register_assignment(state, student)
    service.set_student_password(student_key=student.student_key, password="482731")
    credential = state.get_student_password_credential(
        student_key=student.student_key, course_key=COURSE
    )
    _, original = sign_in(service)
    seats = []
    acceptances = []
    for version in ("0.1.0", "0.5.46"):
        clock.value += timedelta(seconds=1)
        _, claim = service.create_authenticated_assignment_claim(credential, "asn_lab01")
        device = service.create_device_authorization(
            {"device_name": "Lab", "client": "vscode-extension", "extension_version": version}
        )
        code = {"device_code": device["device_code"]}
        seats.append(code)
        accepted = service.redeem_assignment_claim({"claim_code": claim, **code})
        acceptances.append(accepted["acceptance_id"])

    # An unused code and an as-yet unapproved workstation can be used later.
    _, unused = service.create_authenticated_assignment_claim(credential, "asn_lab01")
    pending = service.create_device_authorization({"device_name": "Next seat"})
    assert service.get_me(original["access_token"])["github"]["id"] == 101
    winner = service.exchange_device_authorization(seats[first])
    with pytest.raises(PlatformAPIError) as stale:
        service.exchange_device_authorization(seats[1 - first])
    assert stale.value.code == "access_denied"
    with pytest.raises(PlatformAPIError) as previous:
        service.get_me(original["access_token"])
    assert previous.value.code == "invalid_token"
    for key in acceptances:
        assert state.get_assignment_acceptance(key, course_key=COURSE).student_id == student.id
    next_code = {"device_code": pending["device_code"]}
    service.redeem_assignment_claim({"claim_code": unused, **next_code})
    assert_usable(service, winner)
    assert_usable(service, service.exchange_device_authorization(next_code))


def test_concurrent_exchanges_of_distinct_approvals_at_same_time(platform, monkeypatch):
    state, service, _, _, student = platform
    activation = service.issue_student_activation(student_key=student.student_key)
    device = service.create_device_authorization({"device_name": "Activation code login"})
    _, form, cookies = activation_entry(service, device["user_code"])
    service.approve_activation({**form, "activation_code": activation["activation_code"]}, cookies)
    seats = [{"device_code": device["device_code"]}, approved(service)]
    consume = state.consume_device_authorization
    ready = Barrier(2, timeout=10)

    def race(**kwargs):
        # Both service calls have observed APPROVED before either enters SQLite.
        ready.wait()
        return consume(**kwargs)

    monkeypatch.setattr(state, "consume_device_authorization", race)

    def exchange(code):
        try:
            return service.exchange_device_authorization(code)
        except PlatformAPIError as error:
            assert error.code == "invalid_grant"
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(exchange, seats))
    winner, = [result for result in outcomes if result is not None]
    assert_usable(service, winner)
    assert service.list_student_sessions(student_key=student.student_key)["count"] == 1


def test_other_enrollments_keep_their_approvals(platform):
    state, service, clock, _, student = platform
    other = state.upsert_student(
        student_key="20260002", auth_subject="github:202", github_user_id=202,
        github_login="student-two", at=clock.now(),
    )
    state.upsert_enrollment(student_id=other.id, course_key=COURSE, at=clock.now())
    second_course = StudentPlatformService(
        state=state, course_key="cse101-section-b", server_secret=b"s" * 32,
        public_base_url=service.public_base_url, now=clock.now,
    )
    state.upsert_enrollment(student_id=student.id, course_key=second_course.course_key, at=clock.now())
    peer = approved(service, student=202)
    elsewhere = approved(second_course)
    winner = service.exchange_device_authorization(approved(service))
    peer_tokens = service.exchange_device_authorization(peer)
    assert service.get_me(peer_tokens["access_token"])["github"]["id"] == 202
    assert_usable(second_course, second_course.exchange_device_authorization(elsewhere))
    assert_usable(service, winner)


def test_issuance_failure_keeps_active_tokens_and_both_approvals(platform):
    _, service, _, _, _ = platform
    _, original = sign_in(service)
    seats = [approved(service), approved(service)]
    policy = service.policy
    service.policy = replace(policy, max_daily_session_issuances=1)
    for code in seats:
        with pytest.raises(PlatformAPIError) as failure:
            service.exchange_device_authorization(code)
        assert failure.value.code == "session_limit_exceeded"
    assert_usable(service, original)
    service.policy = policy
    assert_usable(service, service.exchange_device_authorization(seats[0]))


def test_failed_denial_rolls_back_issuance_and_can_retry(platform):
    state, service, _, _, student = platform
    _, original = sign_in(service)
    first, second = approved(service), approved(service)
    with sqlite3.connect(state.database) as db:
        db.execute("""
            CREATE TRIGGER fail_turnover AFTER UPDATE OF state ON device_authorizations
            WHEN NEW.state = 'denied'
            BEGIN SELECT RAISE(ABORT, 'simulated write failure'); END
        """)
    with pytest.raises(sqlite3.IntegrityError, match="simulated write failure"):
        service.exchange_device_authorization(first)
    assert_usable(service, original)
    assert service.list_student_sessions(student_key=student.student_key)["count"] == 1
    with sqlite3.connect(state.database) as db:
        assert db.execute("SELECT issuances FROM platform_session_issuance_counters").fetchone() == (1,)
        assert db.execute(
            "SELECT COUNT(*) FROM device_authorizations WHERE state = 'approved'"
        ).fetchone() == (2,)
        db.execute("DROP TRIGGER fail_turnover")
    assert_usable(service, service.exchange_device_authorization(second))
