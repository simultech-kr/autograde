"""Stage and boot one offline ARM64 account release QA pair, or recheck both receipts."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
from io import BytesIO
import os
from pathlib import Path
import sys
import tarfile
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE), str(ROOT)]

import fast_update as vm
from practice import run
from accounts_verify import DEPLOY, INPUTS, verify
from scripts.delivery_signature.verify import _regular
from scripts.portal_update import account_release as current, fit_release as prior
from scripts.qa_files import _cli_path, _read, _require

TESTS = (*vm.TESTS, "check_setup_first_class", "operations_round_trip", "check_menu_fit_assets",
         "check_account_release", "check_installed_accounts", "check_operations_switch")
SCRIPTS = (*vm.SCRIPTS, "qa_files", "delivery_signature/verify", "build_python_acceptance",
           "maintenance_notices", "prepare_offline_classroom", "portal_setup/driver", "portal_setup/host",
           *("portal_update/" + module for module in (
               "release", "next_release", "lab_release", "ux_release", "ops_release", "menu_release",
               "access_release", "fit_release", "account_release")))


def checked(path, pin, limit):
    blob = _read(path, limit)
    _require(sha256(blob).hexdigest() == pin, f"Unrecognized input {path.name}")
    return blob


SESSION_DEPLOY = "e015ea49353f576115b03fa2aab8e2dae2daa193d9f5a7dca92ba20aed02061b"
BOARD_DEPLOY = "0edee8d2916201f463581332c0a4f242397db4ff215f5cdd1536f0d4adfa01bf"
EXERCISES = {55: "check_account_release", 56: "check_start_release", 57: "check_seat_release",
             58: "check_operations_release", 59: "check_mac_refresh_release"}
ARM_EXERCISES = {**EXERCISES, 60: "check_mac_field_release", 61: "check_ubuntu_ide_release"}
IDE_DEPLOY = "ffc60746a93df633649e6bdc105605b9c75021292faffee98bdd368bc3429e31"
IDE_ACCEPTANCE = "cc4dfabf605ef83f789cdbf45636d84eecea3c32cf6acd612ea911b394d39bd3"
FIELD_DEPLOY = "fb7799e89461b545b0d449eb745c9fb985b8f1f6775c40c01b7ecf7b11f8ccca"
FIELD_ACCEPTANCE = "164a90ccc5ca4ecede0e91e489b6212cdf704cce738cdcb0c55b08ab4a04448e"


# Only for regenerating the byte-exact historical VM test input in memory.
# These zero-based [start, stop) line spans are specific to RETRY_DEPLOY.
# They compare the reviewed installer with the .61 QA source. A different
# checkout needs its own reviewed delta, even for a whitespace-only change.
RETRY_DEPLOY = "3437995c75f932004908acbd701da6f3a3851607705339960256352f457358b9"
_RETRY_QA_DELTA = (
    # Imports and source inventory.
    (9, 10, b'from contextlib import contextmanager\n'),
    (38, 39,
     b'from deployment_config import ASGI_STOP_TIMEOUT, load_profile, render_installation, '
     b'RUNTIME_DIRECTORIES\n'),
    (40, 47, b''),
    (366, 367,
     b'BOOTSTRAP_FILES = frozenset(Path(name).name for name in UPGRADE_FILES) | '
     b"frozenset({'deploy.py', 'deployment_config.py', 'supervisor.py', 'upgrade_schema.py',\n"),
    (423, 425, b'import sys\n'),
    (431, 440, b''),
    (444, 479, b''),
    (593, 594, b''),
    (595, 609, b''),
    (612, 622, b''),
    (644, 648,
     b'COURSE_FEATURE_MODULES = frozenset().union(*(group for _, _, group in _COURSE_FEATURES))\n'),
    # Service generation and runtime checks.
    (1174, 1175, b'def service_files(root, profile):\n'),
    (1189, 1189, b"    write_private(root / 'services/autograde.service', unit)\n"),
    (1198, 1203,
     b"    write_private(root / 'services/autograde.plist', plistlib.dumps(launch).decode())\n"),
    (1220, 1230, b''),
    (1290, 1297,
     b"    execute([py, '-I', '-c', PORTAL_CHECK, root / 'pilot.csv', profile.get('http_server', "
     b"'builtin-pilot')])\n"),
    (1323, 1323, b"        record = json.loads((root / 'installation.json').read_bytes())\n"),
    (1324, 1327,
     b"        if (record.get('status') != 'preparing' or out.resolve(strict=True) != out\n"
     b"                or not out.is_dir() or record.get('source_manifest') != source_files(source)):\n"),
    (1328, 1329, b''),
    (1341, 1345, b''),
    # Install transaction and generated settings.
    (1439, 1560, b'def install(profile, source):\n'),
    (1566, 1567, b'    if any(p.is_symlink() for p in [root, *root.parents]):\n'),
    (1573, 1575,
     b"        if (root / 'deployment.json').is_symlink() or json.loads((root / "
     b"'deployment.json').read_text()) != profile:\n"),
    (1576, 1577, b'        state = json.loads(record.read_text())\n'),
    (1579, 1583, b"        if state.get('status') == 'installed':\n"),
    (1588, 1590,
     b"            return {'installation': str(root), 'status': 'already-installed', 'started': False}\n"),
    (1592, 1600,
     b"        if (root / 'data/instructor-identities.sqlite3').exists():\n"
     b"            raise ValueError('existing account data requires an explicit upgrade plan, not "
     b"a fresh install')\n"
     b"        if source_files(root / 'source') != state.get('source_manifest'):\n"),
    (1601, 1603, b''),
    (1607, 1607, b"    manifest = manifest if fresh else state['source_manifest']\n"),
    (1608, 1609, b''),
    (1615, 1616, b''),
    (1618, 1620, b''),
    (1625, 1626, b''),
    (1629, 1630, b''),
    (1635, 1636,
     b"        for name, content in render_installation(profile, root / 'source', root).items():\n"
     b'            write_private(root / name, content)\n'),
    (1637, 1638, b''),
    (1640, 1641, b"        state['status'] = 'installed'\n"),
    (1643, 1644, b''),
    (1647, 1649, b''),
    # Backup, restore and installed-state checks.
    (1654, 1656,
     b'def _backup_destination_failed(root):\n'
     b'    """Do not leave an earlier success green when the offline wrapper rejects a destination.\n'),
    (1657, 1659,
     b'    This path runs before the installed interpreter starts. Only supersede an existing\n'
     b'    private marker. A new or incomplete installation must stay empty and restorable.\n'),
    (1677, 1678,
     b"        write_json(marker, {'status': 'failed', 'error_code': 'backup_destination', "
     b"'snapshot_id': None,\n"),
    (1680, 1681, b'    except (FileNotFoundError, ValueError, RecursionError):\n'),
    (1685, 1717, b'def installed(profile):\n'),
    (1725, 1728,
     b"    if state.get('status') != 'installed' or json.loads((root / "
     b"'deployment.json').read_text()) != profile:\n"),
    (1780, 1790, b''),
    # Startup checks and CLI dispatch.
    (2054, 2055,
     b"    execute([root / '.venv/bin/python', '-I', '-c', PORTAL_CHECK, root / 'pilot.csv',\n"
     b"             profile.get('http_server', 'builtin-pilot')])\n"),
    (2184, 2185, b''),
    (2200, 2202, b''),
    (2204, 2207, b''),
    (2220, 2222, b''),
    (2231, 2232, b'            result = install(profile, args.source_root)\n'),
    (2235, 2237, b'            root, state = installed(profile)\n'),
    (2260, 2262, b''),
    (2272, 2273, b'                    _backup_destination_failed(root)\n'),
    (2274, 2275,
     b"                receipt = json.loads(execute([root / '.venv/bin/python', '-I', '-m', "
     b"'autograde.operations_cli',\n"
     b"                    'backup', '--config', root / 'pilot.csv', '--destination', dest, "
     b"'--release-id', state['release_id']],\n"
     b'                    capture=True))\n'
     b"                result = {**receipt['result'], 'backup': 'completed'}\n"),
)


