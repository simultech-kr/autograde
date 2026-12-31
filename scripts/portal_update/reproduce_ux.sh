#!/bin/sh
# Reproduce the two portal installers, .49 update and .50 operator ZIP from
# the reviewed developer archive. Verify this script independently before use.
set -eu
umask 077
if [ "$#" -ne 2 ]; then
    echo 'Usage: sh reproduce_ux.sh SOURCE_DIR NEW_WORK_DIR' >&2
    exit 2
fi
source_dir=$(CDPATH='' cd -P -- "$1" && pwd -P)
mkdir -m 700 -- "$2"
work=$(CDPATH='' cd -P -- "$2" && pwd -P)
python=$(command -v "${PYTHON312:-python3.12}")
case "$python" in /*) ;; *) echo 'Use an absolute Python 3.12 path.' >&2; exit 2;; esac
"$python" -ISB -c 'import sys; sys.exit(sys.version_info[:2] != (3, 12))'
export UV_OFFLINE=1 GIT_TERMINAL_PROMPT=0 GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES
cd "$source_dir"
shasum -a 256 -c SHA256SUMS
git -c core.autocrlf=false -c core.hooksPath=/dev/null clone --template= "$source_dir/portal.bundle" "$work/source"
cd "$work/source"
test "$(git rev-parse HEAD)" = c22526925e29a90b7fc9d335a0759275d80abc2c
test -z "$(git status --porcelain)"
build() {
    edition=$1
    shift
    "$python" -ISB scripts/build_python_institution.py --trial "$@" \
        --build-tools "$source_dir/tools" --python-lab "$source_dir/lab.zip" \
        --output "$work/$edition.tar.gz"
}
build standard
build google --with-google
"$python" -ISB scripts/pack_portal_trial.py --server "$work" --output "$work/install" \
    --standard-sha256 bd6d468af4b74a3669421b3c0482ba15f28b45589f5c5478f5a924c0c2fc8204 \
    --google-sha256 0348132cdbced103b501889297695b404f014de3bb8d9eb6824fffe3d4a6be11
test -z "$(git status --porcelain)"
cd "$source_dir"
"$python" -ISB scripts/build_portal_update.py --portal "$work/install" --target R10.49.50 \
    --output "$work/update.zip"
name=Autograde-Portal-R10.49.50
"$python" -ISB scripts/assemble_ux_delivery.py --install "$work/install" --update "$work/update.zip" \
    --check "$source_dir/Autograde-Portal-Check.zip" --output "$work/$name" \
    --operator-zip "$work/$name-Operator.zip"
cd "$work"
echo "2c5eb71ea88b62a63ad5d04d3d1acc092c3e4af8c46e207aacb3b582f1ac17f7  $name-Operator.zip" | shasum -a 256 -c -
cd "$name"
shasum -a 256 -c SHA256SUMS
