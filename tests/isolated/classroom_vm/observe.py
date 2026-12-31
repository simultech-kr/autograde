"""Reproduce the .45/.46 local VM comparison. No student code or credentials are collected.

--prepare copies the reviewed guest scripts to a new private folder. Run
prepare.sh and run.sh there. --summarize accepts three completed VM output
directories in order (.45 workers4, .46 workers4, .46 workers8).
"""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import sha256
import json
from math import ceil
import os
from pathlib import Path
import re
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parents[2]))

from scripts import field_briefing, build_fast_classroom_room

ZIP = {45: build_fast_classroom_room.PRIOR, 46: "1e290ca6ab17381f7fa5769d34afab264b7758e639a520d87730d881b6730ff2"}
FILES = ("ag-trial", "ag-init", "prepare.sh", "run.sh", "assemble", "boot.swift")
# ag-trial also accepts .48 and .49 media. The .45/.46 comparison still uses only ZIP above.
OBSERVER = "01fcf7926c81bc0602b4912c9dc69c73c869ffb7e16f53faad5d0dfcebaefecb"


def observed_guest():
    # Only the disposable trial logger changes. The server files, test runner
    # and command arguments are untouched, including the polling interval.
    source = (HERE / "ag-trial").read_text(encoding="utf-8")
    before = '    python3.12 -ISB room.zip '
    after = '    test -z "$(docker ps -aq)"\n'
    assert source.count(before) == source.count(after) == 1
    observer = """    docker events --filter type=container --filter event=create --filter event=start --filter event=die --filter event=destroy --format '{{.TimeNano}} {{.Actor.ID}} {{.Action}}' > "$HOME/$edition.events" &
    observe=$!
"""
    finish = """    if kill -0 "$observe" 2>/dev/null; then
      kill "$observe" || :
      wait "$observe" || :
    fi
    sed "s/^/ENGINE $edition /" "$HOME/$edition.events"
    wc -l "$HOME/$edition.events"
"""
    data = source.replace(before, observer + before).replace(after, after + finish).encode()
    if sha256(data).hexdigest() != OBSERVER:
        raise ValueError("Re-check the VM guest script before recording new measurements.")
    return data


def sources():
    return {name: observed_guest() if name == "ag-trial" else (HERE / name).read_bytes() for name in FILES}


def prepare(folder):
    scripts = sources()
    folder.mkdir(mode=0o700)
    guest, boot = folder / "classroom_vm", folder / "bicycle_vm"
    guest.mkdir()
    boot.mkdir()
    for name, raw in scripts.items():
        (guest / name).write_bytes(raw)
    (boot / "boot.entitlements").write_bytes((HERE.parent / "bicycle_vm/boot.entitlements").read_bytes())


def _stats(values):
    ordered = sorted(values)
    return dict(n=len(ordered), median=round(median(ordered), 3),
                p95=round(ordered[ceil(.95 * len(ordered)) - 1], 3), max=round(ordered[-1], 3))


def events(log, edition):
    """Aggregate in-guest events, counting and excluding incomplete/out-of-order lifecycles."""
    grouped = defaultdict(dict)
    for line in log.splitlines():
        if not line.startswith("ENGINE " + edition + " "):
            continue
        match = re.fullmatch(r"ENGINE " + edition + r" ([0-9]{18,20}) ([a-f0-9]{64}) (create|start|die|destroy)", line)
        if not match:
            raise ValueError("Malformed Docker event")
        stamp, key, action = match.groups()
        if action in grouped[key]:
            raise ValueError("Repeated Docker event")
        grouped[key][action] = int(stamp)
    fields = ("create", "start", "die", "destroy")
    complete = [tuple(row[f] for f in fields) for row in grouped.values() if len(row) == 4]
    ordered = sorted(row for row in complete if tuple(sorted(row)) == row)
    if not ordered:
        raise ValueError("No complete container lifecycles observed")
    totals = Counter(action for row in grouped.values() for action in row)
    result = dict(containers=len(grouped), events=dict(totals), ordered_completions=len(ordered),
                  partial_records=len(grouped) - len(complete), out_of_order=len(complete) - len(ordered),
                  scope="whole_guest_edition_including_preflight_and_single_user_checks")
    for a, b in ((0, 1), (1, 2), (2, 3), (0, 3)):
        result[f"{fields[a]}_to_{fields[b]}_ms"] = _stats((row[b] - row[a]) / 1e6 for row in ordered)
    # Batches are based on observed idle gaps and are not individual submission timings.
    groups = []
    end = start = ordered[0][0]
    count = 0
    for created, _, _, destroyed in ordered:
        if created - end > 1_000_000_000:
            groups.append(dict(duration_seconds=round((end - start) / 1e9, 3), containers=count,
                               idle_after_seconds=round((created - end) / 1e9, 3)))
            start, count = created, 0
        count += 1
        end = max(end, destroyed)
    groups.append(dict(duration_seconds=round((end - start) / 1e9, 3), containers=count, idle_after_seconds=None))
    result["batches_separated_by_over_one_idle_second"] = groups
    return result


