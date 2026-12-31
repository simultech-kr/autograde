"""Read-only .63 delivery check. Never extract, install, publish or save a receipt."""
from contextlib import ExitStack
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

if __package__:
    from scripts.delivery_signature import verify
    from scripts.institution_receiving import receive
else:  # Standalone zipapp
    import verifier as verify
    import receive


VERSION = "R10.49.63"
PIN = "26aac2472ea613cf5c3791489fc99de73b089c7d78a604398458ddb02f6e5a9f"
PREVIOUS = "R10.49.62"
EDITIONS = ("standard", "google")
TARGETS = ("macos-arm64", "ubuntu-amd64", "ubuntu-arm64")
MODES = ("update", "replacement", "continuity")
ARCHIVES = {
    "update": f"Autograde-Portal-Update-{VERSION}.zip",
    "replacement": f"Autograde-Replacement-{VERSION}.zip",
    "continuity": f"Autograde-Continuity-{VERSION}.zip",
}
MESSAGES = {
    "files_matched": "선택한 ZIP이 목록과 일치합니다. 발행자 서명은 확인하지 않았습니다.",
    "verified": "전체 목록의 발행자 서명과 선택한 ZIP의 일치를 확인했습니다.",
    "usage": "작업에 맞는 항목을 한 번씩 지정하세요. --help에서 필요한 파일과 서명 옵션을 확인하세요.",
    "runtime": "Ubuntu 또는 macOS에서 python3.12 -ISB 옵션으로 실행하세요.",
    "manifest": "검증기의 배포 목록이 다릅니다. 검증 도구를 독립된 경로로 다시 받으세요.",
    "signature": "배포 목록의 서명, 공개키와 별도로 확인한 지문을 점검하세요. OpenSSH가 필요합니다.",
    "update": ".63 갱신 ZIP의 원래 이름과 내용을 확인하세요.",
    "replacement": ".63 교체 ZIP의 원래 이름과 내용을 확인하세요.",
    "continuity": ".63 최종 백업 ZIP의 원래 이름과 내용을 확인하세요.",
    "previous": "선택한 로그인 방식과 장비에 맞는 .62 Classroom 또는 Compact ZIP 원본을 확인하세요.",
    "changed": "검사 중 파일에 접근할 수 없거나 원본이 변경되었습니다. 위치와 권한을 확인하세요.",
    "interrupted": "검사를 끝내지 못했습니다. 처음부터 다시 확인하세요.",
}


