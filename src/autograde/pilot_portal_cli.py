"""Run the pilot or institution portal with separate web and Extension listeners."""
from __future__ import annotations

import argparse
from contextlib import ExitStack
from importlib import import_module
from importlib.metadata import version
import json
import signal
import threading
import time
from urllib.parse import urlsplit

from .pilot_config import (
    GoogleConfigError, InstitutionConfigError, load_pilot_config, NextResultsPolicy, PilotConfigError,
)
from .pilot_roster import initialize_student_roster, initialize_web_roster, RosterBootstrapError
from .platform_auth import create_or_load_auth_secret, create_or_load_instructor_token
from .platform_bundle_worker import BundleSubmissionProcessor, BundleSubmissionWorker
from .platform_cli import _bundle_store, _exclusive_course_service_lock, _validate_bundle_assignment, _grader_instance_label
from .platform_events import emit_operator_event
from .platform_grader import PilotLocalGrader, ContainerGrader, PILOT_LOCAL_RUNNER
from .fixed_stdio_grader import PortalContainerGrader
from .grading_slots import portal_grading_slots
from .platform_runner_image import RunnerImageAvailabilityChecker, RunnerImageAvailabilityError
from .platform_readiness import PortalReadiness
from .platform_http import DEFAULT_MAX_CONCURRENT_REQUESTS, create_server
from .platform_portal import COURSES, CourseAPI, CoursePortal
from .platform_service import StudentPlatformService
from .platform_state import PlatformStateStore
from .settings import AppPaths
from .workspace import WorkspaceBuilder
from .course_admin import CourseAdminService, EnrollmentAdminService
from .course_runtime import CourseRuntimeRegistry, SharedCourseWorker


class InstructorDependenciesUnavailable(ValueError):
    """Only static package names and repair instructions may reach launcher logs."""

    def __init__(self, packages):
        self.packages = tuple(packages)
        super().__init__(
            f"교수자 웹에 필요한 패키지가 없거나 호환되지 않습니다 ({', '.join(self.packages)}). "
            "서버 실행에 사용하는 가상환경을 활성화하고 pyproject.toml이 있는 Autograde 폴더에서 "
            "`python -m pip install -e .` 실행 후 `python -m pip check`로 확인하고 서버를 다시 시작하세요. "
            "휠 배포 환경에서는 승인된 서버 휠과 의존성을 같은 가상환경에 다시 설치하세요."
        )


def _check_instructor_dependencies():
    """Exercise the lazy login, Excel and bounded upload dependencies before binding."""
    from .instructor_upload import parse_instructor_upload

    unavailable = []
    failures = (ImportError, OSError, AttributeError, RuntimeError, TypeError, ValueError)
    for module, symbols in (
        ("cryptography.fernet", ("Fernet", "InvalidToken")),
        ("defusedxml.ElementTree", ("iterparse",)),
        ("openpyxl", ("Workbook", "load_workbook")),
        ("openpyxl.styles", ("Font", "PatternFill")),
        ("openpyxl.utils.cell", ("coordinate_to_tuple", "get_column_letter")),
    ):
        package = module.partition(".")[0]
        if package in unavailable:
            continue
        try:
            imported = import_module(module)
            if not all(callable(getattr(imported, name, None)) for name in symbols):
                unavailable.append(package)
        except failures:
            unavailable.append(package)

    # Older versions import successfully but cannot enforce our header limits.
    # Use the production parser with one synthetic byte, without touching disk.
    try:
        result = parse_instructor_upload(
            "multipart/form-data; boundary=probe",
            b'--probe\r\nContent-Disposition: form-data; name="file"; filename="probe"\r\n\r\nx\r\n--probe--\r\n',
            file_limit=1,
        )
        if result != {"file": b"x"}:
            unavailable.append("python-multipart")
    except failures:
        unavailable.append("python-multipart")
    if unavailable:
        raise InstructorDependenciesUnavailable(unavailable)


class HTTPDependenciesUnavailable(ValueError):
    def __init__(self):
        super().__init__(
            "선택한 uvicorn-asgi 서버 구성 요소가 없거나 버전이 다릅니다. "
            "서버 가상환경에서 `python -m pip install -e '.[server]'` 후 "
            "`python -m pip check`를 실행하세요. 휠 설치 시 동일 버전의 server 추가 패키지를 포함하세요."
        )


