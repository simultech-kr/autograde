#!/bin/bash
# One boot per worker count. An exclusive APFS clone keeps the blank engine reusable.
set -euo pipefail
umask 077
if [[ $# != 4 || ! $3 =~ ^[a-f0-9]{64}$ || ! $4 =~ ^[48]$ || $UID == 0 ]]; then
    echo 'Usage: bash run.sh PREPARED_VM ROOM_ZIP TRUSTED_SHA256 4|8' >&2
    exit 2
fi
for asset in boot Image initrd root.img; do
    [[ -f "$1/$asset" && ! -L "$1/$asset" ]] || { echo "Missing VM file: $asset" >&2; exit 2; }
done
[[ -f "$2" && ! -L "$2" ]]
trial=$(mktemp -d "$1/attempt-$4.XXXXXX")
printf 'QA results: %s\n' "$trial"
cp -c "$1"/{boot,Image,initrd,root.img} "$trial/"
cp -c "$2" "$trial/room.zip"
cd "$trial"
printf '%s  room.zip\n' "$3" > SHA256SUMS
shasum -a 256 -c SHA256SUMS
echo "$4" > workers
/usr/bin/tar --no-xattrs --format ustar -cf input.tar room.zip SHA256SUMS workers
python3 -ISB - <<'PY'
import time
with open("report.raw", "xb") as f:
    f.write(str(int(time.time())).encode("ascii"))
    f.truncate(4 * 1024 * 1024)
PY
./boot </dev/null >guest.log 2>&1
grep -aE 'START |trial result|FINISHED|STOP|모의 수업 통과' guest.log
grep -aFq '[VM] trial result 0' guest.log
python3 -ISB - <<'PY'
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import tarfile
log = Path("guest.log").read_text(errors="replace")
data = Path("report.raw").read_bytes()
for n, edition in enumerate(("standard", "google"), 1):
    offset = n << 20
    with tarfile.open(fileobj=BytesIO(data[offset:offset + 1048576]), mode="r:") as z:
        if sorted(z.getnames()) != ["RESULT.html", "report.json"]:
            raise ValueError("Unexpected VM output")
        path = Path(edition)
        path.mkdir()
        for member in z:
            if not member.isfile() or not 1 <= member.size < 1000000:
                raise ValueError("Expected a plain report")
            payload = z.extractfile(member).read()
            if sha256(payload).hexdigest() not in log:
                raise ValueError("Report differs from the VM log")
            (path / member.name).write_bytes(payload)
PY
# Remove only disposable, successful clones and their transfer disks.
rm -f -- boot Image initrd root.img room.zip input.tar report.raw
