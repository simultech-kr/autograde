"""Durable grading workers for direct source-bundle submissions."""

from __future__ import annotations

from contextlib import nullcontext
from dataclasses import dataclass
from datetime import datetime, timezone
import math
import queue
import sqlite3
import threading
import time
from typing import Callable, Optional

from .grading_slots import GradingSlots
from .platform_auth import new_public_id
from .platform_events import emit_operator_event
from .platform_grader import (
    AssessmentGradingError,
    Grader,
    InfrastructureGradingError,
    PublicGradeResult,
)
from .platform_state import (
    BundleAssignmentRelease,
    BundleSubmissionRequest,
    BundleSubmissionState,
    PlatformInvalidTransition,
    PlatformPublicationPending,
    PlatformNotFound,
    PlatformStateStore,
    ResultPolicy,
)
from .workspace import (
    InstructorInputDigestMismatchError,
    InstructorInputError,
    SourceDigestMismatchError,
    UnsafeArchiveError,
    WorkspaceBuilder,
    WorkspaceError,
)


GRADING_BUDGET_MESSAGE = (
    "서버의 전체 채점 시간이 부족해 점수를 기록하지 않았습니다. "
    "제출 기록은 보존되었습니다. 교수자에게 재채점을 요청하세요."
)

# SQLite already waits for the busy timeout on an ordinary writer lock.
# Bound the extra wait and never extend the lifetime of a running sandbox.
_RESULT_RETRY_DELAYS = (0.05, 0.15)


def _infrastructure_phase(error: InfrastructureGradingError) -> str:
    """Only classify known failures. Never forward runtime text into an event."""
    code = error.code
    if type(code) is str and code in (
        "sandbox_create_failed", "sandbox_cleanup_failed", "fixed_stdio_execution_failed",
        "fixed_stdio_protocol_error", "fixed_stdio_toolchain_unavailable",
        "fixed_stdio_input_permissions", "fixed_stdio_invalid_recipe", "fixed_stdio_budget_exhausted",
        "container_runtime_unavailable", "container_runtime_protocol_error",
        "runner_image_runtime_unavailable", "runner_image_inspect_timeout",
        "runner_image_inspect_failed", "runner_image_inspect_malformed", "runner_image_inspect_output_limit",
        "runner_image_missing", "runner_image_platform_mismatch", "runner_image_digest_mismatch",
        "runner_image_invalid_reference",
    ):
        if code == "fixed_stdio_execution_failed":
            phase = error.operator_phase
            if type(phase) is str and phase in (
                "fixed_stdio_execution_timeout", "fixed_stdio_execution_output_limit", "fixed_stdio_execution_nonzero",
            ):
                return phase
        return code
    return "sandbox_execution_failed"


@dataclass(frozen=True)
class BundleProcessingOutcome:
    submission_id: str
    state: BundleSubmissionState
    changed: bool