# Map the two first-class deployment helpers directly to the exact .61
# QA bytes in the issued standard Ubuntu AMD64 archive. Only these
# source digests are accepted. No deployment files are modified on disk.
# Remove the student-deadline requirements only for the exact historical
# classroom QA inputs. Validate both releases before applying older deltas.
DEADLINES_DEPLOY = "b3393acc4cc7ae02bc0fc074c7ba1782b53abf8c080245c4b9c4d446ef39d824"
_DEADLINES_QA_DELTA = ((619, 622, b""), (623, 625, b""))
# The account review added two required-file rules for IDE disconnection.
# Restore the exact first-class helper in memory only for archived VM rehearsals.
ACCOUNTS_DEPLOY = "544214552d9d3ee8c468730e228215f75a46df3393f9fdcb8440668c0f6d8074"
_ACCOUNTS_QA_DELTA = ((604, 608, b""), (635, 637, b""))
FIRST_DEPLOY = "53baed9ffe9c4edbf036e10bd96ab4ccb96ff16ea44200f0942e2fc2e53d3ff1"
FIRST_SUPERVISOR = "f25e2ff4688c3dcd247625924e54034e9f653241aff7c67f5df62e9035c0c4f2"
_IDE_QA_DELTA = (
    (9, 10, b'from contextlib import contextmanager\n'),
    (38, 39, b'from deployment_config import ASGI_STOP_TIMEOUT, load_profile, render_installation, RUNTIME_DIRECTORIES\n'),
    (40, 47, b''),
    (366, 368, b"BOOTSTRAP_FILES = frozenset(Path(name).name for name in UPGRADE_FILES) | frozenset({'deploy.py', 'deployment_config.py', 'supervisor.py', 'upgrade_schema.py',\n                            'ubuntu.sh', 'macos.sh', 'windows.ps1', 'README.md', 'check_nginx_config.py'})\n"),
    (423, 425, b'import sys\n'),
    (431, 440, b''),
    (444, 479, b''),
    (495, 496, b'def execute(argv, *, cwd=None, capture=False, timeout=900, env=None):\n'),
    (499, 500, b''),
    (594, 595, b''),
    (596, 610, b''),
    (612, 615, b''),
    (616, 635, b''),
    (657, 661, b'COURSE_FEATURE_MODULES = frozenset().union(*(group for _, _, group in _COURSE_FEATURES))\n'),
    (697, 700, b'        if group.intersection(selected) or (importer in selected and marker in (source / importer).read_bytes()):\n'),
    (1189, 1190, b'def service_files(root, profile):\n'),
    (1204, 1206, b"    write_private(root / 'services/autograde.service', unit)\n"),
    (1211, 1214, b"              'StandardOutPath': str(root / 'logs/supervisor.log'),\n              'StandardErrorPath': str(root / 'logs/supervisor.log')}\n"),
    (1216, 1221, b"    write_private(root / 'services/autograde.plist', plistlib.dumps(launch).decode())\n"),
    (1238, 1248, b''),
    (1308, 1315, b"    execute([py, '-I', '-c', PORTAL_CHECK, root / 'pilot.csv', profile.get('http_server', 'builtin-pilot')])\n"),
    (1341, 1341, b"        record = json.loads((root / 'installation.json').read_bytes())\n"),
    (1342, 1345, b"        if (record.get('status') != 'preparing' or out.resolve(strict=True) != out\n                or not out.is_dir() or record.get('source_manifest') != source_files(source)):\n"),
    (1346, 1347, b''),
    (1359, 1363, b''),
    (1457, 1578, b'def install(profile, source):\n'),
    (1584, 1585, b'    if any(p.is_symlink() for p in [root, *root.parents]):\n'),
    (1591, 1593, b"        if (root / 'deployment.json').is_symlink() or json.loads((root / 'deployment.json').read_text()) != profile:\n"),
    (1594, 1595, b'        state = json.loads(record.read_text())\n'),
    (1597, 1601, b"        if state.get('status') == 'installed':\n"),
    (1606, 1608, b"            return {'installation': str(root), 'status': 'already-installed', 'started': False}\n"),
    (1610, 1618, b"        if (root / 'data/instructor-identities.sqlite3').exists():\n            raise ValueError('existing account data requires an explicit upgrade plan, not a fresh install')\n        if source_files(root / 'source') != state.get('source_manifest'):\n"),
    (1619, 1621, b''),
    (1625, 1625, b"    manifest = manifest if fresh else state['source_manifest']\n"),
    (1626, 1627, b''),
    (1633, 1634, b''),
    (1636, 1638, b''),
    (1643, 1644, b''),
    (1647, 1648, b''),
    (1653, 1654, b"        for name, content in render_installation(profile, root / 'source', root).items():\n            write_private(root / name, content)\n"),
    (1655, 1656, b''),
    (1658, 1659, b"        state['status'] = 'installed'\n"),
    (1661, 1662, b''),
    (1665, 1667, b''),
    (1669, 1670, b"            'next_steps': ['init-admin', *google_steps, 'start', 'proxy-start', 'check', 'MFA enrollment', 'backup and restore drill']}\n"),
    (1672, 1674, b'def _backup_destination_failed(root):\n    """Do not leave an earlier success green when the offline wrapper rejects a destination.\n'),
    (1675, 1677, b'    This path runs before the installed interpreter starts. Only supersede an existing\n    private marker. A new or incomplete installation must stay empty and restorable.\n'),
    (1695, 1696, b"        write_json(marker, {'status': 'failed', 'error_code': 'backup_destination', 'snapshot_id': None,\n"),
    (1698, 1699, b'    except (FileNotFoundError, ValueError, RecursionError):\n'),
    (1703, 1735, b'def installed(profile):\n'),
    (1742, 1748, b"    state = json.loads((root / 'installation.json').read_text())\n    if state.get('status') != 'installed' or json.loads((root / 'deployment.json').read_text()) != profile:\n"),
    (1762, 1824, b''),
    (1862, 1872, b''),
    (2124, 2126, b''),
    (2134, 2135, b''),
    (2139, 2140, b"    execute([root / '.venv/bin/python', '-I', '-c', PORTAL_CHECK, root / 'pilot.csv',\n             profile.get('http_server', 'builtin-pilot')])\n"),
    (2190, 2193, b''),
    (2269, 2270, b"    parser.add_argument('command', choices=['plan', 'preflight', 'install', 'check-google', 'upgrade-plan', 'upgrade', 'rollback-plan', 'rollback', 'recover-upgrade', 'init-admin', 'start', 'stop', 'status', 'check', 'backup', 'restore', 'cloud-deploy', 'proxy-start'])\n"),
    (2272, 2273, b''),
    (2288, 2290, b''),
    (2292, 2295, b''),
    (2308, 2310, b''),
    (2319, 2320, b'            result = install(profile, args.source_root)\n'),
    (2323, 2325, b'            root, state = installed(profile)\n'),
    (2327, 2329, b''),
    (2330, 2330, b'                check_platform(profile)\n'),
    (2332, 2333, b"                prefix = [root / '.venv/bin/python', '-m', 'autograde.instructor_identity_cli', '--config', root / 'pilot.csv']\n                with _exclusive_setup(root):\n                    if not (root / 'data/instructor-identities.sqlite3').exists():\n                        execute([*prefix, 'init'])\n                    execute([*prefix, 'create', '--username', args.username, '--name', args.name, '--role', 'admin'])\n                result = {'account_created': True, 'next_step': 'start, then complete MFA on /instructor/login'}\n"),
    (2344, 2346, b''),
    (2356, 2357, b'                    _backup_destination_failed(root)\n'),
    (2358, 2359, b"                receipt = json.loads(execute([root / '.venv/bin/python', '-I', '-m', 'autograde.operations_cli',\n                    'backup', '--config', root / 'pilot.csv', '--destination', dest, '--release-id', state['release_id']],\n                    capture=True))\n                result = {**receipt['result'], 'backup': 'completed'}\n"),
)
_SUPERVISOR_QA_DELTA = (
    (15, 21, b'from deployment_config import ASGI_PORTAL_GRACE, ASGI_SUPERVISOR_GRACE, load_profile\n'),
    (89, 91, b"    if load_pilot_config(root / 'pilot.csv').values['http_server'] != selected:\n"),
    (92, 94, b''),
    (206, 216, b''),
    (227, 234, b''),
)

