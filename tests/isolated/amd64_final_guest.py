"""Narrow the reviewed .61 detached-recovery QA driver to an offline x86-64 TCG guest."""
from hashlib import sha256


_INPUTS = {
    "tests/isolated/check_ubuntu_ide_release.py": "f72021b85007efd7f4ce9604785742601f738d7f9acaf6ecae5b9d949a8b0e8d",
    "tests/isolated/ide_vm_install.py": "51dc2381cc7ad046ca13b758f921a673159627c7d640b6a0d23ae2f9b8456fbd",
    "tests/isolated/ide_vm_update.py": "7f3b4e2134835f2e1a06b1f44d328e1207af8499930c8c8892c366003d435818",
    "tests/isolated/ide_update_payload.py": "4fe143ed6e6f3295587a8bd6b61aff063a4c9cd1ee26467333c61567640432f2",
}


def _replace(text, old, new):
    if text.count(old) != 1:
        raise ValueError("Review .61 TCG driver")
    return text.replace(old, new)


def adapt(name: str, blob: bytes) -> bytes:
    """Use after final_inventory. The server, grader and recovery CLI are never patched."""
    if name not in _INPUTS:
        return blob
    if sha256(blob).hexdigest() != _INPUTS[name]:
        raise ValueError("Unexpected .61 ARM64 final QA module")
    text = blob.decode()
    if name.endswith("/check_ubuntu_ide_release.py"):
        text = _replace(text, "os.uname().machine == 'aarch64'",
                        "os.uname().machine == 'x86_64'\n"
                        "            and args.mode == 'install' and account.upgrade.tcg_guest()")
        text = _replace(text, "Use the isolated Ubuntu ARM64 guest",
                        "Use the isolated Ubuntu x86-64 TCG installation trial")
    elif name.endswith("/ide_vm_install.py"):
        text = _replace(text, "assert target == 'ubuntu-arm64'",
                        "assert target == 'ubuntu-amd64' and upgrade.tcg_guest()")
    elif name.endswith("/ide_vm_update.py"):
        # Only _probe is reused during installation. Do not enable the update trial.
        text = _replace(text, "timeout=20,", "timeout=field.account.upgrade.qa_timeout(20),")
    else:
        # Keep the installed child code identical. Only the parent's wait changes.
        text = _replace(text, "    source = inspect.getsource(_payload)",
                        "    from check_fast_classroom_upgrade import qa_timeout\n"
                        "    source = inspect.getsource(_payload)")
        text = _replace(text, "timeout=60)", "timeout=qa_timeout(60))")
    compile(text, name, "exec")
    return text.encode()
