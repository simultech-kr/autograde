"""Mac acceptance of a version-specific classroom receiver. Never use an institution or publisher key.

python3.12 -ISB tests/isolated/check_classroom55_receipt_cli.py --media ../output \
  --tool /absolute/unpacked-receiver --sha256 PYZ_SHA256 --output /absolute/new-evidence
"""

import json
import os
import stat
import subprocess
import sys
from collections import Counter
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.delivery_signature import verify
from scripts.institution_receiving import receive
from scripts.portal_intake import catalog, intake
from scripts.portal_update import account_release as release
from scripts.qa_files import _cli_path, _read, _require

CLI = "Autograde-Receive.pyz"
STAGE = ROOT / "scripts/build_classroom55_receipt.py"
PINS = {
    "classroom": "ab7cd962c4c49dd283e65d9e06c150cef2fcbd98d887e22970d64a74a4fef099",
    "server": release.INTAKE_MANIFEST_PIN,
}
PYTHON = (sys.executable, "-ISB")
INVENTORIES = {
    55: PINS,
    56: {
        "classroom": "b8af91229f227c6d1f0c89b8a5bce627efbf1479c0730900f8faf41c1cf490b0",
        "server": "d1aa5030eabf99ad07a937ab863be28f67c06bcedb4558de73a39ba9a1da02da",
    },
    57: {
        "classroom": "caedde275bc4f6bbe9a1ca9fff4ece6e4558b8ccd3726db89668570b02ae5fcf",
        "server": "3024016b73c5af94da84fd1255e516a1347a13f4235033b184918c40d9066196",
    },
    58: {
        "classroom": "05ff39ef0a42ceb5ee51639c61546a89302887cca50cec337698ad21ad6f10a6",
        "server": "6146bce87da8a68d7352ba753ba53a28c70331a914e8de0f37356fe8461ff646",
    },
    59: {
        "classroom": "781bd426c38872e2a850ad2a82340ca26b1546f86c8d579056e3b155fa764dce",
        "server": "7d0fc47744415e43184e08b4ac168a936d5d286fc29ef5f79c9180f3fd89b6c0",
    },
    61: {
        "classroom": "a2d9d0b774f9e415f703efedaa2e5a305c6898f3f6dd168a5f11e00e131ca9aa",
        "server": "8bad4f39613e0512b108930a444759bc221d4b3c3270b280288b6c57a31473bd",
    },
}


def selections(media, number=55):
    folder = f"Autograde-Classroom-{catalog.version(number)}"
    for edition in intake.EDITIONS:
        for target in intake.TARGETS:
            name = f"{folder}-{edition}-{target}.zip"
            yield "classroom", ("--classroom", edition, target), media / folder / name
            name = catalog.install(edition, target, number)
            yield (
                "server",
                ("--server", edition, target),
                catalog.source(media, name, number),
            )
    yield "server", ("--update",), catalog.source(media, catalog.update(number), number)


def digest(raw):
    return sha256(raw).hexdigest()


def inputs(args):
    """Authenticate the tool and both inventories *before* signing any test data."""
    cli = _read(args.tool / CLI, 2 << 20)
    _require(verify._digest(args.sha256) and digest(cli) == args.sha256, "tool")
    manifests, rows = {}, {}
    for scope, pin in INVENTORIES[args.release].items():
        raw = _read(args.tool / "manifests" / scope / "delivery.json", 32 << 10)
        _require(digest(raw) == pin, "catalog")
        manifests[scope] = raw
    for scope, flags, path in selections(args.media, args.release):
        row = verify._select(manifests[scope], path.name, "institution")
        _require(row["release"] == catalog.version(args.release) and "chunks" in row, "release")
        verify._check_content(path, row)
        rows[path] = scope, flags, row, verify._stamp(path.lstat())
    _require(
        len(rows)
        == sum(len(json.loads(raw)["artifacts"]) for raw in manifests.values())
        == 13,
        "matrix",
    )
    return cli, manifests, rows