# These four helpers subsequently gained rubric support or a new supervisor.
# The original bytes are shared by every .55–.61 guest. Accept only an exact
# old copy or the reviewed newer input and verify its reconstructed output.
_SHARED_FIXTURES = {
    "scripts/deploy/supervisor.py": (
        "dbf08cd5dcdd9c76f08740ec5e43838d3d2133b635101a911e434b4501ebc1b0",
        "2eaab84756be71b80408d3c8863c78a5b387df6e839d32e0d7891dc452f6fa7c",
        (
            (15, 21,
             b'from deployment_config import ASGI_PORTAL_GRACE, ASGI_SUPERVISOR_GRACE, load_profile\n'),
            (89, 91,
             b"    if load_pilot_config(root / 'pilot.csv').values['http_server'] != selected:\n"),
            (92, 94, b''),
            (217, 222, b''),
        ),
    ),
    "tests/isolated/classroom_https.py": (
        "635687f912fd1006bebcd7ab9769767848f5918f692cd2995878b22ce7553454",
        "112ae27ed430c3974070c4432a139648c911a6d5012a28abeeab6fcfc82ba6f3",
        (
            (105, 106,
             b'def _deploy(folder, image, backend, public, *, native, http_server, worker_count):\n'),
            (113, 114,
             b'                   http_server=http_server, instructor_assignment_languages="python", '
             b'worker_count=worker_count,\n'),
            (117, 123, b'    files = render_installation(profile, ROOT, folder)\n'),
            (132, 134, b'    assert values["instructor_assignment_languages"] == ("python",)\n'),
            (171, 173,
             b'    def __init__(self, image, nginx, next_dir, *, http_server="builtin-pilot", '
             b'worker_count=4):\n'),
            (178, 180, b''),
            (197, 200,
             b'                native=native, http_server=self.http_server, '
             b'worker_count=self.worker_count)\n'),
        ),
    ),
    "tests/isolated/test_python_https_classroom.py": (
        "c36da974d0249553c48fd04557eb05d6492c5c4309cc0f167da6986ba997ff45",
        "66009d961adf8532ada7adb07ab2acc170f0bfb67580902cdbc96f42316f5cb4",
        (
            (67, 68, b''),
            (69, 71, b'                           http_server=transport, worker_count=workers)\n'),
        ),
    ),
    "scripts/demo_python_class.py": (
        "18835ef7853cf4b1586bd123bbcd6bc6f5eeede53be9c0ce0eaf5bffcf072609",
        "f585ba44a053d19ca21987cdde8619b681ad38a741569b54e9d1eeadd044aaf3",
        (
            (133, 135,
             b'                                             grading_runtime=runtime, runner_image=image, '
             b'languages=("python",),\n'),
            (153, 158, b''),
            (163, 164, b'            dashboard_service=lambda k: services[k],\n'),
            (172, 174, b''),
            (364, 368, b'    bundle = _submission_bundle(bundles, source)\n'),
        ),
    ),
}


