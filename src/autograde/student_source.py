"""Download just one student's accepted files, never assessment data or a working tree."""
import hashlib
import hmac
from io import BytesIO
import re
import tarfile
import threading
import zipfile
import zlib

from .platform_bundle import BundleError
from .platform_service import PlatformAPIError, PlatformBinaryResponse
from .platform_state import PlatformAccessDenied, PlatformConflict, PlatformNotFound
from .privacy_file_guard import privacy_file_guard
from .submission_archive import SubmissionArchive
from .submission_history import source_record

ZIP_LIMIT = 25 * 1024 * 1024
EXPANDED_LIMIT = 128 * 1024 * 1024
MEMBER_LIMIT = 10_000
_SLOTS = threading.BoundedSemaphore(2)
_LIMIT = 'ZIP으로 받을 수 있는 크기를 초과했습니다. 교수자에게 제출본을 요청하세요.'
_UNAVAILABLE = '제출 원본을 확인할 수 없습니다. 잠시 후 다시 시도하세요.'


class _BoundedZip(BytesIO):
    def write(self, chunk):
        if self.tell() + len(chunk) > ZIP_LIMIT:
            raise PlatformAPIError(413, 'source_too_large', _LIMIT)
        return super().write(chunk)


def _zip(store, record):
    archive = SubmissionArchive(store)
    artifact = archive._artifact(record.digest)
    if artifact.compressed_bytes != record.size:
        raise PlatformAPIError(503, 'source_unavailable', _UNAVAILABLE)
    if (artifact.metadata.expanded_bytes > EXPANDED_LIMIT
            or artifact.metadata.member_count > MEMBER_LIMIT):
        raise PlatformAPIError(413, 'source_too_large', _LIMIT)
    with _BoundedZip() as output:
        with zipfile.ZipFile(output, mode='w') as target:
            archive._write_bundle(target, artifact)
        return output.getvalue()


def download(portal, course, sid, session, form):
    if (not isinstance(form.get('csrf'), str)
            or not hmac.compare_digest(session.csrf.encode(), form['csrf'].encode())):
        raise PlatformAPIError(403, 'invalid_csrf', '학생 포털을 다시 열어 주세요.')
    if (set(form) != {'csrf', 'assignment_id', 'code_version'}
            or not all(isinstance(val, str) for val in form.values())
            or not re.fullmatch('bsub_[A-Za-z0-9_-]{1,251}', sid)
            or not re.fullmatch('[A-Za-z0-9][A-Za-z0-9._~-]{0,255}', form['assignment_id'])
            or not re.fullmatch('sha256:[0-9a-f]{64}', form['code_version'])):
        raise PlatformAPIError(400, 'invalid_request', '제출 기록에서 다시 선택하세요.')
    service = portal.services[course]

    def current():
        return source_record(service, form['assignment_id'], sid, credential=session.credential)

    try:
        record = current()
        if not hmac.compare_digest(record.digest, form['code_version']):
            raise PlatformAPIError(409, 'source_changed', '선택한 제출 버전을 다시 확인하세요.')
        if not _SLOTS.acquire(blocking=False):
            raise PlatformAPIError(503, 'source_unavailable', '다른 다운로드를 준비 중입니다. 잠시 후 다시 시도하세요.')
        try:
            # No extraction on the server, no persistent ZIP cache and no DB
            # transaction held while reading or compressing student files.
            with privacy_file_guard(service.state.database.parent):
                body = _zip(service.bundle_store, record)
                checksum = hashlib.sha256(body).hexdigest()
                if current() != record:
                    raise PlatformAPIError(409, 'source_changed', '제출 기록에서 다시 선택하세요.')
        finally:
            _SLOTS.release()
    except PlatformNotFound as exc:
        raise PlatformAPIError(404, 'source_unavailable', '현재 볼 수 없는 제출본입니다.') from exc
    except PlatformAccessDenied:
        raise
    except (PlatformConflict, BundleError, OSError, EOFError, KeyError, ValueError,
            tarfile.TarError, zipfile.BadZipFile, zlib.error) as exc:
        raise PlatformAPIError(503, 'source_unavailable', _UNAVAILABLE) from exc
    return PlatformBinaryResponse(200, body, {
        'Content-Type': 'application/zip',
        'Content-Disposition': f'attachment; filename="submission-v{record.version}-{sid}.zip"',
        'X-Autograde-Submission': sid,
        'X-Autograde-Source': record.digest,
        'X-Autograde-SHA256': 'sha256:' + checksum,
    })
