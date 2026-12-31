"""Derive two Ubuntu-only guest modules without changing the .61 trial inputs.

Supply the original ide_vm_install.py and check_mac_final_backup.py bytes on
the host. Stage both outputs under tests/isolated as ide_vm_install.py and
final_guest.py. The signed-off input manifest also covers the continuity
program at media/Autograde-Continuity.pyz. Nothing here runs a VM.
"""
from hashlib import sha256


INSTALL = "ba90a3459532ca656f9c4c2d626ca685d502e32b99c8041c72ceac2d55e791d1"
MAC = "c2431b585cd6d795c6b77d99ac2f1e378d57513f4dc623d4dcdad913f4725986"


def _replace(text, anchor, replacement):
    if text.count(anchor) != 1:
        raise ValueError("Unexpected final backup guest fixture")
    return text.replace(anchor, replacement)


def _guest(mac):
    # Reuse the entire detached recovery exercise. The Ubuntu guest already
    # provides the same IDE counts and does not need the Mac runner or tooling.
    imports = mac[mac.index("from contextlib import closing, contextmanager"):mac.index("HERE = Path(")]
    body = mac[mac.index("DENIALS = {"):mac.index("\ndef main():")]
    body = _replace(body, "mac.IDE_HISTORY.items()", "IDE_CHECKS.items()")
    body = _replace(body,
                    'known = code in operations.HINTS or code in ide_recovery.HINTS or code in {"final_source", "record"}',
                    'known = code in DENIALS.values() or code in {"operation_failed", "busy", "integrity", '
                    '"installation", "history", "archive", "restore", "configuration"}')
    body = _replace(body, 'raise RuntimeError("Unexpected final backup result")',
                    'raise RuntimeError("Unexpected final backup result: " + self.failure)')
    return imports + """from check_setup_first_class import qa_timeout
from ide_vm_update import IDE_CHECKS
from scripts.qa_files import _read

""" + body


def _trial(text):
    text = _replace(text, "def run(args, work):", """from final_guest import FinalBackup


def run(args, work):
    detached = FinalBackup(args.media / 'Autograde-Continuity.pyz')""")
    text = _replace(text, "                assert reply['roster_compared'] is True",
                    """                assert reply['roster_compared'] is True
                self.comparison = reply""")
    text = _replace(text, "            return super().snapshot(vault, reference)",
                    """            snapshot = super().snapshot(vault, reference)
            if len(history) == 1:
                detached.seal(self, reference, snapshot, self.comparison)
            return snapshot""")
    text = _replace(text, "            super().restore(path, reference, snapshot)",
                    "            detached.restore(self, path, reference, snapshot)")
    text = _replace(text, "    def recovered(state, web, api, *, inspect_admin):",
                    """        def receipt(self):
            result = super().receipt()
            result.update(restore_history_verified=False, detached=detached.receipt())
            return result

    def recovered(state, web, api, *, inspect_admin):""")
    text = _replace(text, "        report = install.run_trial(stage, selected)",
                    """        report = install.run_trial(stage, selected)
        assert report['detached'] == detached.receipt() and report['restore_history_verified'] is False""")
    return _replace(text, "['rehearse', 'restore', 'rehearse']", "['rehearse', 'rehearse']")


def derive(install: bytes, mac: bytes) -> tuple[bytes, bytes]:
    if sha256(install).hexdigest() != INSTALL or sha256(mac).hexdigest() != MAC:
        raise ValueError("Unexpected .61 installation or final backup source")
    trial, guest = _trial(install.decode()).encode(), _guest(mac.decode()).encode()
    compile(trial, "ide_vm_install.py", "exec")
    compile(guest, "final_guest.py", "exec")
    return trial, guest
