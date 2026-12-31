"""Embedded in classroom.py. Never issue a ready receipt for a partial .50 backup."""


def compare_before_plan(root, path, item, counts):
    checker = BUNDLE / "scripts/deploy/upgrade_backup.py"
    verify_file(checker, CHECKER_DIGEST)
    result = subprocess.run([root / ".venv/bin/python", "-IB", checker, "--root", root,
                             "--backup", path, "--backup-sha256", item["sha256"],
                             "--release-id", item["current_release"]], capture_output=True, timeout=7200)
    message = ("백업과 수업 파일 전체가 일치하는지 확인할 수 없습니다. 서비스 중지, 읽기 권한 및 "
               "이전 판의 잠금 파일 제외 규칙을 확인하세요. 학생 파일을 삭제하지 마세요.")
    require(result.returncode == 0, message)
    verified = json.loads(result.stdout)
    require(verified.get("verified") is True and verified.get("snapshot_id") == item["snapshot_id"]
            and encode(verified.get("preservation")) == encode(counts), message)