def launch(cwd, *command, data=None, statuses=(0,)):
    result = subprocess.run(
        command,
        check=False,
        cwd=cwd,
        input=data,
        capture_output=True,
        timeout=90,
        env={
            "PATH": "/usr/bin:/bin",
            "LC_ALL": "C",
            "HOME": str(cwd),
            "TMPDIR": str(cwd),
            "SSH_ASKPASS_REQUIRE": "never",
        },
    )
    _require(result.returncode in statuses, "exit")
    return result.stdout


def sign(work, manifests):
    """One disposable signer. Destroy its private key before running either CLI."""
    with TemporaryDirectory(dir=work) as directory:
        root = Path(directory)
        ssh = "/usr/bin/ssh-keygen"
        launch(
            root, ssh, "-q", "-t", "ed25519", "-N", "", "-C", "qa-only", "-f", "signer"
        )
        public = _read(root / "signer.pub", 1024)
        fingerprint = (
            launch(root, ssh, "-lf", "signer.pub", "-E", "sha256").decode().split()[1]
        )
        proofs = {
            scope: launch(
                root,
                ssh,
                "-Y",
                "sign",
                "-n",
                receive.NAMESPACE,
                "-f",
                "signer",
                "-O",
                "hashalg=sha512",
                data=raw,
            )
            for scope, raw in manifests.items()
        }
    _require(not root.exists() and len(set(proofs.values())) == 2, "signatures")
    receive._write(work / "trial.pub", public)
    headers = {}
    for scope, raw in manifests.items():
        headers[scope] = receive.authorize(raw, proofs[scope], public, fingerprint)
        receive._write(work / (scope + ".sig"), proofs[scope])
    return fingerprint, headers


def snapshot(root):
    """Compare identities, permissions and modification times, ignoring only reads."""
    return {
        path.relative_to(root): verify._stamp(path.lstat()) for path in root.rglob("*")
    }


def private(folder):
    for path in (folder, *folder.rglob("*")):
        info = path.lstat()
        _require(
            not info.st_mode & 0o077
            and (
                stat.S_ISDIR(info.st_mode)
                or stat.S_ISREG(info.st_mode)
                and info.st_nlink == 1
            ),
            "permissions",
        )


def inspect(root, header, row):
    receive._directory(root, receive.HEAD | {"artifacts"}, "artifacts")
    receive._directory(root / "artifacts", {row["name"]})
    _require(
        all(_read(root / name, 32 << 10) == raw for name, raw in header.items()),
        "header",
    )
    verify._check_content(root / "artifacts" / row["name"], row)


@contextmanager
def substitute(path, data=None, *, link=False):
    """Temporarily replace only a disposable copy, restoring the original inode."""
    saved = path.with_name("saved-" + path.name)
    # Keep the saved file outside the entire received tree: an extra name
    # must not be the reason a link or a crossed signature is rejected.
    saved = next(p for p in path.parents if p.name == "case") / saved.name
    path.rename(saved)
    try:
        if link:
            path.symlink_to(saved)
        elif data is not None:
            receive._write(path, data)
        yield
    finally:
        path.unlink(missing_ok=True)
        saved.rename(path)


