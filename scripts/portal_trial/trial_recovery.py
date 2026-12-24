"""Opt-in recovery of server-saved faculty material for one disposable class."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import secrets
import time

if __package__:
    from .trial_storage import catalog, recovery_snapshot, recovery_count, recover_private
    from .trial_term import _scope
    from .trial_vault import Vault, VaultError
else:
    from trial_storage import catalog, recovery_snapshot, recovery_count, recover_private
    from trial_term import _scope
    from trial_vault import Vault, VaultError


@dataclass(frozen=True)
class Request:
    action: str
    token: str
    password: str = field(repr=False)


class Recovery:
    """Keep the key only in the current process. Never recover or replace a file on startup."""

    def __init__(self, folder):
        self.vault = Vault(folder)
        self.stamp = None
        self.bound = None
        self.saved = None
        self.pending = None
        self._lock()
        self._observe()

    def _notice(self, message, danger=False):
        if self.message != message or self.danger != danger:
            self.token = secrets.token_hex(16)
        self.message, self.danger = message, danger

    def _lock(self):
        self.enabled = self.current = self.empty = False
        self.key = self.count = None
        self.retry_at = 0
        self.pending = None
        self.message, self.danger = "", False
        self.token = secrets.token_hex(16)

    def detach(self):
        # A replacement browser has no access to a previous unlock or queued action.
        self._lock()

    def _observe(self):
        try:
            actual = self.vault.status()
        except VaultError:
            self._lock()
            self.blocked = True
            self._notice("이 Mac의 복구본을 확인할 수 없습니다. 다른 시연 앱과 저장 폴더 권한을 확인하세요.", True)
            return False
        self.blocked = False
        if actual != self.stamp:
            was_open = self.key is not None
            self._lock()
            self.saved = self.bound = None
            self.stamp = actual
            if was_open:
                self._notice("복구 파일이 변경되어 자동 백업을 중단했습니다. 현재 파일을 확인하세요.", True)
            return False
        return True

    @property
    def mode(self):
        if self.blocked:
            return "blocked"
        if self.enabled:
            return "active"
        if self.key is not None:
            return "unlocked"
        return "available" if self.stamp is not None else "empty"

    def view(self):
        mode = self.mode
        default = "복구본이 있습니다. 저장할 때 정한 비밀번호로 확인하세요." if mode == "available" else ""
        saved = self.stamp and self.key and datetime.fromtimestamp(self.stamp.mtime_ns / 1e9)
        return dict(mode=mode, message=self.message or default, danger=self.danger,
                    current=self.current, count=self.count,
                    savedAt=saved.strftime("%Y.%m.%d %H:%M:%S") if saved else "",
                    token=self.token, canRestore=mode == "unlocked" and self.empty,
                    canEnable=(mode == "empty" or (mode == "unlocked" and self.bound == self.stamp)))

    def request(self, values):
        if (self.pending is not None or not isinstance(values, list) or len(values) != 3
                or not all(isinstance(v, str) for v in values)):
            raise ValueError("Invalid recovery request")
        action, token, password = values
        allowed = {"empty": ("enable",), "active": ("save", "pause"),
                   "unlocked": ("lock", "resume", "restore", "delete"),
                   "available": ("unlock",), "blocked": ()}
        requires_password = action in ("enable", "unlock")
        if (token != self.token or (action != "retry" and action not in allowed[self.mode])
                or (requires_password and (not 10 <= len(password) <= 128 or not password.strip()))
                or (not requires_password and password)
                or (action == "restore" and not self.empty)
                or (action == "resume" and self.bound != self.stamp)):
            raise ValueError("Invalid recovery request")
        self.pending = Request(action, token, password)
        # The queue never contains a password or local filename.
        return ("recovery", token)

    @staticmethod
    def _scope(ui):
        context = ui.faculty_context()
        admin = ui.shelf._access(context[0]).assignments
        return admin, ui.room["course"], ui.room["assignment"]

    def _assert_slot(self):
        if self.vault.status() != self.stamp:
            raise VaultError()

    def _protect(self, ui, scope, keys):
        self.current = False
        if not keys:
            if self.stamp:
                self._notice("현재 수업에 과제가 없습니다. 마지막 복구본은 유지됩니다. 지우려면 자동 백업을 멈춘 뒤 삭제하세요.")
            else:
                self._notice("자동 백업이 켜졌습니다. 첫 과제를 서버에 저장하면 복구본이 생깁니다.")
            return
        if len(keys) > 100:
            self._notice("과제가 100개를 넘어 자동 백업할 수 없습니다. 과제별 ZIP을 받으세요.", True)
            return
        if keys != self.saved:
            data = recovery_snapshot(*scope, keys)
            if catalog(*self._scope(ui)) != keys:
                self._notice("저장 중에 과제가 바뀌었습니다. 다음 갱신 때 다시 보관합니다.", True)
                return
            self.stamp = self.vault.save(self.key, data, self.stamp)
            self.bound, self.saved, self.count = self.stamp, keys, len(keys)
            self.token = secrets.token_hex(16)
        self.current = True
        self._notice(f"서버에 저장한 과제 {self.count}개의 복구본이 최신입니다. 편집 중인 입력은 포함되지 않습니다.")

    def poll(self, ui, *, force=False):
        if self.pending is not None or self.blocked or (not force and time.monotonic() < self.retry_at):
            return self.view()
        if not self._observe() or self.key is None:
            return self.view()
        try:
            scope = self._scope(ui)
            keys = catalog(*scope)
            if self.empty != (not keys):
                self.token = secrets.token_hex(16)
            if not self.enabled and self.bound != self.stamp and not self.danger:
                self._notice("비공개 초안으로 가져올 수 있습니다. 복원 후 자동 백업은 직접 켜세요."
                             if not keys else "이미 과제가 있는 수업입니다. 복원할 때는 새 모의 수업을 열어 주세요.")
            self.empty = not keys
            self.current = bool(keys and keys == self.saved)
            if self.enabled:
                self._protect(ui, scope, keys)
            elif self.bound == self.stamp and not self.current and not self.danger:
                self._notice("자동 백업이 꺼져 있습니다. 최근 변경은 복구본에 반영되지 않았습니다.")
            self.retry_at = 0
        except Exception:
            self.current = self.empty = False
            self.retry_at = time.monotonic() + 15
            if self.enabled:
                self._notice("자동 백업 실패 · 최근 변경은 보호되지 않았습니다. 교수자 연결과 용량을 확인하고 다시 저장하세요.", True)
            else:
                self._notice("현재 수업을 확인하지 못했습니다. 교수자 연결을 확인하고 다시 시도하세요.", True)
        return self.view()

    def run(self, ui, token):
        request, self.pending = self.pending, None
        if not request or token != self.token or request.token != token:
            return self.view()
        self.token = secrets.token_hex(16)
        verb = request.action
        if verb == "lock":
            self._lock()
            return self.view()
        if verb == "retry":
            self.blocked = False
            self._notice("")
            return self.poll(ui, force=True)
        if not self._observe():
            return self.view()
        if verb == "pause":
            if not self.stamp:
                self._lock()
                self._notice("자동 백업을 껐습니다. 저장된 복구본은 없습니다.")
            else:
                self.enabled = False
                self._notice("자동 백업을 멈췄습니다. 마지막 복구본은 남아 있습니다.")
            return self.view()
        try:
            scope = self._scope(ui)
            if verb == "enable":
                self.key = self.vault.create(request.password)
                self.enabled = True
            elif verb == "resume":
                if self.bound is None or self.bound != self.stamp:
                    raise VaultError()
                self.enabled = True
            elif verb == "unlock":
                key, data = self.vault.unlock(request.password, self.stamp)
                count = recovery_count(data)
                self.key, self.count = key, count
                self._notice("복구본의 잠금을 풀었습니다. 자동 백업은 꺼져 있습니다.")
            elif verb == "restore":
                data = self.vault.read(self.key, self.stamp)
                # Explicit, fresh access; protect dirty editors and check for
                # another class or a changed file in the destination transaction.
                keys = recover_private(*_scope(ui), data, self._assert_slot)
                self.saved, self.bound = keys, self.stamp
                self.empty, self.current = False, True
                ui.term.restored, ui.term.pending = True, None
                self._notice(f"과제 {len(keys)}개를 비공개 초안으로 복원했습니다. 초안 목록에서 확인하세요. 자동 백업은 꺼져 있습니다.")
            elif verb == "delete":
                self.vault.delete(self.stamp)
                self.bound = self.saved = self.stamp = None
                self._lock()
                self._notice("이 Mac의 복구본을 삭제했습니다. 현재 수업과 내려받은 ZIP은 그대로입니다.")
        except Exception:
            if verb == "unlock":
                self._lock()
                self._notice("잠금을 풀 수 없습니다. 복구 비밀번호와 파일 상태, 교수자 연결을 확인하세요.", True)
            elif verb == "restore":
                self._notice("복원하지 못했습니다. 비어 있는 수업인지, 편집 중인 초안이나 파일 변경이 있는지 확인하세요.", True)
            elif verb == "delete":
                self._notice("삭제를 확인하지 못했습니다. 파일 상태와 권한을 확인하세요.", True)
            else:
                self.current = False
                self._notice("자동 백업을 확인할 수 없습니다. 교수자 연결과 복구 비밀번호를 확인하세요.", True)
            return self.view()
        return self.poll(ui, force=True)
