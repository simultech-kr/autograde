"""Exercise the .61 IDE backup or the .60 → .61 → .60 update in an isolated Ubuntu guest."""
import os
from pathlib import Path
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / 'src')]

import ide_vm_update
from check_mac_field_release import account
from scripts.portal_update import ide_release as current


def trial(args, work):
    if not (sys.platform == 'linux' and os.uname().machine == 'aarch64'
            and os.getuid() == 1000 and Path('/dev/vdb').is_block_device()
            and Path('/dev/vdc').is_block_device() and os.listdir('/sys/class/net') == ['lo']):
        raise RuntimeError('Use the isolated Ubuntu ARM64 guest')
    if args.mode == 'install':
        import ide_vm_install
        return ide_vm_install.run(args, work)
    assert args.mode == 'update'
    return ide_vm_update.run(args, work)


if __name__ == '__main__':
    with patch.multiple(account, trial=trial, current=current, __doc__=__doc__):
        raise SystemExit(account.main())