class _Failure(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(MESSAGES[code])


def _previous(edition, target):
    return (f"Autograde-Classroom-{PREVIOUS}-{edition}-{target}.zip",
            f"Autograde-Compact-{edition}-{target}.zip")


def catalog(raw):
    """Require all fifteen reviewed names even for an update-only selection."""
    if not isinstance(raw, bytes) or not 0 < len(raw) <= 1 << 20 or sha256(raw).hexdigest() != PIN:
        raise _Failure("manifest")
    expected = dict.fromkeys(ARCHIVES.values(), VERSION)
    for edition in EDITIONS:
        for target in TARGETS:
            expected.update(dict.fromkeys(_previous(edition, target), PREVIOUS))
    try:
        # _select checks exact schema, duplicate keys and unique filenames.
        rows = {name: verify._select(raw, name, "institution") for name in expected}
        records = json.loads(raw)["artifacts"]
        if (len(records) != len(expected)
                or any(r["release"] != expected[name] or "chunks" not in r for name, r in rows.items())):
            raise _Failure("manifest")
        return [rows[r["name"]] for r in records]
    except (ValueError, KeyError, TypeError, RecursionError):
        raise _Failure("manifest") from None


def _selection(mode, update, replacement, edition, target, previous, continuity):
    options = (replacement, edition, target, previous)
    if (mode not in MODES or update is None or (continuity is not None) != (mode == "continuity")
            or any((value is not None) != (mode != "update") for value in options)):
        raise _Failure("usage")
    items = {"update": update}
    if mode != "update":
        if edition not in EDITIONS or target not in TARGETS:
            raise _Failure("usage")
        items.update(replacement=replacement, previous=previous)
    if mode == "continuity":
        items["continuity"] = continuity
    selected = {}
    for role, value in items.items():
        names = _previous(edition, target) if role == "previous" else (ARCHIVES[role],)
        path = Path(value)
        if path.name not in names:
            raise _Failure(role)
        selected[role] = path
    return selected


def _authorize(stack, raw, signature, public_key, fingerprint):
    # Authenticate the exact complete catalog once, not a selected subset.
    proof = []
    for path in (signature, public_key):
        stream, size = stack.enter_context(verify._regular(path))
        if not 0 < size <= 4096:
            raise _Failure("signature")
        data = stream.read(size + 1)
        if len(data) != size:
            raise _Failure("signature")
        proof.append(data)
    receive.authorize(raw, *proof, fingerprint)


def accept(raw, *, mode, update, files_only, replacement=None, edition=None, target=None,
           previous=None, continuity=None, signature=None, public_key=None, fingerprint=None):
    """Verify each requested original at its own location, without creating copies."""
    if os.name != "posix":
        raise _Failure("runtime")
    if type(files_only) is not bool or any((v is None) != files_only for v in (signature, public_key, fingerprint)):
        raise _Failure("usage")
    selected = _selection(mode, update, replacement, edition, target, previous, continuity)
    rows = {row["name"]: row for row in catalog(raw)}
    phase = "signature"
    try:
        # Keep the source descriptors open until every digest has been compared.
        # _regular rejects links and rechecks the descriptor and path on exit.
        with ExitStack() as stack:
            if not files_only:
                _authorize(stack, raw, signature, public_key, fingerprint)
            sources = {}
            for phase, path in selected.items():
                stream, size = stack.enter_context(verify._regular(path))
                row = rows[path.name]
                if size != row["size"]:
                    raise _Failure(phase)
                sources[phase] = stream, row
            for phase, (stream, row) in sources.items():
                receive._transfer(stream, row, None)
            phase = "changed"
    except (ValueError, OSError, RuntimeError, TypeError):
        raise _Failure(phase) from None
    return {"ok": True, "code": "files_matched" if files_only else "verified"}


class _Parser(verify._Parser):
    def error(self, message):
        # Never display user-supplied arguments, even on malformed input.
        raise _Failure("usage")


def _parser():
    parser = _Parser(prog="Autograde-Verify", allow_abbrev=False, add_help=False,
                     description="전산 담당자용 ZIP 원본 대조 · 압축 해제, 설치, 사본 저장 없음",
                     epilog="update는 갱신 ZIP만, replacement는 교체 ZIP과 이전 원본도 필요합니다. "
                            "continuity는 여기에 최종 백업 ZIP을 추가합니다. "
                            "서명 확인에는 --signature, --public-key, --fingerprint 모두 필요합니다.")
    parser.add_argument("--mode", choices=MODES, required=True, action="append", help="검사할 작업")
    parser.add_argument("--update", required=True, action="append", help=".63 갱신 ZIP")
    parser.add_argument("--replacement", action="append", help=".63 교체 ZIP")
    parser.add_argument("--edition", choices=EDITIONS, action="append", help="기존 로그인 방식")
    parser.add_argument("--target", choices=TARGETS, action="append", help="기존 서버 OS와 CPU")
    parser.add_argument("--previous", action="append", help=".62 Classroom 또는 내부 Compact ZIP 한 개")
    parser.add_argument("--continuity", action="append", help=".63 최종 백업 ZIP")
    parser.add_argument("--files-only", action="count", help="서명 없이 파일만 대조")
    parser.add_argument("--signature", action="append", help="전체 배포 목록의 OpenSSH 서명")
    parser.add_argument("--public-key", action="append", help="발행자의 Ed25519 공개키")
    parser.add_argument("--fingerprint", action="append", help="별도 경로로 받은 SHA256 공개키 지문")
    parser.add_argument("--json", action="count", help="성공 여부와 결과 코드만 출력")
    return parser


def main(raw, argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = _parser()
    if argv in (["-h"], ["--help"]):
        parser.print_help()
        return 0
    machine = any(x == "--json" or x.startswith("--json=") for x in argv)
    try:
        options = vars(parser.parse_args(argv))
        count = options.pop("files_only") or 0
        if count > 1 or (options.pop("json") or 0) > 1 or any(v is not None and len(v) != 1 for v in options.values()):
            raise _Failure("usage")
        if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
            raise _Failure("runtime")
        result = accept(raw, files_only=bool(count), **{k: v[0] for k, v in options.items() if v is not None})
    except _Failure as error:
        result = {"ok": False, "code": error.code}
    except KeyboardInterrupt:
        result = {"ok": False, "code": "interrupted"}
    if machine:
        print(json.dumps(result, sort_keys=True))
    elif result["ok"]:
        print(f"{VERSION} · {MESSAGES[result['code']]}\n내부 시험용입니다. 실제 수업 운영과 재배포 승인은 별도입니다.")
    else:
        print(f"확인 중단 · {MESSAGES[result['code']]}", file=sys.stderr)
    return 0 if result["ok"] else 2 if result["code"] == "usage" else 1
