"""Exercise the installed .58 server without opening any listening sockets."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import json
import sys

from autograde import instructor_browser, operations_live_browser, operations_live_view
from autograde import operations_web, student_browser, student_portal_view
from autograde.operations import OperationsService
from autograde.platform_service import PlatformAPIError
from autograde.platform_state import PlatformStateStore
from autograde.settings import AppPaths


def check():
    base = Path(sys.prefix).resolve()
    for module in (operations_live_browser, operations_live_view, instructor_browser,
                   operations_web, student_browser, student_portal_view):
        installed = Path(module.__file__).resolve()
        assert installed.is_relative_to(base)
        assert installed.read_bytes() == (base.parent / "source/src/autograde" / installed.name).read_bytes()
    path = "/instructor/operations/status"
    assert path in instructor_browser.OPERATIONS_SCRIPT and path not in instructor_browser.SCRIPT
    with TemporaryDirectory() as scratch:
        store = AppPaths.from_value(Path(scratch)).ensure()
        PlatformStateStore(store.database)
        web = SimpleNamespace(principal=SimpleNamespace(role="instructor"),
                              operations=OperationsService(store, workers=[], runtime_configured=False))
        try:
            operations_web.request(web, "GET", path, {}, {})
        except PlatformAPIError as exc:
            teacher_status = exc.status
            assert teacher_status == 403
        else:
            raise AssertionError("Faculty must not see the administrator board")
        web.principal.role = "admin"
        response = operations_web.request(web, "GET", path, {}, {"scope": "synthetic", "csrf": "unused-secret"})
        assert response.status == 200 and "unused-secret" not in response.body
        packet = json.loads(response.body)
        assert packet["schema"] == "autograde-operations-board-v1" and packet["scope"] == "synthetic"
        metrics = packet["overview"]["metrics"]
        assert len(metrics) == 6 and metrics[0][1] == metrics[2][1] == "0건"
        assert packet["inventory"]["seats"] == [] and packet["readiness"]["state"] == "not_checked"
    tasks = ("assignments", "materials", "results")
    for key in tasks:
        nav = student_portal_view.navigation("lab58", key, materials=True, provider="password")
        assert nav.count('<nav ') == 2
        assert nav.index(">실습 과제<") < nav.index(">학습 자료<") < nav.index(">내 점수<")
        assert f'href="/courses/lab58/{key}" aria-current="page"' in nav
    anonymous_links = "/student/account#" in student_portal_view.navigation("lab58", "results", materials=True)
    assert not anonymous_links
    return dict(teacher=teacher_status, administrator=response.status, aggregate_metrics=len(metrics),
                subscriber_scope=packet["scope"] == "synthetic", student_tabs=len(tasks),
                anonymous_links=anonymous_links)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