def _restore_fixture(data, delta, pin, path):
    lines = data.splitlines(keepends=True)
    # Walk backwards so insertions and deletions cannot shift later spans.
    for start, stop, replacement in reversed(delta):
        lines[start:stop] = [replacement]
    result = b"".join(lines)
    _require(sha256(result).hexdigest() == pin, f"Review archived QA helper {path}")
    return result


def legacy_qa_source(path, release=55):
    """Reconstruct a pinned historical QA fixture, never an installer or deployed source."""
    data = _read(ROOT / path, 2 << 20)
    digest = sha256(data).hexdigest()
    if path in _SHARED_FIXTURES:
        source, target, delta = _SHARED_FIXTURES[path]
        if digest == target:
            return data
        if path == "scripts/deploy/supervisor.py" and digest == FIRST_SUPERVISOR:
            return _restore_fixture(data, _SUPERVISOR_QA_DELTA, target, path)
        _require(digest == source, f"Unrecognized input {path}")
        return _restore_fixture(data, delta, target, path)
    if path == "scripts/deploy/deploy.py" and digest == DEADLINES_DEPLOY:
        data = _restore_fixture(data, _DEADLINES_QA_DELTA, ACCOUNTS_DEPLOY, path)
        digest = ACCOUNTS_DEPLOY
    if path == "scripts/deploy/deploy.py" and digest == ACCOUNTS_DEPLOY:
        data = _restore_fixture(data, _ACCOUNTS_QA_DELTA, FIRST_DEPLOY, path)
        digest = FIRST_DEPLOY
    if path == "scripts/deploy/deploy.py" and digest == FIRST_DEPLOY:
        data = _restore_fixture(data, _IDE_QA_DELTA, IDE_DEPLOY, path)
    elif path == "scripts/deploy/deploy.py" and digest == RETRY_DEPLOY:
        data = _restore_fixture(data, _RETRY_QA_DELTA, IDE_DEPLOY, path)
    if release == 61:
        pin = {"scripts/build_python_acceptance.py": IDE_ACCEPTANCE, "scripts/deploy/deploy.py": IDE_DEPLOY}.get(path)
        if pin:
            _require(sha256(data).hexdigest() == pin, f"Unrecognized IDE QA helper {path}")
        return data
    # Reconstruct the pre-opening-review trial only for older guest inventories.
    # Verify both ends, including the calls used by the teaching assistant.
    digest = sha256(data).hexdigest()
    if path == "scripts/deploy/deploy.py" and digest == IDE_DEPLOY:
        data = b"".join(line for line in data.splitlines(keepends=True)
                        if b"IDE_BACKUP_HEALTH" not in line and b"IDE_RESTORE_FILES" not in line)
        _require(sha256(data).hexdigest() == FIELD_DEPLOY, "Review archived deployment helper")
    elif path == "scripts/build_python_acceptance.py" and digest == IDE_ACCEPTANCE:
        data = (data[:data.index(b'    if hashlib.sha256(data).hexdigest() == "aac5abcd')] +
                data[data.index(b'    if hashlib.sha256(data).hexdigest() == "4194ecc'):])
        _require(sha256(data).hexdigest() == FIELD_ACCEPTANCE, "Review archived acceptance builder")
    elif (path == "tests/isolated/test_python_institution_install.py"
          and digest == "aac5abcd3bc92e993cd92efaed9f3cf3f39217846d55362b99e7014bd5fb1b04"):
        data = data[:data.index(b"def _start_course(")] + data[data.index(b"def _results_form("):]
        data = data.replace(b"    _start_course(teacher, base, csrf)\n",
                            b'    teacher.request(base + "/status", expected=(303,), '
                            b'form=dict(csrf=csrf, confirm="yes", status="active"))\n')
        _require(sha256(data).hexdigest() == "4194ecc903612c2879eee31d12ce5d05acf2a2106191df8d64c8066d917200db",
                 "Review archived course opening")
    if release == 60:
        # This is the first VM trial using the report recovery probes.
        pin = {"scripts/build_python_acceptance.py": FIELD_ACCEPTANCE, "scripts/deploy/deploy.py": FIELD_DEPLOY}.get(path)
        if pin:
            _require(sha256(data).hexdigest() == pin, f"Unrecognized field QA helper {path}")
        return data
    if path == "scripts/build_python_acceptance.py":
        # Recovery probes changed after .59. Keep the issued QA helper exact
        # without dropping the new tests from the active development checkout.
        if sha256(data).hexdigest() == FIELD_ACCEPTANCE:
            data = (data[:data.index(b"    # The field recovery rehearsal")] +
                    data[data.index(b'    install = "tests/isolated/test_pyth'):])
        _require(sha256(data).hexdigest() == "21e9416d51cbdcbb486868dcaa1254219f897a96ff3bde6d76438d0878200eee",
                 "Unrecognized input build_python_acceptance.py")
        return data
    if path != "scripts/deploy/deploy.py":
        return data
    if sha256(data).hexdigest() == FIELD_DEPLOY:
        data = (data[:data.index(b"_RESTORE_CHECK_FILES = ")] +
                data[data.index(b"# These features are imported lazily."):])
        data = b"".join(line for line in data.splitlines(keepends=True) if b"_RESTORE_CHECK_FILES" not in line)
    if release >= 58:
        _require(sha256(data).hexdigest() == BOARD_DEPLOY, "Unrecognized input deploy.py")
        return data
    # The two new session marker blocks in the .57 deploy helper were not
    # present in the .55/.56 QA interpreter. Bind both sides of the delta
    # so the original guest manifests and negative tests stay byte-identical.
    pin = sha256(data).hexdigest()
    if pin == DEPLOY[current.VERSION] and release < 57:
        return data
    # The board helper adds an import check for the two operations modules.
    # Remove only those three lines in the historical test interpreter.
    if pin == BOARD_DEPLOY:
        data = b"".join(line for line in data.splitlines(keepends=True) if b"_OPERATIONS_BOARD_FILES" not in line)
    _require(sha256(data).hexdigest() == SESSION_DEPLOY, "Unrecognized input deploy.py")
    if release == 57:
        return data
    old = data
    for added, next_block in ((b"\n\n_FACULTY_SESSION_MARKERS = {", b"\n\ndef check_portal_source("),
                              (b"    # Pre-session releases", b"\n\nGOOGLE_PLUGIN_FILES = ")):
        old = old[:old.index(added)] + old[old.index(next_block):]
    _require(sha256(old).hexdigest() == DEPLOY[current.VERSION], "Review the historical QA fixture")
    return old


