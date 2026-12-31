"""Ubuntu 24.04 Python 수업 서버 교체 점검. 설치, 시작, 실제 복원은 수행하지 않습니다."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys

if __package__:
    from . import relocation as base, transfer_content
    from ..ubuntu_boot import portal_boot as boot, reboot_check as reports
else:
    import relocation as base
    import transfer_content
    import portal_boot as boot
    import reboot_check as reports

require = base.require
HEX = re.compile("[0-9a-f]{64}")
NAMES = ("receipts", "results", "published")
STEPS = {"source": "target", "target": "restore", "restored": "private_lesson"}
ERRORS = {**base.ERRORS,
    "release": "설치 원본, 기관 ID, Python 기관판과 로그인 방식을 확인하세요.",
    "owner": "Ubuntu 24.04의 설치 계정으로 /usr/bin/python3.12 -ISB 명령을 사용하세요.",
    "clock": "백업 시각이 현재 서버 시각보다 늦습니다. 두 장비의 시각과 동기화 상태를 확인한 뒤 다시 점검하세요.",
    "engine": "이 장비의 Docker, 채점 이미지 지문과 CPU를 확인하세요.",
    "service": "자동 시작을 해제하고 서비스를 중지하세요. 설치 계정에서 systemctl show 결과를 확인하세요.",
    "machine": "원본과 다른 장비에서 대상 점검을 실행하세요. 복원 후에는 대상 점검을 한 장비에서 진행하세요.",
    "stage": "원본은 설치 완료, 대상은 빈 복원 대기, 복원 직후에는 같은 백업의 복원 완료 기록이 필요합니다.",
    "report": "설치 경로 밖의 전용 폴더(700)와 새 기록 이름을 지정하세요. 이전 기록(600)과 별도 보관한 지문도 확인하세요.",
    "settings": "기관 설정과 설치 직후 설정을 대조하세요. 중단된 갱신이나 복원 잠금은 운영 담당자와 확인하세요.",
    "access": "복원한 수업 정보와 이전 로그인·수령 코드 폐기를 확인하지 못했습니다. 서비스를 열지 마세요.",
}


def digest(value):
    return sha256(base.canonical(value)).hexdigest()


def machine(pin):
    value = Path("/etc/machine-id").read_text("ascii").strip()
    require(re.fullmatch("[0-9a-f]{32}", value) and int(value, 16), "machine")
    # Different transfers should not share a stable host identifier.
    return digest(["autograde-transfer-v1", pin, value])


def stopped(unit):
    try:
        job = subprocess.run(["/usr/bin/systemctl", "show", unit,
                              "--property=LoadState,ActiveState,MainPID,UnitFileState"],
                             stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20,
                             env={"PATH": "/usr/bin:/bin", "LANG": "C"}, cwd="/")
        pairs = [line.split("=", 1) for line in job.stdout.splitlines()]
        fields = dict(pairs)
        require(job.returncode == 0 and len(pairs) == len(fields)
                and fields.get("ActiveState") == "inactive" and fields.get("MainPID") == "0"
                and (fields.get("LoadState"), fields.get("UnitFileState", "")) in
                {("loaded", "disabled"), ("not-found", "")}, "service")
    except (OSError, ValueError, subprocess.SubprocessError):
        raise base.Stop("service") from None


def site(root, pending, unit):
    """Check installed code before invoking the existing offline operations."""
    stopped(unit)
    for path in (root, root / "data", root / "run"):
        boot.private(path, directory=True)
    require(not os.path.lexists(root / "run/upgrade.json"), "settings")
    if pending:
        require(not any((root / "data").iterdir()) and not any(
            os.path.lexists(root / "run" / k) for k in ("control.sock", "supervisor.lock")), "stage")
    state = json.loads(boot.load(root / "installation.json", 4 << 20))
    require(state.get("status") == ("restore-pending" if pending else "installed")
            and state.get("for_restore", False) is pending, "stage")
    try:
        key, manifest = boot.approved_source(root)
        release, edition = boot.MANIFESTS[key]
        require(state["source_manifest"] == manifest, "release")
        # One installed server per isolated invocation. Do not read compiled caches.
        sys.pycache_prefix = "/dev/null"
        sys.path.insert(0, str(root / "source/scripts/deploy"))
        try:
            import deploy
            profile = deploy.load_profile(root / "deployment.json")
            require(profile["install_dir"] == str(root) and profile["platform"] == "ubuntu"
                    and profile["deployment"] == "institution" and profile["http_server"] == "uvicorn-asgi"
                    and profile["instructor_assignment_languages"] == "python"
                    and profile.get("google_client_enabled", False) is (edition == "google")
                    and state["release_id"] == profile["installation_id"] + "-" + key[:16], "release")
            require(deploy.installed(profile, allow_pending=True) == (root, state), "release")
            require(deploy.status(root).get("running") is False, "stopped")
            deploy._check_installed_copy(root, profile, state, manifest)
            expected = deploy.render_installation(profile, root / "source", root)["pilot.csv"]
        finally:
            sys.path.pop(0)
    except (boot.Problem, OSError, ImportError, ValueError, KeyError, RuntimeError):
        raise base.Stop("release") from None
    csv = boot.load(root / "pilot.csv")
    require(csv == expected.encode() if pending else
            boot.fixed_settings(csv.decode("utf-8-sig")) == boot.fixed_settings(expected), "settings")
    try:
        image = profile["runner_image"]
        cpu = {"aarch64": "arm64", "x86_64": "amd64"}[platform.machine()]
        require(re.fullmatch(r".+@sha256:[0-9a-f]{64}", image)
                and deploy._runner_platform(state["binaries"]["docker"], image) == "linux/" + cpu, "engine")
    except (KeyError, OSError, RuntimeError, ValueError, subprocess.SubprocessError):
        raise base.Stop("engine") from None
    rubrics = profile.get("instructor_rubric_web_enabled", False)
    require(type(rubrics) is bool, "settings")
    return dict(release=release, edition=edition, cpu=cpu, rubrics=rubrics,
                configuration=digest([str(root), state["release_id"], key, image, rubrics])), state["release_id"]


def counts(verified, trial, rubrics):
    require(trial.get("snapshot_id") == verified["snapshot_id"] and trial.get("services_started") is False
            and trial.get("restored") is False and trial.get("offline_checks_passed") is True
            and trial.get("access_review_required") is False, "history")
    checks = trial["checks"]
    histories = ["submission", "identity", "closure"]
    if rubrics or any(k.startswith("rubric_") for row in (verified["checks"], checks) for k in row):
        histories.append("rubric")
    require(all(checks.get(k + "_history_compared") is True for k in histories), "history")
    result = {}
    for name in NAMES:
        row = trial["submission_comparison"][name]
        require(all(type(row[k]) is int for k in ("backup", "reference", "missing", "extra", "changed"))
                and row["backup"] >= 0 and row["reference"] == row["backup"]
                and all(row[k] == 0 for k in ("missing", "extra", "changed")), "history")
        result[name] = row["backup"]
    return result


def link(phase, previous, current):
    if phase == "source":
        require(previous is None, "report")
        return
    earlier = "source" if phase == "target" else "target"
    require(type(previous) is dict and previous.get("phase") == earlier and set(previous) == set(current), "report")
    for name in ("origin", "machine", "source_check"):
        require(type(previous[name]) is str and HEX.fullmatch(previous[name]), "report")
    require((previous["origin"] == previous["machine"]) is (earlier == "source")
            and previous["origin"] != current["machine"]
            and (previous["machine"] == current["machine"]) is (earlier == "target"), "machine")
    current["origin"] = previous["origin"]
    if phase == "restored":
        # SQLite session revocation intentionally changes the restored tree.
        current["source_check"] = previous["source_check"]
    require(base.canonical(previous) == base.canonical(dict(current, phase=earlier, machine=previous["machine"])), "copy")


def check_clock(marker):
    try:
        created = datetime.fromisoformat(marker["last_success_at"])
        require(created.tzinfo is not None, "stage")
        require(created <= datetime.now(timezone.utc), "clock")
    except (ValueError, TypeError, KeyError):
        raise base.Stop("stage") from None


def inspect(args, previous, unit):
    pending = args.phase == "target"
    root, archive = base.physical(args.root), base.physical(args.archive)
    ref = base.physical(args.reference) if pending else root / "data"
    require(ref.is_dir() and not archive.is_relative_to(root) and not archive.is_relative_to(ref)
            and (not pending or not ref.is_relative_to(root) and not root.is_relative_to(ref)), "layout")
    for path in (args.report, args.previous):
        if path is not None:
            require(path.is_absolute() and not path.is_relative_to(root) and not path.is_relative_to(ref), "report")
    boot.private(archive)
    boot.private(ref, directory=True)
    pin = args.sha256
    def stamps():
        return [base.stamp(p.lstat()) for p in (archive, root / "installation.json",
                                               root / "deployment.json", root / "pilot.csv")]
    before = stamps()
    require(HEX.fullmatch(pin) and base.read_file(archive) == pin, "archive")
    settings, release_id = site(root, pending, unit)
    host = machine(pin)
    source_check, files = base.inventory(ref, root / "data", release_id, settings["rubrics"], pin)
    marker = base.read_file(ref / ".operations/backup-status.json", metadata=True)
    check_clock(marker)
    verified = base.command(root, "verify-backup", archive, "--sha256", pin)
    snapshot = verified.get("snapshot_id")
    require(verified.get("release_id") == release_id and verified.get("source_root") == str(root / "data")
            and type(snapshot) is str and re.fullmatch("[0-9]{8}T[0-9]{6}Z-[a-f0-9]{12}", snapshot), "backup")
    require(marker.get("snapshot_id") == snapshot and marker.get("last_success_at") == verified["created_at"] and
            marker.get("status") == ("restored" if args.phase == "restored" else "verified"), "stage")
    trial = base.command(root, "rehearse-restore", archive, "--sha256", pin, "--compare-data-root", ref)
    totals = counts(verified, trial, settings["rubrics"] or (ref / "rubric-catalog.sqlite3") in files)
    try:
        content = transfer_content.audit(ref, args.phase == "restored")
    except ValueError:
        raise base.Stop("access" if args.phase == "restored" else "history") from None
    record = dict(schema=1, phase=args.phase, installation=settings, archive=pin, source_check=source_check, content=content,
                  machine=host, origin=host, counts=totals, production_approved=False)
    link(args.phase, previous, record)
    require(site(root, pending, unit) == (settings, release_id) and machine(pin) == host
            and base.read_file(archive) == pin and base.index(ref) == files and stamps() == before, "changed")
    return record


def run(args):
    try:
        _, unit = boot.owner()
    except boot.Problem:
        raise base.Stop("owner") from None
    require((args.reference is not None) == (args.phase == "target")
            and (args.previous is not None) == (args.previous_sha256 is not None) == (args.phase != "source"), "report")
    previous = None
    try:
        if args.previous is not None:
            with reports.directory(args.previous) as handle:
                raw = reports.read_private(handle)
            require(sha256(raw).hexdigest() == args.previous_sha256, "report")
            previous = json.loads(raw)
        with reports.directory(args.report) as target:
            reports.unused(target)
            try:
                record = inspect(args, previous, unit)
            except OSError:
                raise base.Stop("layout") from None
            raw = reports.encode(record)
            reports.write_new(target, raw)
    except (reports.Problem, OSError):
        raise base.Stop("report") from None
    return dict(ok=True, phase=args.phase, next=STEPS[args.phase], counts=record["counts"],
                release=record["installation"]["release"], edition=record["installation"]["edition"],
                report_sha256=sha256(raw).hexdigest(), running=False, production_approved=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("phase", choices=tuple(STEPS), help="source 원본, target 빈 교체 서버, restored 복원 직후")
    for name, help_text in (("root", "설치 폴더"), ("archive", "중지 후 만든 백업"), ("report", "새 점검 기록")):
        parser.add_argument("--" + name, type=Path, required=True, help=help_text + " 절대 경로")
    parser.add_argument("--sha256", required=True, help="백업 시 따로 보관한 SHA-256")
    parser.add_argument("--reference", type=Path, help="target에서만 원본의 최신 data 사본")
    parser.add_argument("--previous", type=Path, help="직전 단계의 점검 기록")
    parser.add_argument("--previous-sha256", help="직전 단계에서 따로 보관한 report_sha256")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        print(json.dumps(run(args), sort_keys=True))
        return 0
    except base.Stop as exc:
        code = exc.args[0]
    except boot.Problem:
        code = "layout"
    except (OSError, ValueError, TypeError, KeyError, RecursionError, RuntimeError, AttributeError, subprocess.SubprocessError):
        code = "unavailable"
    print(json.dumps(dict(ok=False, error=code, message=ERRORS[code]), ensure_ascii=False))
    return 1


if __name__ == "__main__":
    sys.exit(main())