def _asgi_factory():
    # The listener uses Uvicorn's h11 protocol hooks for controlled admission
    # and shutdown. Do not silently load an untested protocol implementation.
    try:
        if version("uvicorn") != "0.54.0" or version("h11") != "0.16.0":
            raise HTTPDependenciesUnavailable()
        import_module("autograde.platform_asgi")
        return import_module("autograde.asgi_server").create_asgi_server
    except (ImportError, OSError, AttributeError, RuntimeError, TypeError) as exc:
        raise HTTPDependenciesUnavailable() from exc


def _validate_mode(values, *, isolated):
    if values["external_access_mode"] != "disabled":
        raise ValueError("portal requires loopback listeners behind HTTPS or local HTTP")
    if isolated:
        if values["grading_runtime"] not in {"docker", "podman"}:
            raise ValueError("isolated mode forbids pilot-local grading")
        if any(urlsplit(values.get(key, "")).scheme != "https"
               for key in ("public_base_url", "web_public_base_url")):
            raise ValueError("isolated mode requires HTTPS for both public origins")
        if values.get("instructor_assignment_web_enabled") and not values.get("instructor_runner_image"):
            raise ValueError("isolated instructor authoring requires instructor_runner_image")
    elif values["grading_runtime"] != "pilot-local":
        raise ValueError("container portal requires explicit --isolated staging mode")
    transport = values.get("http_server", "builtin-pilot")
    factory = create_server
    if transport == "uvicorn-asgi":
        if not isolated or values.get("listen") not in {"127.0.0.1", "localhost"}:
            raise ValueError("uvicorn-asgi requires --isolated and a loopback listener")
        factory = _asgi_factory()
    elif transport != "builtin-pilot":
        raise ValueError("Unknown HTTP server")
    if values.get("instructor_assignment_web_enabled"):
        _check_instructor_dependencies()
    return factory


def _course_grader(values, paths, state, course, *, isolated):
    references = state.bundle_runner_images_in_use(course_key=course)
    if not isolated:
        if any(reference != PILOT_LOCAL_RUNNER for reference in references):
            raise ValueError("pilot portal cannot execute container receipts")
        return PilotLocalGrader()
    # Inspect exact local digests; never pull or fall back to host execution.
    RunnerImageAvailabilityChecker(runtime=values["grading_runtime"]).check_many(references)
    return PortalContainerGrader(runtime=values["grading_runtime"],
                           instance_label=_grader_instance_label(paths, course))


def _create_course_runtime(values, paths, state, course, *, isolated, secret,
                           instructor, bundles, notify, password_slots, identities=None):
    """Do not retain a lifecycle lock when a failed activation is retried."""
    with ExitStack() as resources:
        resources.enter_context(_exclusive_course_service_lock(paths, course))
        for assignment in state.list_operator_bundle_assignments(course_key=course, ready_only=True):
            _validate_bundle_assignment(paths, assignment, store=bundles)
        grader = _course_grader(values, paths, state, course, isolated=isolated)
        resources.callback(grader.close)
        if isolated:
            grader.reconcile_orphans()
        processor = BundleSubmissionProcessor(state=state, course_key=course,
            workspace_builder=WorkspaceBuilder(paths.workspaces), grader=grader,
            discard_completed_workspaces=isolated)
        service = StudentPlatformService(state=state, server_secret=secret, course_key=course,
            public_base_url=values["public_base_url"], bundle_store=bundles,
            notify_bundle_submission=notify, instructor_token=instructor,
            learning_runtime_socket=values.get("learning_runtime_socket"),
            instructor_authorizer=identities.authorize_course if identities else None)
        service._password_verification_slots = password_slots
        return service, processor, grader, resources.pop_all()


def _drain_workers(workers, graders, *, use_asgi=False):
    # Validation and grading share one shutdown budget, including when one
    # queue is stuck. Signal both before blocking on either one.
    deadline = time.monotonic() + 30
    for worker in workers:
        worker.stop(timeout=0)
    waiting = [worker for worker in workers
               if not worker.stop(timeout=max(0, deadline - time.monotonic()))]
    if waiting:
        if use_asgi:
            emit_operator_event("portal_drain_grader_cleanup", component="portal", level="warning")
        for grader in graders:
            grader.close()
        for worker in waiting:
            if not worker.stop(timeout=max(0, deadline + 5 - time.monotonic())):
                raise RuntimeError("A grading worker failed to shut down")