def qa_sources(release, *, arm64=False, mode=None):
    """Preserve the published ARM input set and restrict each guest to its own CPU."""
    exercises = ARM_EXERCISES if arm64 else EXERCISES
    _require(type(release) is int and release in exercises, "Unknown Ubuntu test fixture")
    checks, scripts = TESTS, SCRIPTS
    if release == 61:
        _require(mode in ("install", "update", "capacity40"), "Unknown IDE trial")
        scripts += ("portal_update/ide_release",)
        if mode != "capacity40":
            checks += (exercises[release], "ide_update_payload", "ide_vm_update")
        if mode == "install":
            checks += ("ide_vm_install",)
    for number, module in ((56, "start"), (57, "session"), (58, "board"), (59, "refresh"), (60, "field")):
        if release >= number:
            checks += (exercises[number],)
            scripts += (f"portal_update/{module}_release",)
    for directory, modules in (("tests/isolated", checks), ("scripts", scripts)):
        for module in modules:
            path = f"{directory}/{module}.py"
            blob = legacy_qa_source(path, release)
            if not arm64 and module == "check_mac_refresh_release":
                # The issued .59 QA source restricted non-Mac tests to ARM.
                # Use the same HTTPS flow on x86, with a separate input digest.
                _require(sha256(blob).hexdigest() == "b0296e6dca784c869c463da50cb16f19c2556566d2df745aa08d80e03ddf6176",
                         "Review the .59 x86 trial")
                blob = blob.replace(b"assert mac or target == 'ubuntu-arm64'",
                                    b"assert target == 'ubuntu-amd64' and upgrade.tcg_guest()")
            if module in ("portal_update/session_release", "portal_update/board_release", "portal_update/refresh_release",
                          "portal_update/field_release", "portal_update/ide_release"):
                # Only the seven ZIPs are needed. Later review-board constants
                # are not part of the offline install or update trial.
                marker = b"\nDELIVERIES = {"
                _require(blob.count(marker) == 1, f"Check {module} media table")
                end = blob.index(b"\n}\n", blob.index(marker))
                blob = blob[:end + 3]
            yield path, blob