def extended_refusals(
    scope, flags, headers, stage, receive_cmd, reject, fp, sent, copy, row
):
    """Mix two valid signatures from the same key. The receiver must bind them to the chosen task."""
    other = "server" if scope == "classroom" else "classroom"
    wrong = "SHA256:" + ("B" if fp[7] == "A" else "A") + fp[8:]
    reject("stage_cross_signature", stage(proof=other))
    reject("stage_wrong_fingerprint", stage(fingerprint=wrong))
    reject("stage_existing_output", stage(dest=sent))
    reject("receiver_existing_output", receive_cmd(dest=copy))
    reject("receiver_inside_source", receive_cmd(dest=sent / "nested"))
    reject("receiver_wrong_fingerprint", receive_cmd(fingerprint=wrong))
    reject(
        "receiver_two_selectors",
        receive_cmd(select=(*flags, "--" + other, "standard", "ubuntu-amd64")),
        statuses=(1, 2),
    )
    reject(
        "receiver_cross_folder",
        receive_cmd(select=("--" + other, "standard", "ubuntu-amd64")),
    )
    if flags[0] == "--update":
        reject(
            "receiver_install_for_update",
            receive_cmd(select=("--server", "standard", "ubuntu-amd64")),
        )
    else:
        reject(
            "receiver_wrong_edition", receive_cmd(select=(flags[0], "google", flags[2]))
        )
        reject(
            "receiver_wrong_target",
            receive_cmd(select=(flags[0], flags[1], "ubuntu-arm64")),
        )
        reject("receiver_update_for_install", receive_cmd(select=("--update",)))
    with substitute(sent / "delivery.json.sig", headers[other]["delivery.json.sig"]):
        reject("receiver_cross_signature", receive_cmd())
        with substitute(sent / "delivery.json", headers[other]["delivery.json"]):
            reject("receiver_cross_signed_pair", receive_cmd())
    with substitute(sent / "delivery.json", headers[scope]["delivery.json"] + b" "):
        reject("receiver_manifest_change", receive_cmd())
    with substitute(sent / "publisher.pub"):
        reject("receiver_no_publisher", receive_cmd())
    artifact = sent / "artifacts" / row["name"]
    for label, path in (
        ("file", artifact),
        ("folder", artifact.parent),
        ("proof", sent / "delivery.json.sig"),
    ):
        with substitute(path, link=True):
            reject("receiver_link_" + label, receive_cmd())
    extra = sent / "artifacts/unexpected.zip"
    receive._write(extra, b"extra")
    reject("receiver_extra_artifact", receive_cmd())
    extra.unlink()
    alias = sent.parent / "hardlink"
    os.link(artifact, alias)
    reject("receiver_hardlink", receive_cmd())
    alias.unlink()


def one(work, media, folder, fp, headers, scope, flags, row, refused, number=55):
    sent, copy, rejected = folder / "sent", folder / "copy", folder / "refused"
    header = headers[scope]

    def stage(dest=rejected, proof=scope, fingerprint=fp):
        return (
            *PYTHON,
            STAGE,
            "stage",
            "--release",
            str(number),
            "--media",
            media,
            *flags,
            "--output",
            dest,
            "--signature",
            work / (proof + ".sig"),
            "--public-key",
            work / "trial.pub",
            "--fingerprint",
            fingerprint,
        )

    def command(dest=rejected, source=sent, select=flags, fingerprint=fp):
        mode = ("--check",) if dest is None else ("--output", dest)
        return (
            *PYTHON,
            work / CLI,
            *select,
            "--received",
            source,
            "--fingerprint",
            fingerprint,
            *mode,
        )

    def reject(case, invocation, statuses=(1,)):
        before = snapshot(folder)
        launch(work, *invocation, statuses=statuses)
        _require(
            snapshot(folder) == before and not os.path.lexists(rejected), "residue"
        )
        refused[case] += 1

    staged = json.loads(
        launch(work, *stage(dest=sent)), object_pairs_hook=verify._unique
    )
    _require(
        staged["artifact"] == row["name"]
        and staged["release"] == catalog.version(number)
        and staged["signature_verified"] is True
        and staged["production_approved"] is False
        and staged["manifest_sha256"] == INVENTORIES[number][scope],
        "stage",
    )
    private(sent)
    inspect(sent, header, row)
    before = snapshot(sent)
    launch(work, *command(dest=None))
    launch(work, *command(dest=copy))
    _require(snapshot(sent) == before, "source")
    private(copy)
    receive._directory(copy, {"receipt.json", "verified"}, "verified")
    record = json.loads(
        _read(copy / "receipt.json", 8192), object_pairs_hook=verify._unique
    )
    _require(
        record["schema"] == "autograde.institution-receipt.v1"
        and record["release"] == catalog.version(number)
        and record["signature_verified"] is True
        and record["receipt_signed"] is False
        and record["production_approved"] is False
        and record["manifest_sha256"] == INVENTORIES[number][scope]
        and record["signature_sha256"] == digest(header["delivery.json.sig"])
        and record["signer_fingerprint"] == fp
        and record["artifacts"] == [{k: v for k, v in row.items() if k != "chunks"}],
        "receipt",
    )
    saved = copy / "verified"
    inspect(saved, header, row)
    before = snapshot(folder)
    launch(work, *command(dest=None, source=saved))
    _require(snapshot(folder) == before, "check_mutated")
    if flags[1:] in ((), ("standard", "ubuntu-amd64")):
        extended_refusals(
            scope, flags, headers, stage, command, reject, fp, sent, copy, row
        )
    # Force a failure in the final chunk, after the receiver has already
    # streamed all earlier chunks. An old receipt cannot authorize changed bytes.
    path = saved / "artifacts" / row["name"]
    with path.open("r+b") as f:
        f.seek(-1, 2)
        last = f.read(1)
        f.seek(-1, 2)
        f.write(bytes([last[0] ^ 1]))
    reject("receiver_same_size_damage", command(source=saved))
    with path.open("r+b") as f:
        f.seek(-1, 2)
        f.write(last)
    launch(work, *command(dest=None, source=saved))
    inspect(sent, header, row)
    _require(set(folder.iterdir()) == {sent, copy}, "residue")