def _open_instructor_rubrics(values, paths, state, secret, bundles, identities, module_checks):
    """Use the same optional catalog, evidence and readiness checks in TLS rehearsals."""
    if not values.get("instructor_rubric_web_enabled", False):
        return None
    from .rubric_catalog import open_web_catalog
    from .instructor_assignment_catalog import InstructorAssignmentCatalog
    from .rubric_assessment import SubmissionEvidenceSource
    rubrics = open_web_catalog(paths, InstructorAssignmentCatalog(state), secret,
        evidence_source=SubmissionEvidenceSource(state, bundles) if identities else None)
    module_checks['rubric_catalog'] = rubrics.store.check_available
    if rubrics.assessments:
        module_checks['rubric_assessment'] = rubrics.assessments.check_available
    return rubrics


def run(config, *, isolated=False):
    values = config.values
    server_factory = _validate_mode(values, isolated=isolated)
    transport = values.get("http_server", "builtin-pilot")
    use_asgi = transport == "uvicorn-asgi"
    admin_enabled = values.get("instructor_assignment_web_enabled", False)
    if not {"web_port", "web_public_base_url"} <= values.keys():
        raise ValueError("portal requires web_port and web_public_base_url in CSV")
    from .google_auth_web import configured_provider
    from .institution_plugins import InstitutionPlugins, check_installation
    check_installation(config)
    google_provider = configured_provider(config)
    paths = AppPaths.from_value(values["data_root"]).ensure()
    state = PlatformStateStore(paths.database, initialize=False)
    state.migrate(seed_pilot_courses=values.get("seed_pilot_courses", True))
    courses = CourseAdminService(state)
    secret = create_or_load_auth_secret(paths.platform_auth_secret)
    instructor = create_or_load_instructor_token(paths.platform_instructor_token)
    identities = None
    if values.get('instructor_auth_mode', 'shared') == 'personal':
        from .instructor_identity import InstructorIdentityStore
        import sqlite3
        identities = InstructorIdentityStore(paths.root / 'instructor-identities.sqlite3', browser_auth=True)
        try:
            identities.check_ready()
        except sqlite3.Error as exc:
            raise ValueError('personal instructor accounts must be initialized before startup') from exc
    bundles = _bundle_store(paths)
    workers = []
    graders = []
    stop = threading.Event()
    failures = []
    with ExitStack() as stack:
        # Also fences offline maintenance before a newly created course has a
        # per-course runtime. Existing CLI course locks remain in force.
        stack.enter_context(_exclusive_course_service_lock(paths, "portal-runtime"))
        legacy_google = values.get('google_oauth_enabled', False)
        plugins = InstitutionPlugins(state, institution_id=values.get('institution_id', 'default'),
            configured=google_provider is not None, default_login=legacy_google, default_classroom=legacy_google)
        password_slots = threading.BoundedSemaphore(4)

        def factory(course):
            service, processor, grader, resources = _create_course_runtime(
                values, paths, state, course, isolated=isolated, secret=secret,
                instructor=instructor, bundles=bundles, password_slots=password_slots, identities=identities,
                notify=lambda submission_id: student_worker.submission_available(submission_id))
            stack.callback(resources.close)
            graders.append(grader)
            return service, processor

        services = CourseRuntimeRegistry(courses, factory)
        from .course_deletion_runtime import configure_course_deletion
        configure_course_deletion(paths, courses, services, values.get('learning_runtime_socket'))
        grading_slots = portal_grading_slots(values["grading_runtime"], values["bundle_worker_count"])
        student_worker = SharedCourseWorker(state, services, worker_count=values["bundle_worker_count"],
                                            grading_slots=grading_slots)
        workers.append(student_worker)
        # Validate persisted inputs and acquire course lifecycle locks before bind.
        for course in services:
            services[course]
        courses.before_activate = lambda course: services[course]
        controller = None
        exam_papers = None
        student_materials = None
        content_service = None
        extension_distribution = None
        web_module_checks = {}
        from .operations import OperationsService
        from .operations_portal import inspect_portal
        from .operations_readiness import ClassroomReadiness
        operations = OperationsService(paths, workers=workers,
            runtime_configured=bool(values.get('learning_runtime_socket')),
            readiness=ClassroomReadiness(public_api_url=values['public_base_url'],
                portal_probe=inspect_portal if admin_enabled else None,
                public_web_url=values['web_public_base_url'], next_port=values.get('next_web_port', 18082),
                export_cache=paths.cache / 'instructor-submission-downloads' if admin_enabled else None,
                grading_runtime=values['grading_runtime']))
        if identities is not None:
            web_module_checks['instructor_identity'] = identities.check_ready
        if admin_enabled:
            from .assignment_admin import AssignmentAdminService
            from .instructor_web import InstructorWeb
            from .exam_papers import ExamPaperService
            from .student_materials import StudentMaterialService
            from .content_store import ContentService
            from .extension_distribution import ExtensionDistribution
            exam_papers = ExamPaperService(state, paths.root / 'exam-papers')
            student_materials = StudentMaterialService(state, paths.root / 'student-materials')
            content_service = ContentService(state, paths.root / 'content')
            extension_distribution = ExtensionDistribution(state, paths.root / 'ide-extensions')
            assignments = AssignmentAdminService(state, paths, course_status=lambda key: courses.get_course(key)["status"],
                grading_runtime=values["grading_runtime"], runner_image=values.get("instructor_runner_image"),
                languages=values.get("instructor_assignment_languages"), grading_slots=grading_slots)
            workers.append(assignments)
            operations.readiness.register_validation_worker(assignments, runner_image=values.get("instructor_runner_image"))
            rubrics = _open_instructor_rubrics(
                values, paths, state, secret, bundles, identities, web_module_checks)
            # Shared portal authentication must work even after its former
            # default course (or every course) has been permanently deleted.
            portal_authorizer = StudentPlatformService(state=state, server_secret=secret,
                course_key=values['course_key'], public_base_url=values['public_base_url'],
                instructor_token=instructor)
            controller = InstructorWeb(courses, EnrollmentAdminService(state, secret), assignments,
                authorize=portal_authorizer._authorize_instructor,
                secret=secret, web_url=values["web_public_base_url"], rubrics=rubrics, identities=identities,
                exam_papers=exam_papers,
                student_materials=student_materials,
                content_service=content_service,
                extension_distribution=extension_distribution,
                operations=operations,
                bundle_store=bundles,
                learning_runtime_overview=lambda course_key: services[course_key].learning_runtime_overview(),
                next_ui_policy=NextResultsPolicy(config),
                dashboard_service=lambda key: services[key],
                submission_review=lambda key, auth, sid, index, **options: services[key].instructor_submission_page(auth, sid, index, fragment=True, **options))
        from .ide_update_distribution import IDEUpdateDistribution
        api = CourseAPI(services, secret, courses=courses, student_materials=student_materials, content_service=content_service,
                        extension_distribution=extension_distribution, operations=operations,
                        ide_updates=IDEUpdateDistribution(paths.root / 'ide-updates'))
        web = CoursePortal(services, secret, values["web_public_base_url"], values["public_base_url"],
                           courses=courses, instructor=controller, exam_papers=exam_papers, student_materials=student_materials,
                           google_provider=google_provider, plugins=plugins, config_source=getattr(config, "source", None))
        screen_sharing = None
        if values.get('classroom_screen_share_policy'):
            from .classroom_screen_share import ScreenSharing, SharePolicy
            screen_sharing = ScreenSharing(SharePolicy.load(values['classroom_screen_share_policy']))
            web.instructor.screen_sharing = screen_sharing
        servers = []
        readiness = PortalReadiness(paths, workers, stop)
        web_readiness = PortalReadiness(paths, workers, stop, module_checks=web_module_checks)
        for port, facade, origin in (
            (values["port"], api, values["public_base_url"]),
            (values["web_port"], web, values["web_public_base_url"]),
        ):
            server = server_factory((values["listen"], port), facade, public_base_url=origin,
                                    max_pending_requests=DEFAULT_MAX_CONCURRENT_REQUESTS,
                                    readiness_check=web_readiness if facade is web else readiness)
            server.screen_sharing = screen_sharing
            stack.callback(server.server_close)
            servers.append(server)
        operations.http_overview = lambda: {
            "transport": transport,
            "api": servers[0].http_activity.snapshot(),
            "web": servers[1].http_activity.snapshot(),
        }
        # Bind both sockets and validate assignments before committing initialization.
        # No HTTP requests are served until all roster rows are committed.
        roster = (initialize_web_roster(state) if values.get("roster_bootstrap_mode") == "web"
                  else initialize_student_roster(state, config.source.parent / "student_roster.csv"))
        # A Python signal may interrupt Event.wait() while its non-reentrant
        # condition lock is held. Only change a flag here; the main loop sets
        # the readiness event outside the handler within one polling interval.
        shutdown_requested = False

        def request_shutdown(*_):
            nonlocal shutdown_requested
            shutdown_requested = True

        if threading.current_thread() is threading.main_thread():
            for sig in (signal.SIGTERM, signal.SIGINT):
                previous = signal.signal(sig, request_shutdown)
                stack.callback(signal.signal, sig, previous)

        def serve(server):
            try:
                server.serve_forever()
            except BaseException as exc:
                failures.append(exc)
            finally:
                stop.set()

        threads = []
        try:
            for worker in workers:
                worker.start()
            for server in servers:
                thread = threading.Thread(target=serve, args=(server,), daemon=True)
                thread.start()
                threads.append(thread)
            if use_asgi and not all(server.wait_started() for server in servers):
                raise RuntimeError("ASGI listener startup failed")
            print(json.dumps({"ok": True, "web": values["web_public_base_url"],
                              "http_server": transport,
                              "api": values["public_base_url"], "courses": [c for c in COURSES if c in services] + [c for c in services if c not in COURSES],
                              "roster": roster,
                              "workers": values["bundle_worker_count"],
                              **({"grading_limit": grading_slots.snapshot()["limit"]} if grading_slots else {}),
                              "grading": values["grading_runtime"] if isolated else "pilot-local (trusted code only)",
                              "deployment_ready": False,
                              "mode": "isolated-staging" if isolated else "trusted-pilot"}), flush=True)
            while not shutdown_requested and not stop.wait(0.25):
                if screen_sharing and not shutdown_requested:
                    screen_sharing.expire()
        finally:
            stop.set()
            if use_asgi:
                # Emit only static stage names. A stalled process may never
                # reach the next marker before its supervisor's deadline.
                emit_operator_event("portal_drain_started", component="portal", level="info")
                for server in servers:
                    server.request_shutdown()
                emit_operator_event("portal_drain_listeners_signalled", component="portal", level="info")
                # Stop polling for new work during HTTP drain. Any late
                # receipts are durable and recovered by the next startup.
                for worker in workers:
                    worker.stop(timeout=0)
                emit_operator_event("portal_drain_workers_signalled", component="portal", level="info")
            for server, thread in zip(servers, threads):
                if thread.is_alive():
                    server.shutdown()
                thread.join(timeout=5)
                if use_asgi:
                    event = "portal_drain_api" if server is servers[0] else "portal_drain_web"
                    if thread.is_alive():
                        emit_operator_event(event + "_join_pending", component="portal", level="warning")
                    else:
                        emit_operator_event(event + "_stopped", component="portal", level="info")
            _drain_workers(workers, graders, use_asgi=use_asgi)
            if use_asgi:
                emit_operator_event("portal_drain_workers_stopped", component="portal", level="info")
        if failures:
            raise RuntimeError("pilot HTTP listener stopped unexpectedly") from failures[0]
    if use_asgi:
        # Include server_close, per-course resources and service lock release.
        emit_operator_event("portal_drain_complete", component="portal", level="info")


