"""Dynamic course services sharing one bounded student worker pool."""
from __future__ import annotations

from collections import deque
from collections.abc import Mapping
from datetime import datetime, timezone
from heapq import merge
from operator import attrgetter
import threading

from .platform_bundle_worker import BundleSubmissionWorker
from .platform_state import PlatformNotFound


class CourseRuntimeRegistry(Mapping):
    """Lazily construct each registered course once; never create from URL input."""

    def __init__(self, courses, factory):
        self.courses = courses
        self.factory = factory
        self._services = {}
        self._processors = {}
        self._lock = threading.RLock()

    def __getitem__(self, key):
        with self._lock:
            self.courses.get_course(key)
            if key not in self._services:
                service, processor = self.factory(key)
                self._services[key] = service
                self._processors[key] = processor
            return self._services[key]

    def __iter__(self):
        return iter([course["course_key"] for course in self.courses.list_courses()])

    def __len__(self):
        return len(self.courses.list_courses())

    def __contains__(self, key):
        try:
            self.courses.get_course(key)
            return True
        except PlatformNotFound:
            return False

    def processor(self, key):
        self[key]
        return self._processors[key]

    def invalidate(self, key):
        """Drop deleted-course caches; existing callers still recheck SQLite."""
        with self._lock:
            self._services.pop(key, None)
            self._processors.pop(key, None)


class _CourseProcessor:
    course_key = "portal-shared"

    def __init__(self, state, registry):
        self.state = state
        self.registry = registry

    @staticmethod
    def _aware_now():
        return datetime.now(timezone.utc)

    def process(self, submission_id, **admission):
        # Scope the SQLite handle to this job. Each state transition commits
        # independently, so preparation and grading hold no transaction.
        with self.state.request_connections():
            submission = self.state.get_bundle_submission(submission_id)
            assignment = self.state.get_bundle_assignment(submission.assignment_id)
            return self.registry.processor(assignment.course_key).process(submission_id, **admission)


class SharedCourseWorker(BundleSubmissionWorker):
    """One queue/pool for all courses, round-robin durable recovery across courses.

    Upload notifications only wake the pool. Prefetch at most one wave of
    durable work so a newly active course can join the next round. Already
    assigned work (including workers waiting on a slot) is never preempted.
    """

    def __init__(self, state, registry, *, worker_count=4, recovery_interval_seconds=0.5, grading_slots=None):
        # Preserve the pool's configuration validation on malformed counts.
        window = min(worker_count, 256) if isinstance(worker_count, int) else 256
        if grading_slots is not None:
            window = min(window, grading_slots.snapshot()["limit"])
        super().__init__(_CourseProcessor(state, registry), course_key="portal-shared",
                         worker_count=worker_count, max_queue_size=window,
                         grading_slots=grading_slots,
                         recovery_interval_seconds=recovery_interval_seconds)
        self.registry = registry
        self._recovery_lock = threading.Lock()
        self._last_course = None

    def submission_available(self, submission_id):
        # Receipt is already durable. Keep HTTP intake free of recovery queries.
        self._request_recovery()
        return True

    def _candidates(self, course, limit, now):
        # Both queries return (received_at, submission_id) order. Include only
        # already publishable grades, without pushing them behind a busy intake.
        state = self.processor.state
        return merge(state.list_bundle_submissions_for_processing(course_key=course, limit=limit),
                     state.list_publishable_bundle_submissions(course_key=course, at=now, limit=limit),
                     key=attrgetter("received_at", "submission_id"))

    def recover(self):
        with self._recovery_lock, self.processor.state.request_connections():
            # list(registry) calls __len__ too, issuing a second course query.
            courses = list(iter(self.registry))
            if not courses:
                return 0
            # Remember the last admission, not a scan number. A partial round
            # resumes at the following course even when the roster changes.
            if self._last_course in courses:
                offset = courses.index(self._last_course) + 1
            else:
                offset = 0
                self._last_course = courses[0]
            queues = deque((key, None) for key in courses[offset:] + courses[:offset])
            # A worker can finish while these reads are in progress. Skip its
            # snapshot ID even if notify() no longer sees it in the live set.
            with self._lock:
                seen = self._enqueued.copy()
            window = self._queue.maxsize
            # Read past already claimed rows and one extra to detect backlog.
            # No grading transaction or queue lock is held across the reads.
            limit = min(10_000, len(seen) + window + 1)
            now = self.processor._aware_now()
            count = 0
            while queues:
                course, rows = queues.popleft()
                if rows is None:
                    rows = self._candidates(course, limit, now)
                sid = next((r.submission_id for r in rows if r.submission_id not in seen), None)
                if sid is None:
                    continue
                if count == window or not self.notify(sid):
                    self._request_recovery()
                    break
                seen.add(sid)
                count += 1
                self._last_course = course
                queues.append((course, rows))
            return count
