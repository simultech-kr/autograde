"""Compare institutional Nginx files to the R10.49.37 download route. Never edit or reload a site."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
from types import ModuleType


PINS = {
    "deployment_config.py": "801a0b58fb92c2d85f08e2d42a59c4d3d180d07e0dc45ef8e89237b10e0c15ab",
    "config/nginx-autograde-portal.conf.example": "0b2036d95e8108be417e206f122a88ce38204f481ff80b477d66ede756ed140c",
    "config/nginx-autograde-next.locations.conf.example": "f5571cd9b457499dd9bdd3d73187a194f84739f49a2c20d7e639c20ae6b6975a",
}
ZONE = "limit_req_zone $binary_remote_addr zone=portal_faculty:2m rate=10r/s;\n"
RULE = "limit_req zone=portal_faculty burst=20 nodelay;"
OLD = "limit_req zone=portal_web burst=20 nodelay;"
WORKBOOK = r"|gradebook\.xlsx"


def read(path):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or path.resolve(strict=True) != path
            or not 0 < info.st_size <= 1 << 20):
        raise ValueError("파일 경로 또는 형식을 확인하세요.")
    return path.read_bytes()


def _output(path, data, root, kit):
    if (not path.is_absolute() or path.is_relative_to(root) or path.is_relative_to(kit)
            or path.parent.resolve(strict=True) != path.parent or os.path.lexists(path)):
        raise ValueError("설치 폴더와 갱신 도구 밖의 새 파일이 필요합니다.")
    # Exclusive publish. A concurrent save must not replace the other file.
    with tempfile.TemporaryDirectory(dir=path.parent) as work:
        part = Path(work) / "candidate"
        part.write_bytes(data)
        part.chmod(0o600)
        os.link(part, path)


def inspect(root, kit, candidate=None):
    if not root.is_absolute() or root.resolve(strict=True) != root or not root.is_dir():
        raise ValueError("설치 폴더의 실제 절대 경로가 필요합니다.")
    if (root.stat().st_uid != os.geteuid() or kit.is_relative_to(root)
            or os.path.lexists(root / "run/upgrade.json")):
        raise ValueError("설치 소유자, 임시 전환 기록과 도구 위치를 확인하세요.")
    ref = kit / "proxy"
    inputs = {name: read(ref / name) for name in PINS}
    if any(sha256(data).hexdigest() != PINS[name] for name, data in inputs.items()):
        raise ValueError("갱신 자료가 다릅니다.")
    # Only the pinned renderer bytes from the update kit. Importing by name
    # would also allow stale bytecode or another package in the same folder.
    renderer = ModuleType("deployment_config")
    exec(compile(inputs["deployment_config.py"], "deployment_config.py", "exec"), vars(renderer))
    config = root / "deployment.json"
    read(config)
    profile = renderer.load_profile(config)
    if (profile["deployment"] != "institution" or profile["install_dir"] != str(root)
            or profile.get("http_server") != "uvicorn-asgi"
            or profile.get("instructor_assignment_languages") != "python"):
        raise ValueError("기관 설치 위치와 프로필이 다릅니다.")
    current = read(root / "config/nginx.conf")
    include = read(root / "config/nginx-next.locations.conf")
    generated, next_locations = renderer._render_nginx(profile, ref, root)
    if (generated.count(ZONE) != 1 or generated.count(RULE) != 13 or OLD in generated
            or generated.count(WORKBOOK) != 1 or any(read(ref / k) != v for k, v in inputs.items())):
        raise ValueError("검토 기준과 생성 결과가 다릅니다.")
    # Match entire generated files, including the site's actual origins, TLS
    # settings and ACL. Only exact .32–33 or .34–36 defaults are eligible.
    before_workbook = generated.replace(WORKBOOK, "")
    before_faculty = before_workbook.replace(ZONE, "").replace(RULE, OLD)
    status, changes = "custom-config", []
    message = "사용자 설정이 있습니다. 현재 파일을 유지하고 성적표 다운로드 경로와 교수자 요청 한도를 직접 대조하세요."
    if include == next_locations.encode():
        if current == generated.encode():
            status = "separate-ready"
            message = "성적표 엑셀 다운로드 경로와 교수자 요청 한도가 분리되어 있습니다. 서비스의 실제 적용 여부는 별도로 확인하세요."
        elif current == before_workbook.encode():
            status, changes = "review-needed", ["gradebook-xlsx"]
            message = "성적표 엑셀 다운로드에도 정산 파일용 대기 시간과 로그 설정을 적용하도록 후보 파일을 검토하세요."
        elif current == before_faculty.encode():
            status, changes = "review-needed", ["gradebook-xlsx", "faculty-rate-limit"]
            message = "후보 파일에서 성적표 엑셀 다운로드 경로와 학생·교수자 요청 한도 분리를 함께 확인하세요."
    report = dict(status=status, changes=changes, installed_files_changed=False, service_checked=False,
                  reloaded=False, next_include_matches=include == next_locations.encode(),
                  current_sha256=sha256(current).hexdigest(), candidate_written=False, message=message)
    if candidate is not None:
        if status != "review-needed":
            raise ValueError("기존 설정이 다르거나 이미 반영된 상태입니다.")
        # Recheck for edits during review. Never update the installed files.
        if (read(root / "config/nginx.conf") != current or read(root / "config/nginx-next.locations.conf") != include
                or renderer.load_profile(config) != profile or os.path.lexists(root / "run/upgrade.json")):
            raise ValueError("검토 중 설정이 바뀌었습니다.")
        _output(candidate, generated.encode(), root, kit)
        report.update(candidate_written=True, candidate_sha256=sha256(generated.encode()).hexdigest())
    return report


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, help="별도 보관할 후보 파일의 절대 경로")
    args = parser.parse_args()
    if (not sys.flags.isolated or not sys.flags.no_site or not sys.dont_write_bytecode
            or sys.version_info[:2] != (3, 12) or not hasattr(os, "geteuid") or os.geteuid() == 0):
        parser.error("설치 소유자 계정에서 python3.12 -ISB proxy-review.py로 실행하세요.")
    try:
        result = inspect(args.root, Path(__file__).resolve().parent, args.candidate)
    except (OSError, ValueError, RuntimeError, TypeError, ImportError, KeyError, RecursionError):
        print(json.dumps(dict(ok=False, message="설치 위치와 소유자, 설정 파일, 갱신 도구를 확인하세요. "
                              "후보는 review-needed일 때만 설치·도구 폴더 밖의 새 절대 경로에 저장합니다."),
                         ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps(dict(ok=True, result=result), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    os.umask(0o077)
    raise SystemExit(main())
