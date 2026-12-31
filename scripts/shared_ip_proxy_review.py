"""Build and run an offline, read-only R10.49.41 → .42 Nginx comparison.

Only a generated .41 configuration is eligible for writing a separate proposal.
No active Nginx file, process or certificate is opened for writing.
"""
from argparse import ArgumentParser
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import stat
import sys
from tempfile import TemporaryDirectory
from types import ModuleType
import zipfile


PORTAL = "config/nginx-autograde-portal.conf.example"
NEXT = "config/nginx-autograde-next.locations.conf.example"
OLD = "previous-portal.conf.example"
RENDER = "deployment_config.py"
PINS = {
    RENDER: "801a0b58fb92c2d85f08e2d42a59c4d3d180d07e0dc45ef8e89237b10e0c15ab",
    PORTAL: "2bd48e1512a6a762312d1e7c332bf4eecd31b69ddf31d9e3120ccfd646831d10",
    NEXT: "f5571cd9b457499dd9bdd3d73187a194f84739f49a2c20d7e639c20ae6b6975a",
    OLD: "0b2036d95e8108be417e206f122a88ce38204f481ff80b477d66ede756ed140c",
}


def read(path):
    if path.resolve(strict=True) != path:
        raise ValueError("Use original files")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not 0 < info.st_size <= 1 << 20:
            raise ValueError("Expected a single regular file")
        data = stream.read((1 << 20) + 1)
        if len(data) != info.st_size or not os.path.samestat(info, path.lstat()):
            raise ValueError("File changed")
        return data


def install(folder):
    """Only for new, private staging directories owned by the kit builder."""
    from scripts.classroom_maintenance import checked
    helper = folder / "proxy-review.py"
    checked(helper, "268ac90a2d9450729a86ef46b94dbbff2e1d72ccf924337011070147ccea6c46")
    sources = folder / "proxy"
    for name in (RENDER, NEXT):
        checked(sources / name, PINS[name])
    old = checked(sources / PORTAL, PINS[OLD])
    # The .42 update shipped this helper as well as the .42–.48 template.
    # Keep its exact bytes independent of changes to the current installer.
    release = Path(__file__).resolve().parent / "classroom_releases/r10.49.42"
    current = checked(release / PORTAL, PINS[PORTAL])
    reviewer = checked(release / "proxy-review.py", "4a1024f6172d6b2de00ad237a81b7f3c0601d5dfebb8d924317e136fab51ec90")
    with (sources / OLD).open("xb") as backup:
        backup.write(old)
    (sources / PORTAL).write_bytes(current)
    helper.write_bytes(reviewer)


def render(renderer, inputs, portal, profile, root):
    # Generate both configurations against the same immutable inputs and profile.
    with zipfile.ZipFile(io.BytesIO(), "w") as archive:
        archive.writestr(PORTAL, inputs[portal])
        archive.writestr(NEXT, inputs[NEXT])
        main, routes = renderer._render_nginx(profile, zipfile.Path(archive), root)
    return main.encode(), routes.encode()


def inspect(root, kit, candidate=None):
    if (not root.is_absolute() or root.resolve(strict=True) != root or not root.is_dir()
            or root.stat().st_uid != os.geteuid() or kit.is_relative_to(root)
            or os.path.lexists(root / "run/upgrade.json")):
        raise ValueError("Check install owner, path and journal")
    inputs = {name: read(kit / "proxy" / name) for name in PINS}
    if any(sha256(data).hexdigest() != PINS[name] for name, data in inputs.items()):
        raise ValueError("Check the kit")
    renderer = ModuleType("deployment_config")
    exec(compile(inputs[RENDER], RENDER, "exec"), vars(renderer))
    config = root / "deployment.json"
    profile_bytes = read(config)
    profile = renderer.load_profile(config)
    if (profile["deployment"] != "institution" or profile["install_dir"] != str(root)
            or profile.get("http_server") != "uvicorn-asgi" or read(config) != profile_bytes
            or profile.get("instructor_assignment_languages") != "python"):
        raise ValueError("Unexpected profile")
    main = root / "config/nginx.conf"
    routes = root / "config/nginx-next.locations.conf"
    current, include = read(main), read(routes)
    before, previous_routes = render(renderer, inputs, OLD, profile, root)
    proposed, expected_routes = render(renderer, inputs, PORTAL, profile, root)
    if expected_routes != previous_routes or before == proposed:
        raise ValueError("Unreviewed template transition")
    status, route, changes = "custom-config", "manual-review", []
    message = "사용자 설정을 보존하세요. 기관 설정에서 임시 저장과 공식 제출 한도를 직접 대조하세요."
    if include == expected_routes:
        if current == before:
            status, route, changes = "review-needed", "shared-course", ["practice-draft-rate-limit"]
            message = "임시 저장과 공식 제출이 한도를 공유합니다. 별도 후보 파일을 만들고 담당자가 비교하세요."
        elif current == proposed:
            status, route = "separate-ready", "dedicated"
            message = "설치 설정의 임시 저장 한도가 분리됐습니다. 실행 중인 Nginx에도 적용됐는지 별도로 확인하세요."
    common = "manual-review" if status == "custom-config" else "web-default"
    report = dict(status=status, changes=changes, practice_draft_route=route,
                  assignment_transfer_route=common, semester_post_route=common,
                  profile_edition="google" if profile.get("google_client_enabled") else "standard",
                  installed_files_changed=False, service_checked=False, reloaded=False,
                  next_include_matches=include == expected_routes, current_sha256=sha256(current).hexdigest(),
                  candidate_written=False,
                  message=message + " POST /student/api/course/{course}/assignments/{assignment}/practice-draft")
    if candidate is not None:
        if (status != "review-needed" or not candidate.is_absolute() or os.path.lexists(candidate)
                or candidate.parent.resolve(strict=True) != candidate.parent
                or any(p.samefile(parent) for p in (root, kit) for parent in candidate.parents)):
            raise ValueError("Candidate must be a new, external file")
        with TemporaryDirectory(dir=candidate.parent) as tmp:
            temporary = Path(tmp) / "proposal"
            temporary.write_bytes(proposed)
            temporary.chmod(0o600)
            if (read(main) != current or read(routes) != include or read(config) != profile_bytes
                    or os.path.lexists(root / "run/upgrade.json")):
                raise ValueError("Site changed during review")
            os.link(temporary, candidate)
        report.update(candidate_written=True, candidate_sha256=sha256(proposed).hexdigest())
    return report


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, help="설치·도구 폴더 밖의 새 설정 후보 파일")
    args = parser.parse_args()
    if (not sys.flags.isolated or not sys.flags.no_site or not sys.dont_write_bytecode
            or sys.version_info[:2] != (3, 12) or not hasattr(os, "geteuid") or os.geteuid() == 0):
        parser.error("설치 소유자 계정에서 python3.12 -ISB proxy-review.py로 실행하세요.")
    try:
        result = inspect(args.root, Path(__file__).resolve().parent, args.candidate)
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, ImportError, RecursionError):
        print(json.dumps(dict(ok=False, message="설치 위치·소유자, 설정 원본과 전환 기록을 확인하세요. "
                              "후보 파일은 review-needed 상태에서 별도 새 절대 경로로만 저장됩니다."),
                         ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps(dict(ok=True, result=result), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    os.umask(0o077)
    raise SystemExit(main())
