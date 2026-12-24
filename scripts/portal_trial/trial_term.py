"""Explicit, teacher-only transfer of Python authoring inputs between disposable classes."""
from __future__ import annotations

import base64
from hashlib import sha256
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

if __package__:
    from .trial_drafts import DraftError, _dirty, _stamp
    from .trial_storage import AssignmentLibrary, MAX_FILE, catalog, inspect_archive, published_keys
else:
    from trial_drafts import DraftError, _dirty, _stamp
    from trial_storage import AssignmentLibrary, MAX_FILE, catalog, inspect_archive, published_keys


ACTIONS = ("plan", "preview", "save", "inspect", "restore", "cancel")
_CHUNK = 512 << 10
_READ = """async (file, [start, end]) => new Promise((resolve, reject) => {
  const reader = new FileReader();
  reader.onerror = () => reject(new Error("file read failed"));
  reader.onload = () => resolve(reader.result.split(",")[1]);
  reader.readAsDataURL(file.slice(start, end));
})"""


def _selection(guide, path):
    """Read only the file explicitly chosen in the guide, never an arbitrary local path."""
    item = guide.evaluate_handle("""() => {
      const files = document.getElementById("term-file").files;
      return files.length === 1 && /\\.zip$/i.test(files[0].name) ? files[0] : null;
    }""")
    try:
        size = item.evaluate("file => file?.size")
        if type(size) is not int or not 0 < size <= MAX_FILE:
            raise DraftError("64 MiB 이하의 교수자용 학기 ZIP 한 개를 선택하세요.")
        digest = sha256()
        with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as dest:
            for start in range(0, size, _CHUNK):
                end = min(size, start + _CHUNK)
                part = base64.b64decode(item.evaluate(_READ, [start, end]), validate=True)
                if len(part) != end - start:
                    raise DraftError("파일을 끝까지 읽지 못했습니다. 다시 선택하세요.")
                dest.write(part)
                digest.update(part)
        if not item.evaluate('file => document.getElementById("term-file").files[0] === file'):
            raise DraftError("선택한 파일이 바뀌었습니다. 파일을 다시 확인하세요.")
        return digest.digest()
    finally:
        item.dispose()


def _scope(ui):
    cookies, pages = ui.faculty_context()
    scoped = ui.shelf._access(cookies)
    # Include all open editors, even if a draft is outside the 20-row shelf.
    for page in pages:
        if not page.is_closed() and page.url.startswith(ui.room["base"] + "/drafts/") and _dirty(page):
            raise DraftError("수정 중인 초안이 있습니다. 편집기에서 변경한 영역을 저장한 뒤 다시 확인하세요.")
    return scoped.assignments, ui.room["course"], ui.room["assignment"]


def _state(notice, mode="idle", counts=(0, 0, 0), *, success=True):
    return dict(mode=mode, count=counts[0], scheduled=counts[1], lessons=counts[2],
                notice=notice, success=success)


