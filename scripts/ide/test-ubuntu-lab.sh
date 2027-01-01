#!/usr/bin/env bash
# No network or IDE required. Run as a normal Ubuntu 24.04 x86-64 user.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
script="$here/install-ubuntu-lab.sh"
[[ $EUID != 0 && $(uname -m) == x86_64 ]] || exit 77
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
export HOME="$tmp/student home" DISPLAY=:70
unset XDG_DATA_HOME
export PATH="$tmp/bin:$PATH"
mkdir -p "$HOME" "$tmp/bin"
cat > "$tmp/bin/curl" <<'STUB'
#!/usr/bin/env bash
set -euo pipefail
printf 'download\n' >> "$HOME/log"
[[ $* == *"--proto =https --proto-redir =https"* ]]
[[ ${!#} == "https://github.com/simultech-kr/autograde/releases/download/ide-linux-v0.5.41/Autograde-Ubuntu-0.5.41-663f9fe8.zip" ]]
while [[ $1 != --output ]]; do shift; done
printf 'incomplete zip' > "$2"
exit "${CURL_STATUS:-0}"
STUB
chmod +x "$tmp/bin/curl"
expect_failure() {
    local reason=$1 rc=0
    shift
    bash "$script" "$@" >"$tmp/result" 2>&1 || rc=$?
    if [[ $rc != 1 ]] || ! grep -Fq -- "$reason" "$tmp/result"; then
        cat "$tmp/result"
        printf 'expected failure: %s\n' "$reason" >&2
        exit 1
    fi
    printf 'OK %s\n' "$reason"
}
bash "$script" --help >/dev/null
expect_failure 'install-ubuntu-lab.sh' --wrong-option
expect_failure 'HTTPS' --portal-url http://portal.example.edu
expect_failure '함께 지정' --portal-url https://portal.example.edu
expect_failure '함께 지정' --portal-url https://portal.example.edu --api-url https://portal.example.edu
expect_failure '중복' --api-url https://api.example.edu --api-url https://other.example.edu
expect_failure '설치본이 없습니다' --check-classroom
DISPLAY='' WAYLAND_DISPLAY='' expect_failure '그래픽'
test ! -e "$HOME/log"
CURL_STATUS=22 expect_failure '다운로드에 실패'
expect_failure 'ZIP SHA-256 불일치'
test "$(wc -l < "$HOME/log")" = 2
root="$HOME/.local/share/autograde-ide"
test -z "$(find "$root" -name '.download-*' -print -quit)"
mkdir "$tmp/other"
ln -s "$tmp/other" "$root/0.5.41"
expect_failure '링크'
unlink "$root/0.5.41"
mkdir "$root/0.5.41"
echo preserve > "$root/0.5.41/test"
expect_failure '기존 설치본' --check-classroom
test "$(cat "$root/0.5.41/test")" = preserve
test "$(wc -l < "$HOME/log")" = 2
echo 'OK no network, existing workspace preserved'