class BundleSubmissionProcessor:
    """Advance one immutable direct upload through grading and publication."""

    _TERMINAL = {
        BundleSubmissionState.PUBLISHED,
        BundleSubmissionState.REJECTED,
        BundleSubmissionState.INFRA_FAILED,
        BundleSubmissionState.ASSESSMENT_FAILED,
    }

    def __init__(
        self,
        *,
        state: PlatformStateStore,
        course_key: str,
        workspace_builder: WorkspaceBuilder,
        grader: Grader,
        now: Callable[[], datetime] | None = None,
        discard_completed_workspaces: bool = False,
    ) -> None:
        self.state = state
        self.course_key = _required_course_key(course_key)
        self.workspace_builder = workspace_builder
        self.grader = grader
        self._discard_completed = discard_completed_workspaces
        self._now = now or (lambda: datetime.now(timezone.utc))

    def process(self, submission_id: str, *, grading_slots: GradingSlots | None = None,
                cancel: threading.Event | None = None) -> BundleProcessingOutcome:
        request = self.state.get_bundle_submission(submission_id)
        original = request.state
        assignment = self.state.get_bundle_assignment(request.assignment_id)
        if assignment.course_key != self.course_key:
            return BundleProcessingOutcome(submission_id, request.state, False)
        if request.state in self._TERMINAL:
            return BundleProcessingOutcome(submission_id, request.state, False)

        # Never guess whether instructor code finished before a process restart.
        if request.state == BundleSubmissionState.RUNNING:
            request = self._fail(
                request,
                BundleSubmissionState.INFRA_FAILED,
                "worker_interrupted",
                "Grading was interrupted. Your receipt was preserved. Contact the instructor to check this submission.",
            )
            return BundleProcessingOutcome(submission_id, request.state, True)

        if request.state == BundleSubmissionState.GRADED:
            request = self._publish_if_due(request, assignment)
            return BundleProcessingOutcome(submission_id, request.state, request.state != original)

        # RECEIVED is retained in the schema for audit/import compatibility, but
        # the public endpoint only writes a source bundle and receipt atomically.
        if request.state == BundleSubmissionState.RECEIVED:
            request = self._fail(
                request,
                BundleSubmissionState.REJECTED,
                "submission_not_preserved",
                "This upload was not synchronously preserved. Submit again.",
            )
            return BundleProcessingOutcome(submission_id, request.state, True)

        if request.state == BundleSubmissionState.ACCEPTED:
            request = self.state.transition_bundle_submission(
                request.submission_id,
                BundleSubmissionState.QUEUED,
                at=self._aware_now(),
            )

        if request.state == BundleSubmissionState.QUEUED:
            # Keep the committed QUEUED receipt recoverable until a grader is
            # actually available. A shutdown never consumes a waiting attempt.
            admission = grading_slots.acquire(cancel=cancel) if grading_slots is not None else nullcontext(True)
            with admission as admitted:
                if admitted:
                    request = self._grade(request)

        return BundleProcessingOutcome(
            submission_id, request.state, request.state != original
        )

    def _grade(self, request: BundleSubmissionRequest) -> BundleSubmissionRequest:
        try:
            receipt, workspace_key = self.state.bundle_grading_inputs(request.submission_id)
        except PlatformNotFound:
            # Admission normally creates the immutable receipt in the same
            # transaction as the request.  If storage corruption or an
            # unsupported manual edit breaks that invariant, make the row
            # terminal instead of recovering and retrying it forever.
            return self._fail(
                request,
                BundleSubmissionState.INFRA_FAILED,
                "submission_receipt_missing",
                "The preserved submission receipt is unavailable. Submit again.",
            )
        request = self.state.transition_bundle_submission(
            request.submission_id,
            BundleSubmissionState.RUNNING,
            at=self._aware_now(),
        )
        try:
            workspace = self.workspace_builder.prepare(
                workspace_key,
                receipt.source_path,
                receipt.assessment_path,
                receipt.data_path,
                expected_source_sha256=receipt.source_digest,
                expected_assessment_sha256=receipt.assessment_digest,
                expected_data_sha256=receipt.dataset_digest or None,
            )
        except (
            InstructorInputDigestMismatchError,
            InstructorInputError,
        ):
            return self._fail(
                request,
                BundleSubmissionState.ASSESSMENT_FAILED,
                "assessment_inputs_invalid",
                "Instructor grading inputs are unavailable. No zero score was recorded.",
            )
        except (
            FileNotFoundError,
            SourceDigestMismatchError,
            UnsafeArchiveError,
            WorkspaceError,
            OSError,
        ):
            return self._fail(
                request,
                BundleSubmissionState.INFRA_FAILED,
                "workspace_preparation_failed",
                "The service could not prepare the grading workspace.",
            )

        try:
            grade = self.grader.grade(
                workspace=workspace,
                runner_image=receipt.runner_image,
                max_score=receipt.max_score,
            )
        except AssessmentGradingError:
            return self._fail(
                request,
                BundleSubmissionState.ASSESSMENT_FAILED,
                "assessment_execution_failed",
                "The instructor assessment failed. No zero score was recorded.",
            )
        except InfrastructureGradingError as exc:
            phase = _infrastructure_phase(exc)
            emit_operator_event("bundle_" + phase, component="worker", submission_id=request.submission_id)
            return self._fail(
                request,
                BundleSubmissionState.INFRA_FAILED,
                "sandbox_execution_failed",
                GRADING_BUDGET_MESSAGE if phase == "fixed_stdio_budget_exhausted" else
                "Grading could not finish in the sandbox. Your receipt was preserved. Contact the instructor.",
            )
        except Exception as exc:
            emit_operator_event(
                "bundle_worker_grading_unexpected_exception",
                component="worker",
                exception=exc,
                submission_id=request.submission_id,
            )
            return self._fail(
                request,
                BundleSubmissionState.INFRA_FAILED,
                "grading_worker_failed",
                "The grading worker failed unexpectedly. Try again later.",
            )

        request = self._record_grade(request.submission_id, grade)
        # Container teardown has completed and this attempt's exact result is
        # durable. A manual publication delay does not need a working copy.
        if self._discard_completed:
            self._discard_copy(workspace, request.submission_id)
        if request.state == BundleSubmissionState.PUBLISHED:
            return request
        assignment = self.state.get_bundle_assignment(request.assignment_id)
        return self._publish_if_due(request, assignment)

    def _publish_if_due(self, request, assignment):
        if not self._should_publish(assignment):
            return request
        try:
            return self.state.publish_bundle_result(request.submission_id, at=self._aware_now())[0]
        except PlatformPublicationPending:
            # An extension may have been granted after the queue was read.
            # The grade is durable. The next eligible poll will publish it.
            return request

    def _discard_copy(self, workspace, submission_id: str) -> None:
        from .course_file_guard import course_file_guard

        try:
            with course_file_guard(self.state.database.parent, self.course_key):
                if self.workspace_builder.discard_prepared(workspace):
                    return
        except Exception:
            # Cleanup is advisory. Never turn a committed grade into a failed
            # attempt or retry student code because a file or lock was busy.
            pass
        emit_operator_event("bundle_copy_cleanup_deferred", component="worker",
                            level="warning", submission_id=submission_id)

    def _record_grade(self, submission_id: str, grade: PublicGradeResult) -> BundleSubmissionRequest:
        """Retry only the atomic result write, with one immutable attempt identity."""
        result_id = new_public_id("bres")
        graded_at = self._aware_now()
        retries = iter(_RESULT_RETRY_DELAYS)
        retry = False
        while True:
            try:
                request, _ = self.state.record_bundle_graded_result(
                    submission_id,
                    result_id=result_id,
                    score=grade.score,
                    max_score=grade.max_score,
                    rubric=dict(grade.rubric),
                    diagnostics=list(grade.diagnostics),
                    at=graded_at,
                    confirm_retry=retry,
                )
                return request
            except sqlite3.OperationalError as exc:
                code = getattr(exc, "sqlite_errorcode", None)
                if code is None or code & 0xFF not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                    raise
                delay = next(retries, None)
                if delay is None:
                    # Leave an unconfirmed RUNNING receipt to normal recovery.
                    raise
                if not retry:
                    emit_operator_event("bundle_result_store_busy", component="worker",
                                        level="warning", submission_id=submission_id)
            # The failed transaction has been rolled back or closed by the store.
            retry = True
            time.sleep(delay)

    def _should_publish(self, assignment: BundleAssignmentRelease) -> bool:
        if assignment.result_policy in {ResultPolicy.IMMEDIATE, ResultPolicy.SCORE_ONLY}:
            return True
        return (
            assignment.result_policy == ResultPolicy.AFTER_DEADLINE
            and assignment.due_at is not None
            and assignment.due_at
            <= self._aware_now().isoformat(timespec="microseconds").replace("+00:00", "Z")
        )

    def _fail(
        self,
        request: BundleSubmissionRequest,
        state: BundleSubmissionState,
        code: str,
        message: str,
    ) -> BundleSubmissionRequest:
        try:
            return self.state.transition_bundle_submission(
                request.submission_id,
                state,
                failure_code=code,
                failure_message=message,
                at=self._aware_now(),
            )
        except PlatformInvalidTransition:
            return self.state.get_bundle_submission(request.submission_id)

    def _aware_now(self) -> datetime:
        value = self._now()
        if value.tzinfo is None or value.utcoffset() is None:
            raise RuntimeError("worker clock must return a timezone-aware datetime")
        return value.astimezone(timezone.utc)


