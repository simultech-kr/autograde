#!/bin/bash
# Check the Mac instructor source without installing an IDE or running a class.
set -euo pipefail
umask 077
if [[ $# -gt 1 || ( $# -eq 1 && "$1" != --live ) ]]; then
    echo "Usage: bash tests/isolated/check_mac_instructor_modes.sh [--live]" >&2
    exit 2
fi
cd "$(dirname "$0")/../.."
work="$(mktemp -d /private/tmp/autograde-modes.XXXXXXXX)"
trap 'rm -rf -- "$work"' EXIT
src=ide/instructor-mac
flags=(-swift-version 5 -warnings-as-errors -target arm64-apple-macosx13.0)
# No teaching assets are needed. A test attempting to read one must fail closed.
cat > "$work/Reviewed.swift" <<'SWIFT'
enum Reviewed {
    static let code = "test-only"
    static let hashes: [String:String] = [:]
}
SWIFT
swiftc "${flags[@]}" "$src/Preflight.swift" tests/isolated/mac_showcase_preflight.swift -o "$work/check"
swiftc "${flags[@]}" "$src/"{Preflight,Instructor,Session}.swift "$work/Reviewed.swift" \
    tests/isolated/mac_instructor_modes.swift -o "$work/modes"
"$work/modes"
"$work/check" "$@"
