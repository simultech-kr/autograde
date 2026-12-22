"""Compose course file deletion and the optional private Linux worker."""
import json
import hashlib

from .course_deletion import finish_deletion
from .course_deletion_files import recover_course_files
from .platform_state import PlatformConflict
from .privacy_file_guard import privacy_file_guard


def configure_course_deletion(paths, courses, registry, socket_path=None):
    from .course_privacy_files import plan_privacy_files, cleanup_extra
    courses.file_planner = lambda db, key, rows: plan_privacy_files(paths, db, key, rows, deleting=True)
    courses.privacy_file_planner = lambda db, key, rows: plan_privacy_files(paths, db, key, rows)
    courses.privacy_recover = lambda: recover_course_files(paths, courses.state)
    courses.privacy_after_archive = lambda key: cleanup_extra(paths, courses.state, key)
    courses.remote_cleanup_required = bool(socket_path)

    def after_delete(course_key):
        registry.invalidate(course_key)

    def cleanup_context(course_key):
        if not socket_path:
            return {'required': False}
        from .learning_runtime import runtime_identity
        try:
            instance = runtime_identity(socket_path)
        except Exception:
            instance = None
        return {'required': True, 'socket_digest': hashlib.sha256(str(socket_path).encode()).hexdigest(), 'worker_instance': instance}

    def cleanup_remote(course_key, context):
        if context and context.get('required') is False:
            return
        if not socket_path or not context or not context.get('worker_instance'):
            raise PlatformConflict('삭제 시점의 실행 관리자 식별 정보를 확인할 수 없어 원격 정리를 대기합니다.')
        from .learning_runtime import runtime_identity, cancel_course
        if (context.get('socket_digest') != hashlib.sha256(str(socket_path).encode()).hexdigest()
                or context['worker_instance'] != runtime_identity(socket_path)):
            raise PlatformConflict('실행 관리자가 변경되어 이전 공간의 정리를 확인할 수 없습니다.')
        if socket_path:
            result = cancel_course(socket_path, course_key, expected_instance=context['worker_instance'])
            if result.get('cleanup_verified') is not True:
                raise PlatformConflict('원격 실습 공간 삭제를 확인하지 못했습니다.')

    courses.after_delete = after_delete
    courses.cleanup_context = cleanup_context
    courses.after_delete_context = cleanup_remote
    from .course_privacy_archive import finish_cleanup
    with privacy_file_guard(paths.root, exclusive=True):
        recover_course_files(paths, courses.state)
        with courses.state._connection() as db:
            privacy_pending = [row[0] for row in db.execute(
                "SELECT course_key FROM admin_course_privacy_archives WHERE cleanup_status='pending'")]
            pending = [dict(row) for row in db.execute(
                "SELECT job_id,course_key,counts_json FROM admin_course_deletions WHERE cleanup_status='pending'")]
        for key in privacy_pending:
            finish_cleanup(courses, key)
        for job in pending:
            finish_deletion(courses, job['course_key'], job['job_id'], json.loads(job['counts_json']))