def exercise(args):
    _require(
        __debug__
        and sys.version_info[:2] == (3, 12)
        and sys.flags.isolated
        and sys.flags.no_site
        and sys.dont_write_bytecode
        and sys.platform == "darwin"
        and os.getuid() == os.geteuid() != 0,
        "host",
    )
    _require(
        all(
            p.is_dir()
            and p.resolve(strict=True) == p
            and not args.output.is_relative_to(p)
            for p in (args.media, args.tool)
        ),
        "paths",
    )
    cli, manifests, rows = inputs(args)
    refused = Counter()
    with receive.destination(args.output, args.media) as dest:
        with TemporaryDirectory(dir=dest) as temp:
            work = Path(temp)
            receive._write(work / CLI, cli)
            fp, headers = sign(work, manifests)
            baseline = snapshot(work)
            for path, (scope, flags, row, stamp) in rows.items():
                with TemporaryDirectory(dir=work) as scratch:
                    folder = Path(scratch) / "case"
                    folder.mkdir(mode=0o700)
                    one(
                        work,
                        args.media,
                        folder,
                        fp,
                        headers,
                        scope,
                        flags,
                        row,
                        refused,
                        args.release,
                    )
                _require(
                    snapshot(work) == baseline and verify._stamp(path.lstat()) == stamp,
                    "original",
                )
                verify._check_content(path, row)
        _require(
            not list(dest.iterdir()) and _read(args.tool / CLI, 2 << 20) == cli,
            "cleanup",
        )
        summary = {
            "schema": f"autograde.classroom{args.release}.receipt-cli.v1",
            "release": catalog.version(args.release),
            "platform": sys.platform,
            "python": "3.12",
            "receiver_sha256": args.sha256,
            "manifest_sha256": INVENTORIES[args.release],
            "synthetic_signer": True,
            "private_key_removed_before_stage": True,
            "publisher_verified": False,
            "production_approved": False,
            "redistribution_approved": False,
            "artifacts": len(rows),
            "staged": len(rows),
            "verified_copies": len(rows),
            "rechecked_after_repair": len(rows),
            "permissions_checked": True,
            "originals_unchanged": True,
            "failures_cleaned": True,
            "refused": dict(refused),
            "refusals": sum(refused.values()),
            "passed": True,
            "files": {
                path.name: row["sha256"] for path, (_, _, row, _) in rows.items()
            },
        }
        receive._write(
            dest / "summary.json",
            (json.dumps(summary, indent=2, sort_keys=True) + "\n").encode(),
        )
    return {
        "passed": True,
        "artifacts": len(rows),
        "refusals": summary["refusals"],
        "production_approved": False,
    }


if __name__ == "__main__":
    os.umask(0o077)
    parser = verify._Parser(description=__doc__, allow_abbrev=False)
    for name in ("media", "tool", "output"):
        parser.add_argument("--" + name, type=_cli_path, required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--release", type=int, choices=tuple(INVENTORIES), default=55)
    try:
        print(json.dumps(exercise(parser.parse_args())))
    except (KeyboardInterrupt, Exception):  # noqa: BLE001 - keep paths and signatures private
        parser.exit(
            1,
            "수령 도구 시험 중단 · Python 버전, 원본 자료와 지문, 새 출력 폴더를 확인하세요.\n",
        )