class BundleSubmissionWorker:
    """A shared bounded queue served by a configurable grading thread pool."""

    def __init__(
        self,
        processor: BundleSubmissionProcessor,
        *,
        course_key: str,
        worker_count: int = 4,
        max_queue_size: int = 256,
        recovery_interval_seconds: float = 10.0,
        grading_slots: GradingSlots | None = None,
    ) -> None:
        if (
            isinstance(worker_count, bool)
            or not isinstance(worker_count, int)
            or worker_count <= 0
        ):
            raise ValueError("worker_count must be a positive integer")
        if (
            isinstance(max_queue_size, bool)
            or not isinstance(max_queue_size, int)
            or max_queue_size <= 0
        ):
            raise ValueError("max_queue_size must be a positive integer")
        if (
            isinstance(recovery_interval_seconds, bool)
            or not isinstance(recovery_interval_seconds, (int, float))
            or not math.isfinite(float(recovery_interval_seconds))
            or recovery_interval_seconds <= 0
        ):
            raise ValueError(
                "recovery_interval_seconds must be finite and positive"
            )
        self.processor = processor
        self.course_key = _required_course_key(course_key)
        if processor.course_key != self.course_key:
            raise ValueError("worker and processor course_key must match")
        self.worker_count = worker_count
        self.grading_slots = grading_slots
        self._queue: queue.Queue[str] = queue.Queue(maxsize=max_queue_size)
        self._recovery_interval = recovery_interval_seconds
        self._stopping = threading.Event()
        self._threads: list[threading.Thread] = []
        self._lock = threading.Lock()
        self._enqueued: set[str] = set()
        self._available = threading.Condition(self._lock)
        self._recovery_requested = False
        self._recovering = False
        self._next_recovery = 0.0

    def pool_status(self) -> tuple[bool, int, int]:
        """Return health, live consumers and configured consumers under one lock.

        A draining thread can finish an existing submission but cannot be
        counted towards capacity for new submissions. No thread names or
        current submission identifiers are exposed.
        """
        with self._lock:
            live = 0 if self._stopping.is_set() else sum(t.is_alive() for t in self._threads)
            return live == len(self._threads) == self.worker_count, live, self.worker_count

    @property
    def healthy(self) -> bool:
        """Pool liveness only; this does not prove a successful assessment."""
        return self.pool_status()[0]

    def start(self) -> None:
        with self._lock:
            if any(thread.is_alive() for thread in self._threads):
                return
            self._threads = []
            self._stopping.clear()
            self._recovery_requested = False
            self._recovering = False
        try:
            self.recover()
        except BaseException:
            self._stopping.set()
            raise
        # Do not let a partially constructed pool consume recovered work.  All
        # threads wait behind this gate until every Thread.start() succeeds.
        start_gate = threading.Event()
        created: list[threading.Thread] = []
        try:
            for index in range(self.worker_count):
                thread = threading.Thread(
                    target=self._run_after_start,
                    args=(start_gate,),
                    name=f"autograde-bundle-worker-{index + 1}",
                    daemon=True,
                )
                thread.start()
                created.append(thread)
        except BaseException:
            self._stopping.set()
            start_gate.set()
            for thread in created:
                thread.join(1.0)
            raise
        with self._lock:
            self._threads = created
            self._next_recovery = time.monotonic() + self._recovery_interval
        start_gate.set()

    def notify(self, submission_id: str) -> bool:
        with self._available:
            if submission_id in self._enqueued:
                return True
            try:
                self._queue.put_nowait(submission_id)
            except queue.Full:
                return False
            self._enqueued.add(submission_id)
            self._available.notify()
            return True

    def _request_recovery(self) -> None:
        # Keep one pending signal outside the bounded queue, even if all
        # workers are busy. Only workers read SQLite to choose the next IDs.
        with self._available:
            if not self._recovery_requested:
                self._recovery_requested = True
                self._available.notify()

    def recover(self) -> int:
        requests = self.processor.state.list_bundle_submissions_for_processing(
            course_key=self.course_key
        )
        requests.extend(
            self.processor.state.list_publishable_bundle_submissions(
                course_key=self.course_key, at=self.processor._aware_now()
            )
        )
        return sum(self.notify(request.submission_id) for request in requests)

    def stop(self, timeout: float = 30.0) -> bool:
        if (
            isinstance(timeout, bool)
            or not isinstance(timeout, (int, float))
            or not math.isfinite(float(timeout))
            or timeout < 0
        ):
            raise ValueError("timeout must be finite and non-negative")
        with self._available:
            self._stopping.set()
            self._available.notify_all()
        # Use monotonic waiting semantics through Thread.join's relative value;
        # a custom processor wall clock is irrelevant to correctness here.
        deadline = time.monotonic() + timeout
        for thread in tuple(self._threads):
            thread.join(max(0.0, deadline - time.monotonic()))
        return all(not thread.is_alive() for thread in self._threads)

    def _run_after_start(self, start_gate: threading.Event) -> None:
        start_gate.wait()
        if not self._stopping.is_set():
            self._run()

    def _next_submission(self) -> Optional[str]:
        """Take queued work or elect one idle thread to scan the durable queue."""
        with self._available:
            while not self._stopping.is_set():
                # All producers and consumers share this lock. Other workers
                # may start grading as soon as a scan discovers its first ID.
                if not self._queue.empty():
                    return self._queue.get_nowait()
                if self._recovering:
                    self._available.wait()
                    continue
                delay = self._next_recovery - time.monotonic()
                if self._recovery_requested or delay <= 0:
                    # Clear before scanning so a later upload schedules another
                    # pass even if the current scan has already read its course.
                    self._recovery_requested = False
                    self._recovering = True
                    return None
                self._available.wait(delay)
        return None

    def _run(self) -> None:
        while not self._stopping.is_set():
            submission_id = self._next_submission()
            if submission_id is None:
                if self._stopping.is_set():
                    return
                try:
                    self.recover()
                except Exception as exc:
                    emit_operator_event(
                        "bundle_worker_recovery_unexpected_exception",
                        component="worker",
                        exception=exc,
                    )
                finally:
                    with self._available:
                        self._recovering = False
                        self._next_recovery = time.monotonic() + self._recovery_interval
                        self._available.notify_all()
                continue
            try:
                if self.grading_slots is None:
                    self.processor.process(submission_id)
                else:
                    self.processor.process(submission_id, grading_slots=self.grading_slots, cancel=self._stopping)
            except Exception as exc:
                emit_operator_event(
                    "bundle_worker_processing_unexpected_exception",
                    component="worker",
                    exception=exc,
                    submission_id=submission_id,
                )
            finally:
                with self._lock:
                    self._enqueued.discard(submission_id)
                self._queue.task_done()


def _required_course_key(value: str) -> str:
    if not isinstance(value, str):
        raise TypeError("course_key must be a string")
    normalized = value.strip()
    if not normalized:
        raise ValueError("course_key must not be empty")
    return normalized
