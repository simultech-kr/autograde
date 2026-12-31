"""Standalone inventory entry point for the modules shipped in the school inspector."""
import sys

try:
    from argparse import ArgumentParser
    import os
    from pathlib import Path
    import signal

    from scripts.inspection import cli as inspection
    from scripts.installed_pack import cli as packages
except ImportError:
    print("시스템 Python 3.12 전체 설치와 표준 라이브러리를 확인하세요.", file=sys.stderr)
    raise SystemExit(2) from None


SAVE_ERROR = "결과를 저장할 수 없습니다. 설치·도구 폴더 밖에 아직 없는 새 폴더의 절대 경로를 지정하세요."


class Parser(ArgumentParser):
    def error(self, message):
        self.exit(2, "사용법  python3.12 -ISB Installed-Pack.pyz [--root 설치경로] "
                     "[--cyclonedx | --save 새폴더]\n")


def _eligible():
    return (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and sys.platform in ("darwin", "linux")
            and os.getuid() == os.geteuid() != 0)


def _scan(root, site, profiles, *, with_inventory):
    # packages.inspect re-observes both trees under its shared lock. Serialize the
    # two documents from those same records, never by launching a second scan.
    previous = signal.signal(signal.SIGALRM, packages._expire)
    try:
        signal.alarm(180)
        rows, spec = packages.inspect(root, site, profiles)
        result = packages.summary(rows, spec, site.RELEASE)
        files = {"review.json": inspection.encode(result)}
        if len(files["review.json"]) > 128 << 10:
            raise packages.Stopped("size")
        matched = result["code"] == "ok"
        if matched and with_inventory:
            document = packages.inventory(rows, spec, site.RELEASE)
            files["installed.cdx.json"] = packages.report.encode(document)
        return matched, files
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


def main(site, profiles):
    cli = Parser(description="서버 설치본의 Python과 웹 패키지를 대조합니다.", allow_abbrev=False)
    cli.add_argument("--root", action="append", metavar="설치경로", help="설치 폴더의 절대 경로. 생략하면 직접 입력")
    output = cli.add_mutually_exclusive_group()
    output.add_argument("--cyclonedx", action="count", default=0, help="일치할 때만 CycloneDX 1.6 JSON 출력")
    output.add_argument("--save", action="append", metavar="새폴더",
                        help="새 폴더에 review.json 저장. 일치하면 installed.cdx.json도 함께 저장")
    args = cli.parse_args()
    if not _eligible():
        cli.exit(2, "설치 전용 일반 계정과 Python 3.12 -ISB 옵션이 필요합니다.\n")
    if args.cyclonedx > 1 or len(args.save or []) > 1 or len(args.root or []) > 1:
        cli.error("")

    problem = packages.MESSAGES["path"]
    try:
        if args.root:
            value = args.root[0]
        else:
            print("서버 설치 폴더 전체 경로 > ", file=sys.stderr, end="", flush=True)
            value = sys.stdin.readline(2050).rstrip("\r\n")
        root = Path(value)
        if not root.is_absolute() or ".." in root.parts or len(value) > 2048 or "\x00" in value:
            raise ValueError
        if args.save:
            problem = SAVE_ERROR
            tool = Path(sys.argv[0])
            destination = Path(args.save[0])
            if len(args.save[0]) > 2048:
                raise ValueError
            inspection.validate_destination(destination, root, tool)
        problem = packages.MESSAGES["path"]
        matched, files = _scan(root, site, profiles, with_inventory=bool(args.cyclonedx or args.save))
        if args.save:
            problem = SAVE_ERROR
            inspection.save(destination, root, tool, files)
        if args.cyclonedx and not matched:
            print("설치 차이가 있어 구성 명세를 만들지 않았습니다. 기본 점검 결과부터 확인하세요.", file=sys.stderr)
        else:
            sys.stdout.buffer.write(files["installed.cdx.json" if args.cyclonedx else "review.json"])
        return 0 if matched else 1
    except packages.Stopped as exc:
        problem = packages.MESSAGES.get(str(exc), packages.MESSAGES["state"])
    except KeyboardInterrupt:
        problem = "점검을 중단했습니다. 새 경로에서 다시 실행하세요."
    except inspection.KNOWN:
        pass
    print(problem, file=sys.stderr)
    return 2


if __name__ == "__main__":
    try:
        import current_site
        import selections
    except ImportError:
        print("해당 설치판의 Installed-Pack.pyz 원본을 확인하세요.", file=sys.stderr)
        raise SystemExit(2) from None
    raise SystemExit(main(current_site, selections.PROFILES))