# Both course receipts and the instructor validator require a local image.
# Only these fixed codes and messages may reach the startup log.
_RUNNER_IMAGE_FAILURES = {
    "runner_image_missing": (
        "설정한 격리 채점 이미지를 로컬에서 확인하지 못했습니다. "
        "서버 실행 계정의 Docker 또는 Podman 연결과 권한을 확인하세요. "
        "이미지가 없다면 승인된 채점기를 설치하고 과제 또는 instructor_runner_image에 지정한 SHA-256과 대조한 뒤 다시 시작하세요."
    ),
    "runner_image_runtime_unavailable": (
        "격리 채점 엔진에 연결할 수 없습니다. 서버 실행 계정의 PATH, Docker 또는 Podman 실행 상태와 소켓 접근 권한을 확인하세요."
    ),
    "runner_image_invalid_reference": (
        "격리 채점 이미지 지정 형식이 올바르지 않습니다. 과제 또는 instructor_runner_image에 "
        "승인된 이미지 이름과 @sha256: 뒤 64자리 해시를 함께 지정하세요."
    ),
    "runner_image_digest_mismatch": (
        "로컬 채점 이미지의 SHA-256이 설정과 다릅니다. 이미지의 RepoDigests를 확인하고 지정된 버전의 채점기를 설치하세요."
    ),
    "runner_image_platform_mismatch": (
        "채점 이미지가 Linux용이 아닙니다. Linux 컨테이너 환경을 선택하고 해당 서버용 Linux 채점 이미지를 설치하세요."
    ),
    "runner_image_inspect_timeout": (
        "격리 채점 이미지 조회 시간이 초과됐습니다. 엔진 부하와 연결 상태를 확인한 뒤 다시 시작하세요."
    ),
    "runner_image_inspect_output_limit": (
        "채점 이미지 조회 결과가 허용 크기를 초과했습니다. 엔진의 출력 설정과 이미지의 RepoDigests 목록을 확인하세요."
    ),
    "runner_image_inspect_malformed": (
        "채점 이미지 조회 결과의 형식이 올바르지 않습니다. 엔진이 이미지의 OS와 RepoDigests를 정상적으로 반환하는지 확인하세요."
    ),
    "runner_image_inspect_failed": (
        "격리 채점 이미지 점검에 실패했습니다. 서버 실행 계정으로 Docker 또는 Podman에서 승인된 이미지를 조회할 수 있는지 확인하세요."
    ),
}