def inventory(media, mode):
    _require(mode in ("install", "update") and current.VERSION == "R10.49.55" and prior.VERSION == "R10.49.54",
             "Unexpected release")
    with _regular(media / vm.ROOM / (vm.ROOM + ".zip")) as (source, size):
        _require(0 < size < 700 << 20 and file_digest(source, "sha256").hexdigest() == vm.FIELD_SHA,
                 "Use the reviewed .46 field archive")
        with ZipFile(source) as bundle:
            yield "arm64.zip", bundle.read(f"{vm.ROOM}/arm64/{vm.ROOM}-arm64.zip")
            yield "deps.zip", bundle.read(f"{vm.ROOM}/offline/google/ubuntu-arm64.zip")
    for spec in ((current,) if mode == "install" else (prior, current)):
        index = f"docs/testing/assets/compact{spec.VERSION[-2:]}/SHA256SUMS"
        yield index, checked(ROOT / index, spec.SUMS_PIN, 4096)
        folder = f"Autograde-Server-{spec.VERSION}"
        for edition in run.EDITION:
            name = f"{folder}-{edition}-ubuntu-arm64.zip"
            yield f"media/{folder}/{name}", checked(media / folder / name, spec.DELIVERIES[name], 160 << 20)
    if mode == "update":
        path = f"Autograde-Portal-Update-{current.VERSION}/{current.UPDATE}"
        yield f"media/{path}", checked(media / path, current.DELIVERIES[current.UPDATE], 24 << 20)
    yield from qa_sources(55)
    script = _read(HERE / "accounts_trial", 16384)
    _require(script.count(b"@MODE@") == 1, "Check trial mode")
    yield "fast_update_trial", script.replace(b"@MODE@", mode.encode("ascii"))


