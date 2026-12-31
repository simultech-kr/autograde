"""Exercise a sealed .55 installation or .54 → .55 → .54 on a disposable local server.

Use python3.12 -IB with the QA dependencies. Only the versioned Server and
Portal-Update folders are read from --media. The .54 classroom station embeds
its original QA sources byte-for-byte, so this entry point registers .55 only
for the duration of this trial. It changes no production or archive modules.
"""
from argparse import ArgumentParser
from contextlib import ExitStack, contextmanager, redirect_stdout
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / 'src')]

import check_fast_classroom_upgrade as upgrade
import check_installed_accounts as accounts
import check_operations_switch as switch
import check_setup_first_class as install
from institution_guard import exclusive_rehearsal
from scripts.portal_update import account_release as current, fit_release as prior
from scripts.qa_files import _cli_path, _read

VERSIONS = {54: prior, 55: current}


def inputs(media, work, number, edition, target):
    """Stage just one platform from the reviewed delivery, independent of unpacked developer kits."""
    spec = VERSIONS[number]
    assert spec.VERSION == f'R10.49.{number}'
    folder = f'Autograde-Server-{spec.VERSION}'
    name = f'{folder}-{edition}-{target}.zip'
    raw = install.read(media / folder / name, 160 << 20, spec.DELIVERIES[name])
    kits = work / f'Autograde-Compact-{spec.VERSION}'
    tools = work / f'Autograde-Server-Operations-{spec.VERSION}'
    kits.mkdir()
    tools.mkdir()
    sums = _read(ROOT / f'docs/testing/assets/compact{number}/SHA256SUMS', 4096)
    assert sha256(sums).hexdigest() == spec.SUMS_PIN
    (kits / 'SHA256SUMS').write_bytes(sums)
    compact = f'Autograde-Compact-{edition}-{target}.zip'
    with ZipFile(BytesIO(raw)) as z:
        assert len(z.namelist()) == len(set(z.namelist()))
        kit = z.read(compact)
        assert f'{sha256(kit).hexdigest()}  {compact}' in sums.decode('ascii').splitlines()
        (kits / compact).write_bytes(kit)
        for tool, pin in [('Autograde-Setup.pyz', spec.SETUP_PIN), ('Autograde-Operate.pyz', spec.OPERATIONS_PIN)]:
            data = z.read(tool)
            assert sha256(data).hexdigest() == pin
            (tools / tool).write_bytes(data)
        (tools / 'START.html').write_bytes(z.read('START.html'))
    return SimpleNamespace(kits=kits, tool=tools / 'Autograde-Setup.pyz', sha256=spec.SETUP_PIN,
                           page=tools / 'START.html' if target == 'macos-arm64' else None,
                           operations=tools / 'Autograde-Operate.pyz', operations_sha256=spec.OPERATIONS_PIN,
                           edition=edition, release=number)


@contextmanager
def account_checks(mode, receipt):
    # Keep all existing assertions and invoke every original HTTP/proxy function.
    # Restrict registration to this single-process QA runner, including on error.
    trial = install if mode == 'install' else upgrade
    starts = [55, 55] if mode == 'install' else [54, 54, 55, 54]
    proxy, recover, navigate = trial._proxy, trial.verify_recovered, trial._portal_navigation
    receipt['starts'] = []

    @contextmanager
    def inspect_proxy(root, config, env, web):
        number = starts[len(receipt['starts'])]
        with proxy(root, config, env, web):
            receipt['starts'].append(accounts.probes(root, web, number, VERSIONS[number]))
            yield

    def inspect_recovery(state, web, api, *, inspect_admin):
        def with_history(owner, csrf):
            inspect_admin(owner, csrf)
            assert 'admin' not in receipt
            receipt['admin'] = accounts.administrator(owner, state)

        return recover(state, web, api, inspect_admin=with_history)

    def inspect_navigation(root, teacher, student, course, **kwargs):
        report = navigate(root, teacher, student, course, **kwargs)
        if receipt['starts'][-1]['release'] == current.VERSION:
            accounts.verify_teacher(teacher)
            receipt['faculty_history_denied'] = 403
        return report

    with ExitStack() as stack:
        def register(module, key, value):
            stack.callback(setattr, module, key, getattr(module, key))
            setattr(module, key, value)

        register(upgrade, 'COMPACT_RELEASES', (*upgrade.COMPACT_RELEASES, 55))
        for module in (upgrade, install, switch):
            register(module, 'compact_release', VERSIONS.__getitem__)
        register(trial, '_proxy', inspect_proxy)
        register(trial, 'verify_recovered', inspect_recovery)
        register(trial, '_portal_navigation', inspect_navigation)
        assert upgrade.reviewed_pair(55) == (prior, current)
        assert current.WHEEL != prior.WHEEL
        yield
    assert [p['release'] for p in receipt['starts']] == [VERSIONS[i].VERSION for i in starts]
    assert receipt['admin']['grant_from_backup'] and receipt['faculty_history_denied'] == 403


def trial(args, work):
    target = upgrade.host()
    selected = inputs(args.media, work, 55, args.edition, target)
    evidence = {}
    with account_checks(args.mode, evidence):
        if args.mode == 'install':
            stage = work / 'install'
            stage.mkdir()
            report = install.run_trial(stage, selected)
        else:
            inputs(args.media, work, 54, args.edition, target)
            update = args.media / f'Autograde-Portal-Update-{current.VERSION}' / current.UPDATE
            options = SimpleNamespace(media=work, release=55, cache_release=54, edition=args.edition,
                                      operator_status=True, interruptions=True, update=update,
                                      sha256=current.DELIVERIES[current.UPDATE])
            report = switch.run(options, work)
    report['account_checks'] = evidence
    return report


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('mode', choices=('install', 'update'))
    parser.add_argument('--edition', choices=('standard', 'google'), required=True)
    parser.add_argument('--media', type=_cli_path, required=True)
    parser.add_argument('--output', type=_cli_path, required=True)
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        parser.error('Use python3.12 -IB as a regular user.')
    if (args.output.parent.resolve(strict=True) != args.output.parent or os.path.lexists(args.output)
            or args.media.resolve(strict=True) != args.media or args.output.is_relative_to(args.media)):
        parser.error('Use a fresh output file outside the media and real directories.')
    os.umask(0o077)
    try:
        with exclusive_rehearsal(), TemporaryDirectory(prefix='ag-account-', dir=Path('/tmp').resolve()) as tmp:
            with redirect_stdout(sys.stderr):
                result = trial(args, Path(tmp))
    except Exception as error:
        # Browser diagnostics can include field contents, cookies or synthetic accounts.
        import traceback
        trace = [(Path(f.filename).name, f.lineno) for f in traceback.extract_tb(error.__traceback__)]
        print(json.dumps(dict(ok=False, error=type(error).__name__, locations=trace)), file=sys.stderr)
        return 1
    with args.output.open('x', encoding='utf-8') as out:
        json.dump(result, out, sort_keys=True, indent=2)
        out.write('\n')
    print(json.dumps(dict(ok=True, edition=args.edition, mode=args.mode, release=current.VERSION)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
