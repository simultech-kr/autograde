"""Render a fixed Bash command. All operator values are entered at the terminal."""
import itertools

MODES = ("new", "upgrade", "help", "site")
EDITIONS = ("standard", "google")
PLATFORMS = ("mac", "ubuntu")


def command(mode, edition, platform):
    if mode not in MODES or edition not in EDITIONS or platform not in PLATFORMS:
        raise ValueError("작업, 설치판과 운영체제를 확인하세요.")
    digest = "shasum -a 256" if platform == "mac" else "sha256sum"
    run = ("""printf '%s\\n' '점검 도구가 일치합니다. 시작 화면에서 현장 점검을 여세요.'"""
           if mode == "site" else f"python3.12 -ISB Start.py {mode} --expect {edition}")
    return f"""(
  umask 077
  IFS= read -r -p '별도로 받은 SHA256SUMS 지문 64자리 > ' pin || exit 1
  [[ "$pin" =~ ^[0-9a-f]{{64}}$ && "$({digest} SHA256SUMS)" == "$pin  SHA256SUMS" ]] || {{
    echo '도구 지문을 확인할 수 없습니다. 작업을 중단합니다.' >&2
    exit 1
  }}
  {digest} -c SHA256SUMS || exit 1
  {run}
)"""


def commands():
    return {"-".join(values): command(*values) for values in itertools.product(MODES, EDITIONS, PLATFORMS)}