def report(folder, version, workers):
    log = (folder / "guest.log").read_text(errors="replace")
    assert (folder / "SHA256SUMS").read_text().strip() == f"{ZIP[version]}  room.zip"
    assert "FINISHED\n[VM] trial result 0\n0\n[VM] complete" in log and "STOP" in log
    assert "Linux aarch64" in log and "Python 3.12.3" in log and "v26.15.1" in log
    assert "Docker version 29.1.3" in log and "Linux 6.8.0-163-generic aarch64" in log
    assert log.index(f"START standard workers={workers}") < log.index(f"START google workers={workers}")
    assert set(re.findall(r"R10\.49\.(\d+)", log)) == {str(version)}
    runs = []
    for edition in ("standard", "google"):
        raw = (folder / edition / "report.json").read_bytes()
        pin = sha256(raw).hexdigest()
        assert pin in log and sha256((folder / edition / "RESULT.html").read_bytes()).hexdigest() in log
        row = json.loads(raw)
        assert field_briefing.identity(row, target=version) == (edition, "aarch64", workers)
        assert row["synthetic"] and row["passed"] and not row["production_approved"]
        run, = row["runs"]
        assert run["passed"] and all(run["checks"].values()) and run["scenario"] == "fresh"
        info = run["web_capacity"]
        assert info["web_submissions"] == info["portal_results"] == info["submissions"] == 40
        assert info["replays"] == 8 and info["improved"] == info["regressed"] == 10
        assert info["previous_verified"] == info["verified_logouts"] == info["restore"]["verified_latest"] == 20
        assert info["guidance"]["acknowledged"] == info["practice_downloads"] == 20
        assert info["restore"]["other_student_denied"] == info["restore"]["stale_denied"] == info["cross_student_denials"] == 1
        assert info["verified_exports"] == 2 and info["ide_claims"] == 0
        keep = ("kit_sha256", "runner_sha256", "image_sha256", "started_utc", "os", "arch", "python")
        entry = dict(edition=edition, workers=workers, report_sha256=pin, accepted=info["submissions"],
                     confirmed=info["portal_results"], replays=info["replays"], retries=info["retries"],
                     phases={}, events=events(log, edition), **{k: row[k] for k in keep})
        for name in ("first", "final"):
            phase = run["phases"][name]
            assert phase["submissions"] == 20 and phase["receipt_to_publication_seconds"] == info[name+"_result_seconds"]
            visible = info[name+"_visible_seconds"]
            entry["phases"][name] = dict(**phase, request_to_receipt_seconds=info[name+"_receipt_seconds"],
                                         request_to_visible_seconds=visible, all_at_most_30_seconds=visible["max"] <= 30)
        runs.append(entry)
    return dict(field_zip_sha256=ZIP[version], runs=runs)


def summarize(old, four, eight):
    groups = {"stock-4": report(old, 45, 4), "candidate-4": report(four, 46, 4), "candidate-8": report(eight, 46, 8)}
    pairs = []
    attempted = confirmed = replays = waves = over = 0
    for a, b, c in zip(*(g["runs"] for g in groups.values()), strict=True):
        for name in ("os", "arch", "python", "image_sha256", "edition"):
            assert a[name] == b[name] == c[name]
        for row in (b, c):
            attempted += row["accepted"]
            confirmed += row["confirmed"]
            replays += row["replays"]
            waves += 2
            over += sum(not p["all_at_most_30_seconds"] for p in row["phases"].values())
        for stage in ("first", "final"):
            prior, current, other = [r["phases"][stage]["request_to_visible_seconds"]["max"] for r in (a, b, c)]
            pairs.append(dict(edition=a["edition"], phase=stage, stock4_max_seconds=prior,
                              candidate4_max_seconds=current, candidate8_max_seconds=other,
                              stock4_minus_candidate4_seconds=round(prior - current, 3)))
    return dict(synthetic=True, external_authentication=False, production_approved=False,
                guest_clean_shutdowns=3, containers_remaining=0, temporary_classes_removed=True,
                guest=dict(kernel="Linux 6.8.0-163-generic aarch64", node="26.15.1", docker="29.1.3",
                           vcpu=8, memory_gib=8, external_network=False, host_mounts=False, host_engine=False,
                           worker_counts_per_fresh_boot={"stock": [4], "candidate": [4, 8]},
                           installation_order=["standard", "google"],
                           observer="Docker event stream only. Each edition includes individual probes and cohort waves. "
                                    "Only timings in the phase table are restricted to 20 students.",
                           script_hashes={k: sha256(v).hexdigest() for k, v in sources().items()}),
                candidate_totals=dict(attempted=attempted, confirmed=confirmed, replays=replays, waves=waves,
                                      waves_over_30_seconds=over),
                paired_maxima=pairs, measurements=groups)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without optimization")
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--prepare", type=Path, help="new private output folder")
    mode.add_argument("--summarize", metavar=("OLD_4", "NEW_4", "NEW_8"), type=Path, nargs=3)
    opts = parser.parse_args()
    os.umask(0o077)
    if opts.prepare:
        prepare(opts.prepare)
    else:
        print(json.dumps(summarize(*opts.summarize), indent=2))