def _report_runner_image_failure(exc, *, error="RunnerImageAvailabilityError"):
    code = exc.code
    if type(code) is not str or code not in _RUNNER_IMAGE_FAILURES:
        code = "runner_image_inspect_failed"
    print(json.dumps({"ok": False, "error": error, "code": code,
                      "message": _RUNNER_IMAGE_FAILURES[code]}, ensure_ascii=False))
    return 1


def main(argv=None):
    parser = argparse.ArgumentParser(description="Autograde: 학생 웹 20010 / VS Code API 20000")
    parser.add_argument("--config", required=True, help="local pilot CSV")
    parser.add_argument("--isolated", action="store_true",
                        help="HTTPS + OCI staging; does not certify production readiness")
    args = parser.parse_args(argv)
    try:
        run(load_pilot_config(args.config), isolated=args.isolated)
    except InstitutionConfigError as exc:
        print(json.dumps({"ok": False, "error": "institution_config_invalid", "message": str(exc)}, ensure_ascii=False))
        return 1
    except GoogleConfigError as exc:
        print(json.dumps({"ok": False, "error": "google_config_invalid", "message": str(exc)}, ensure_ascii=False))
        return 1
    except HTTPDependenciesUnavailable as exc:
        print(json.dumps({"ok": False, "error": "http_dependencies_unavailable",
                          "message": str(exc)}, ensure_ascii=False))
        return 1
    except InstructorDependenciesUnavailable as exc:
        print(json.dumps({"ok": False, "error": "instructor_dependencies_unavailable",
                          "packages": exc.packages, "message": str(exc)}, ensure_ascii=False))
        return 1
    except RosterBootstrapError as exc:
        print(json.dumps({"ok": False, "error": "roster_initialization_failed", "message": str(exc)}, ensure_ascii=False))
        return 1
    except RunnerImageAvailabilityError as exc:
        return _report_runner_image_failure(exc)
    except (ValueError, OSError, RuntimeError) as exc:
        # CSV normalization wraps invalid image references. Preserve the existing error field.
        if isinstance(exc, PilotConfigError) and isinstance(exc.__cause__, RunnerImageAvailabilityError):
            return _report_runner_image_failure(exc.__cause__, error="PilotConfigError")
        # Do not print arbitrary exception text, which can contain paths or credentials.
        print(json.dumps({"ok": False, "error": type(exc).__name__,
                          "message": "설정, 포트 사용 여부와 등록된 과제 파일을 확인해 주세요."}))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