def manifest(media, mode, tar=None):
    def add(name, blob):
        info = tarfile.TarInfo(name)
        info.size = len(blob)
        info.mode = 0o600
        tar.addfile(info, BytesIO(blob))

    listing = {}
    for path, blob in inventory(media, mode):
        _require(path not in listing, "Duplicate VM input")
        listing[path] = sha256(blob).hexdigest()
        if tar is not None:
            add(path, blob)
    data = "".join(f"{pin}  {path}\n" for path, pin in listing.items()).encode("ascii")
    _require(sha256(data).hexdigest() == INPUTS[mode], "Use the reviewed .55 offline QA files")
    if tar is not None:
        add("SHA256SUMS", data)
    return data


def main():
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("mode", choices=("install", "update"))
    parser.add_argument("work", type=_cli_path)
    parser.add_argument("home", type=_cli_path)
    parser.add_argument("--media", required=True, type=_cli_path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    home, media = args.home, args.media
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        parser.error("Use python3.12 -ISB as a regular user")
    if not (media.is_dir() and media.resolve(strict=True) == media and home.parent.resolve(strict=True) == home.parent
            and not home.is_relative_to(media) and not home.is_relative_to(args.work)):
        parser.error("Keep private reports outside the media and base image")
    if args.verify:
        run.x86_host.private(home)
        listing = manifest(media, args.mode)
    else:
        if sys.platform != "darwin":
            parser.error("Boot on Apple Silicon")
        run.x86_host.private(args.work)
        home.mkdir(mode=0o700)
        with tarfile.open(home / "input.tar", "x", format=tarfile.USTAR_FORMAT) as tar:
            listing = manifest(media, args.mode, tar)
        with (home / "staged.sha256").open("xb") as out:
            out.write(listing)
        print(f"Booting {args.mode} pair, see {home}/guest.log", flush=True)
        run.boot_arm(args.work, home)

    verify(home, args.mode, listing, args.verify)
    if not args.verify:
        for name in (*run.ASSETS, "input.tar"):
            (home / name).unlink()


if __name__ == "__main__":
    os.umask(0o077)
    main()
