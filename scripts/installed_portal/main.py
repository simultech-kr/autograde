"""Entry point of the independent, offline installation checker."""
from argparse import ArgumentParser
import os
from pathlib import Path
import sys
from zipfile import BadZipFile, ZipFile

if __package__:
    from scripts.installed_portal import scan, view
    from scripts.institution_receiving import receive
else:  # top-level modules in the .pyz
    import receive
    import scan
    import view


class Parser(ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(2, "설치 경로, 판, 새 결과 폴더를 한 번씩 지정하세요.\n")


def options(args):
    parser = Parser(prog="python3.12 -ISB Autograde-Inspect-R10.49.50.pyz", allow_abbrev=False,
                    description="원본과 설치된 파일을 대조하고 설치 폴더 밖에 보고서를 저장합니다.")
    parser.add_argument("--installation", required=True, type=Path, action="append", metavar="ROOT")
    parser.add_argument("--edition", required=True, action="append", choices=["standard", "google"])
    parser.add_argument("--output", required=True, type=Path, action="append", metavar="NEW_DIRECTORY")
    opts = parser.parse_args(args)
    if any(len(values) != 1 for values in vars(opts).values()):
        parser.error("duplicate")
    return opts.installation[0].absolute(), opts.edition[0], opts.output[0].absolute()


def check(root, edition, output, raw):
    report = scan.inspect(root, edition, raw)
    with receive.destination(output, root) as stage:
        receive._write(stage / "report.json", view.serialized(report))
        receive._write(stage / "index.html", view.render(report))
    return report["passed"]


def main():
    root, edition, output = options(sys.argv[1:])
    if sys.version_info[:2] != (3, 12) or not (sys.flags.isolated and sys.flags.no_site
                                               and sys.dont_write_bytecode):
        print("시스템 Python 3.12로 python3.12 -ISB 명령을 사용하세요.", file=sys.stderr)
        return 2
    os.umask(0o077)
    try:
        with ZipFile(sys.argv[0]) as tool:
            if tool.getinfo("reference.json").file_size > 4 << 20:
                raise ValueError("비교 기준을 확인하세요.")
            raw = tool.read("reference.json")
        passed = check(root, edition, output, raw)
    except ValueError as exc:
        print("점검 중단 ·", exc, file=sys.stderr)
        return 2
    except (OSError, KeyError, BadZipFile, RuntimeError):
        print("점검 중단 · 도구와 설치 폴더의 경로, 읽기 권한, 결과 폴더의 쓰기 권한을 확인하세요.", file=sys.stderr)
        return 2
    print(("점검 범위 일치" if passed else "설치 상태 확인 필요") + " · 결과 폴더에서 index.html을 여세요.")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
