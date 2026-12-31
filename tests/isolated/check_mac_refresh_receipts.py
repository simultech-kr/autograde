"""Check installed Mac student and operations trials against .58 and .59 media without executing the packages."""
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import check_operations_release_receipts as shared
finally:
    sys.path.pop(0)

base, fit, vm = shared.base, shared.fit, shared.vm
prior, current = vm.pair(59)


def expected(edition, mode, pages, tools):
    result = shared._mac_expected(edition, mode, pages, tools, release=59)
    result["operations_board"]["browser"].update(
        grouped_controls=True, score_refresh=True, flow_status=True)
    return result


def previous_installers(server):
    return shared.previous_installers(server, prior)


def check(evidence, server, update):
    result = shared._mac_check(evidence, server, update, previous_installers(server), current, expected)
    return dict(result, restored_previous_score_controls=2, grouped_control_layouts=20,
                score_refresh_trials=4, flow_status_trials=4)


if __name__ == "__main__":
    os.umask(0o077)
    shared.main(check, __doc__)
