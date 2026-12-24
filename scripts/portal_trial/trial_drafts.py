"""Preserve only an explicitly selected, restorable private teaching package."""
from __future__ import annotations

from io import BytesIO
import json
import re
import secrets
import stat
from zipfile import ZipFile


class DraftError(RuntimeError):
    """Fixed text, suitable for the presentation window."""


def _stamp(path):
    try:
        info = path.lstat()
        if path.resolve() == path and stat.S_ISREG(info.st_mode):
            return info.st_dev, info.st_ino, info.st_ctime_ns, info.st_size
    except (OSError, RuntimeError):
        pass
    return None


def _dirty(page):
    # The actual editor's navigation guard also covers code panels, changed
    # file fields and pending saves. Never read the editor contents here.
    return page.evaluate("""() => !window.dispatchEvent(new Event("beforeunload", {cancelable:true}))
        || !!document.querySelector('[data-draft-recovery]:not([hidden]), [data-save-conflict]')""")


class DraftShelf:
    def __init__(self, room):
        self.room = room
        self.tokens = {}
        self.backups = {}
        self.term_backups = {}
        self.visible = {}
        self.editors = {}

    def _access(self, cookies):
        from autograde.instructor_account_web import authorization
        controller = self.room["instructor"]
        try:
            scoped = controller._scoped(authorization(controller, cookies, None), touch_session=False)
            principal = scoped.principal
            if principal.username != "faculty" or principal.role != "instructor":
                raise DraftError()
            scoped.courses.get_course(self.room["course"])
        except Exception:
            raise DraftError("교수자 연결을 확인하세요. 초안 목록을 열어 다시 연결할 수 있습니다.") from None
        return scoped

    def _catalog(self, cookies):
        course = self.room["course"]
        scoped = self._access(cookies)
        result = scoped.catalog.list(course, visibility="draft")
        rows = [row for row in result["items"] if row["visibility"] == "draft"
                and row["origin"] == "web" and row["assignment_id"] is None
                and re.fullmatch(r"[A-Za-z0-9_-]{1,256}", row["draft_id"])]
        self._access(cookies)
        return rows, result["pages"] > 1

    def editor_url(self, key):
        return self.room["base"] + "/drafts/" + key

    def refresh(self, cookies, pages):
        self.visible = {}
        self.editors = {}
        try:
            rows, more = self._catalog(cookies)
            view = []
            for row in rows:
                key, revision = row["draft_id"], row["revision"]
                identity = (key, revision)
                if identity not in self.tokens:
                    self.tokens[identity] = secrets.token_hex(12)
                token = self.tokens[identity]
                dirty = False
                for page in pages:
                    if page.is_closed() or re.split("[?#]", page.url, 1)[0] != self.editor_url(key):
                        continue
                    try:
                        changed = _dirty(page)
                    except Exception:
                        # The document may be reloading during a save.
                        changed = True
                    if key not in self.editors or changed:
                        self.editors[key] = page
                    dirty |= changed
                saved = False
                if identity in self.backups:
                    path, stamp = self.backups[identity]
                    saved = _stamp(path) == stamp
                bundled = False
                if not saved and identity in self.term_backups:
                    path, stamp = self.term_backups[identity]
                    saved = bundled = _stamp(path) == stamp
                self.visible[token] = (key, revision, dirty)
                title = row["title"]
                if sum(item["title"] == title for item in rows) > 1:
                    title += f" · 초안 {token[:4].upper()}"
                view.append(dict(token=token, title=title, revision=revision, saved=saved, dirty=dirty))
                if bundled:
                    view[-1]["bundled"] = True
            notice = "최근 초안 20개를 표시합니다. 나머지는 초안 목록에서 확인하세요." if more else ""
            return dict(drafts=view, draftNotice=notice)
        except Exception as exc:
            self.visible.clear()
            self.editors.clear()
            notice = str(exc) if isinstance(exc, DraftError) else "초안을 확인하지 못했습니다. 교수자 초안 목록에서 확인하세요."
            return dict(drafts=[], draftNotice=notice)

    def resolve(self, token):
        if token not in self.visible:
            raise DraftError("초안이나 저장 버전이 바뀌었습니다. 목록에서 다시 선택하세요.")
        return self.visible[token]

    def _download(self, cookies, key):
        from autograde.assignment_admin import MAX_ASSIGNMENT_ARCHIVE_BYTES
        from autograde.instructor_assignment_downloads import InstructorAssignmentDownloads
        from autograde.platform_service import PlatformFileResponse
        course = self.room["course"]
        controller = self.room["instructor"]
        scoped = self._access(cookies)
        files = InstructorAssignmentDownloads(scoped.assignments, scoped.bundle_store)
        kind = files.catalog(course, draft_id=key)["transfer_kind"]
        if kind not in ("all", "transfer"):
            raise DraftError("다시 가져올 수 있는 ZIP을 만들 수 없습니다. 초안의 학생 코드, 정답, 오답과 테스트를 확인하세요.")
        path = f"/courses/{course}/instructor/drafts/{key}/downloads/{kind}.zip"
        response = controller.request("GET", path, {}, cookies)
        if not isinstance(response, PlatformFileResponse) or response.status != 200:
            raise DraftError("교수자 초안 다운로드 권한을 확인하세요.")
        with response.path.open("rb") as stream:
            data = stream.read(MAX_ASSIGNMENT_ARCHIVE_BYTES + 1)
        # Re-parse the very bytes we will write, without executing the code
        # or relying on a filename or a previously computed eligibility flag.
        preview = scoped.assignments.preview_assignment_archive(course, data)
        with ZipFile(BytesIO(data)) as archive:
            identity = json.loads(archive.read("download-info.json"))
        if (preview["sha256"] != response.headers["X-Autograde-SHA256"] or
                identity["draft_id"] != key or identity["assignment_id"] is not None):
            raise DraftError("파일 내용을 확인하지 못해 저장을 취소했습니다. 다시 시도하세요.")
        title = re.sub(r"[^가-힣a-zA-Z0-9_-]+", "-", preview["title"]).strip("-_")[:35]
        return data, title or "Python"

    def save(self, token, cookies, pages, write):
        key, revision, dirty = self.resolve(token)
        if dirty:
            raise DraftError("편집 중인 입력이 있습니다. 각 영역의 저장 완료를 확인한 뒤 다시 보관하세요.")
        data, title = self._download(cookies, key)
        # A save, publish, deletion, or grant change during preparation must
        # not turn the action into a download of a different version.
        self.refresh(cookies, pages)
        if self.resolve(token) != (key, revision, False):
            raise DraftError("입력 내용이 바뀌었습니다. 초안을 저장한 뒤 다시 보관하세요.")
        filename = f"교수자용-{title}-v{revision}-{token[:4].upper()}.zip"
        path = write(filename, BytesIO(data))
        stamp = _stamp(path)
        if stamp is None or stamp[-1] != len(data):
            raise DraftError("저장한 파일을 확인할 수 없습니다. 다운로드 폴더를 확인하세요.")
        self.backups[key, revision] = (path, stamp)
        return path
