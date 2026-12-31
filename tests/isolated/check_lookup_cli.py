"""Exercise only the delivered .63 zipapp, in isolated child processes.

The caller owns the synthetic signing fixtures and scratch lifecycle. Do not
copy, unpack or modify any of the large input archives.
"""
from collections import Counter
import json
import os
from pathlib import Path
import subprocess
import sys


def exercise(media, tool, work, pin):
    if not __debug__:
        raise RuntimeError("Run the QA harness without optimization.")
    media, tool, work = (Path(p).absolute() for p in (media, tool, work))
    assert all(p.is_dir() and p.resolve() == p for p in (media, tool, work))
    assert not work.is_relative_to(media) and not work.is_relative_to(tool)
    program = tool / "Autograde-Receive.pyz"
    assert program.is_file() and not program.is_symlink()

    def archive(prefix):
        folder = f"Autograde-{prefix}-R10.49.63"
        return media / folder / (folder + ".zip")

    update, replacement, continuity = map(archive, ("Portal-Update", "Replacement", "Continuity"))
    prior = "Autograde-Classroom-R10.49.62"
    classroom = media / prior / (prior + "-standard-ubuntu-amd64.zip")
    compact = work / "Autograde-Compact-google-macos-arm64.zip"
    key, signature, other = work / "trial.pub", work / "delivery.json.sig", work / "other.sig"
    assert isinstance(pin, str) and pin.startswith("SHA256:") and len(pin) == 50
    scratch = work / "cli-checks"
    scratch.mkdir(mode=0o700)
    linked = scratch / update.name
    linked.symlink_to(update)
    parent = scratch / "linked-folder"
    parent.symlink_to(update.parent, target_is_directory=True)
    siglink = scratch / "signature"
    siglink.symlink_to(signature)
    # The hard link belongs only to a new tiny public fixture, never an original.
    hard = scratch / "copy.pub"
    assert 0 < key.stat().st_size <= 4096
    with hard.open("xb") as stream:
        stream.write(key.read_bytes())
    os.link(hard, scratch / "alias.pub")
    altered = scratch / continuity.name
    assert 0 < continuity.stat().st_size <= 512 << 10
    data = continuity.read_bytes()
    with altered.open("xb") as stream:
        stream.write(data[:-1] + bytes([data[-1] ^ 1]))

    def stamps():
        # The verifier briefly creates its OpenSSH input directory in TMPDIR.
        # Compare its contents, not the scratch directory's own timestamps.
        files = [program, update, replacement, continuity, classroom, compact, key, signature, other,
                 *(p for p in work.iterdir() if p != scratch), *scratch.iterdir()]
        return {p: (s.st_dev, s.st_ino, s.st_mode, s.st_nlink, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
                for p in files for s in (p.lstat(),)}

    counts = Counter()
    env = dict(HOME=str(scratch), TMPDIR=str(scratch), PATH="/usr/bin:/bin", LC_ALL="C")
    # Record the bare interpreter separately from every receipt case. CPU
    # translation helpers can initialize a per-user cache in a new HOME.
    initial = stamps()
    subprocess.run([sys.executable, "-ISB", "-c", "pass"], cwd=scratch, env=env, check=True,
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
    before = stamps()
    runtime_cache = before.keys() - initial.keys()
    assert all(before.get(path) == value for path, value in initial.items())
    assert all(path.parent == scratch and path.name == ".cache" and path.is_dir() and not path.is_symlink()
               for path in runtime_cache)

    def unchanged():
        after = stamps()
        if before == after:
            return
        fields = ["device", "inode", "mode", "links", "bytes", "mtime", "ctime"]
        changed = {fields[i] for p in before.keys() & after.keys()
                   for i, pair in enumerate(zip(before[p], after[p])) if pair[0] != pair[1]}
        new = after.keys() - before.keys()
        kinds = sorted("link" if p.is_symlink() else "folder" if p.is_dir() else "file" for p in new)
        raise RuntimeError(f"Case {sum(counts.values())} changed the inventory. "
                           f"Added {kinds}, missing {len(before.keys()-after.keys())}, fields {sorted(changed)}.")

    def check(code, *args, text=False, isolated=True):
        flags = "-ISB" if isolated else "-IB"
        cmd = [sys.executable, flags, program, *args]
        if not text:
            cmd.append("--json")
        proc = subprocess.run(cmd, cwd=scratch, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                              timeout=120, check=False)
        ok = code in ("verified", "files_matched")
        expected = 0 if ok else (2 if code == "usage" else 1)
        # Keep even a failed QA assertion free of caller arguments and output.
        valid = proc.returncode == expected
        if text:
            message = proc.stdout if ok else proc.stderr
            marker = "발행자 서명은 확인하지 않았습니다" if code == "files_matched" else "확인 중단"
            valid &= bool(marker.encode() in message and not (proc.stderr if ok else proc.stdout))
            valid &= all(str(value).encode() not in message for value in (pin, media, tool, work, "private-input"))
        else:
            line = json.dumps({"ok": ok, "code": code}, sort_keys=True).encode() + b"\n"
            valid &= proc.stdout == line and not proc.stderr
        if not valid:
            raise RuntimeError(f"Standalone CLI case {sum(counts.values()) + 1} did not return {code}.")
        counts[code] += 1
        unchanged()

    signed = ("--signature", signature, "--public-key", key, "--fingerprint", pin)
    only = ("--files-only",)
    base = ("--mode", "update", "--update", update)
    for mode in ("replacement", "continuity"):
        for previous, edition, target in ((classroom, "standard", "ubuntu-amd64"), (compact, "google", "macos-arm64")):
            args = ("--mode", mode, "--update", update, "--replacement", replacement, "--previous", previous,
                    "--edition", edition, "--target", target)
            if mode == "continuity":
                args += ("--continuity", continuity)
            check("verified", *args, *signed)
            check("files_matched", *args, *only)
    check("verified", *base, *signed)
    check("files_matched", *base, *only)
    check("files_matched", *base, *only, text=True)
    check("runtime", *base, *only, isolated=False)
    check("signature", *base, "--signature", other, *signed[2:])
    check("signature", *base, "--signature", siglink, *signed[2:])
    check("signature", *base, *signed[:2], "--public-key", hard, *signed[4:])
    wrong = pin[:7] + ("A" if pin[7] != "A" else "B") + pin[8:]
    check("signature", *base, *signed[:-1], wrong)
    check("update", *base[:-1], linked, *only)
    check("update", *base[:-1], parent / update.name, *only)
    check("update", *base[:-1], replacement, *only)
    check("update", *base[:-1], scratch / "private-input" / update.name, *only, text=True)
    # The last valid arguments above describe the Google Mac continuity case.
    check("continuity", *args[:-1], altered, *signed)
    check("previous", *args[:7], classroom, *args[8:], *only)
    check("previous", *args[:11], "ubuntu-arm64", *args[12:], *only)
    check("replacement", *args[:5], update, *args[6:], *only)
    check("usage", *base)
    check("usage", *base, *signed[:-2])
    check("usage", *base, *signed, *only)
    check("usage", *base, "--replacement", replacement, *only)
    check("usage", *args[:-2], *only)
    check("usage", "--mode", "replacement", *args[2:], *only)
    check("usage", *base, "--unknown", "private-input", *only)
    check("usage", *base, "--output", scratch / "forbidden", *only)
    check("usage", *base, *only, *only)
    check("usage", *base, *only, "--json")
    full = args + signed
    for i in range(0, len(full), 2):
        check("usage", *full, *full[i:i + 2])
        check("usage", *full[:i], *full[i + 2:])
    assert stamps() == before and counts["verified"] == 5
    return dict(tests=sum(counts.values()), passed=True, production_approved=False, outcomes=dict(counts),
                synthetic_signer=True, isolated_processes=True, inputs_unchanged=True, no_receipt_or_copy=True,
                interpreter_initialized_cache=bool(runtime_cache))