class TermArchive:
    """Between actions retain only immutable comparison keys. No staged material or upload paths."""
    def __init__(self):
        self.pending = None
        self.restored = False
        self.last_export = None
        self.unprotected = frozenset()

    def published_risk(self, ui):
        """Keep version identities in this process. Expose only a count, or unknown."""
        try:
            cookies, _ = ui.faculty_context()
            admin = ui.shelf._access(cookies).assignments
            missing = published_keys(admin, ui.room["course"], ui.room["assignment"])
            if missing and self.last_export:
                path, stamp, keys = self.last_export
                if _stamp(path) == stamp:
                    missing = missing.difference(keys)
            recovery = getattr(ui, "recovery", None)
            if (missing and recovery and recovery.saved and not recovery.blocked and recovery.bound
                    and recovery.bound == recovery.stamp == recovery.vault.status()):
                missing = missing.difference(recovery.saved)
            self.unprotected = missing
            return len(missing)
        except Exception:
            # An expired faculty session is not proof that everything is saved.
            self.unprotected = (None,)
            return None

    def run(self, verb, ui, export):
        previous, self.pending = self.pending, None
        try:
            if verb == "cancel":
                return _state("취소했습니다. 저장된 파일과 수업은 그대로입니다.")
            if verb == "plan":
                ui.open_role("plan")
                return _state("교수자 화면에서 학기 일정과 실습별 공개 상태를 확인하세요.")
            if verb in ("save", "restore") and (not previous or previous[0] != verb):
                raise DraftError("확인한 내역이 없습니다. 먼저 과제나 파일을 확인하세요.")
            if ui.guide.is_closed() or ui.guide.url != ui.guide_url:
                raise DraftError("시연 안내를 다시 열고 시도하세요.")
            with TemporaryDirectory(prefix="autograde-term-") as tmp:
                stage = Path(tmp).resolve() / "class.zip"
                if verb in ("preview", "save"):
                    return self._export(ui, stage, export, previous if verb == "save" else None)
                if verb in ("inspect", "restore"):
                    return self._import(ui, stage, previous if verb == "restore" else None)
            raise DraftError("학기 ZIP 작업을 다시 선택하세요.")
        except DraftError as error:
            return _state(str(error), success=False)
        except Exception:
            if verb in ("inspect", "restore"):
                message = "학기 ZIP을 읽지 못했습니다. 압축을 풀거나 수정하지 않은 교수자용 수업 파일인지 확인하세요."
            elif verb == "plan":
                message = "학기 일정을 열지 못했습니다. 교수자 화면을 다시 열고 시도하세요."
            else:
                message = "학기 ZIP을 만들지 못했습니다. 저장한 과제와 첨부 파일, 다운로드 폴더 권한을 확인하세요."
            return _state(message, success=False)

    def _export(self, ui, path, export, previous):
        scope = _scope(ui)
        keys = catalog(*scope)
        if not keys:
            raise DraftError("보관할 과제가 없습니다. 학기 일정에서 실습을 추가하거나 새 과제를 저장하세요.")
        if len(keys) > 100:
            raise DraftError("학기 ZIP은 최대 100개 과제까지 지원합니다. 과제별 ZIP을 받으세요.")
        stale = "확인 후 과제나 일정이 바뀌었습니다. 보관할 과제를 다시 확인하세요."
        if previous and previous[1] != keys:
            raise DraftError(stale)
        library = AssignmentLibrary(path)
        library.restore(*scope)  # attach a new, empty destination inside a private temporary folder
        library.save(*scope, expected_keys=keys)
        counts = inspect_archive(path)
        # Archive timestamps can change. The manifest binds each document and each attached ZIP.
        with ZipFile(path) as archive:
            snapshot = ("save", keys, sha256(archive.read("manifest.json")).digest())
        if catalog(*_scope(ui)) != keys or (previous and snapshot != previous):
            raise DraftError(stale)
        if not previous:
            self.pending = snapshot
            return _state("개인 PC에만 저장하세요. 공개한 과제도 다음 수업에서는 비공개 초안으로 시작합니다.",
                          "save", counts)
        saved = export("교수자용-Python-수업.zip", ui.downloads, lambda: path.open("rb"))
        stamp = _stamp(saved)
        if not stamp or stamp[-1] != path.stat().st_size:
            raise DraftError("보관 파일을 확인하지 못했습니다. 다운로드 폴더를 확인하세요.")
        self.last_export = saved, stamp, keys
        for key in keys:
            if key[2] is None:
                ui.shelf.term_backups[key[:2]] = saved, stamp
        return _state(f"과제 {counts[0]}개 저장 완료 · 다운로드 → {ui.downloads.name} → {saved.name}", counts=counts)

    def _import(self, ui, path, previous):
        if catalog(*_scope(ui)):
            raise DraftError("이미 만든 과제가 있습니다. 먼저 보관하고 앱을 다시 열어 새 모의 수업에 복원하세요.")
        digest = _selection(ui.guide, path)
        if previous and previous[1] != digest:
            raise DraftError("확인한 파일과 다릅니다. 파일을 다시 확인하세요.")
        counts = inspect_archive(path)
        scope = _scope(ui)
        if catalog(*scope):
            raise DraftError("과제가 추가되어 복원을 취소했습니다. 새 모의 수업에서 다시 시도하세요.")
        if not previous:
            self.pending = ("restore", digest)
            return _state("직접 보관한 파일인지 확인하세요. 모든 과제가 비공개로 추가되며 자동 실행되지 않습니다.",
                          "restore", counts)
        restored = AssignmentLibrary(path).restore(*scope, require_empty=True)
        self.restored = True
        return _state(f"과제 {restored}개를 비공개 초안으로 복원했습니다.", counts=counts)
