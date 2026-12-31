"""Read Autograde's JSON lines from stdin. Never reproduce the input or its identifiers."""
import argparse
from collections import Counter
import json
import re
import sys

EVENT = "http_attachment_interrupted"
LINE_LIMIT = 4096
ID = re.compile(r"[a-f0-9]{32}")
STAGES = {"headers": "응답 헤더", "body": "파일 본문", "finish": "전송 종료"}
REASONS = {
    "timeout": ("시간 초과", "프록시의 읽기 시간과 교내망 전송 속도를 확인하세요."),
    "disconnect": ("연결 종료", "탭 닫기·취소 여부와 중간 프록시의 연결 종료 기록을 대조하세요."),
    "short_write": ("일부만 기록", "서버의 응답 처리 상태와 설치판을 확인하세요."),
    "io_error": ("입출력 오류", "같은 시각의 웹 서비스와 프록시 장애 기록을 확인하세요."),
}
FIELDS = {"component", "event", "level", "request_id", "stage", "reason", "expected_bytes", "written_bytes"}


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def _event(raw):
    try:
        row = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        return None
    if type(row) is not dict or row.keys() != FIELDS:
        return None
    if (row["event"], row["component"], row["level"]) != (EVENT, "http", "warning"):
        return None
    if (type(row["request_id"]) is not str or not ID.fullmatch(row["request_id"])
            or type(row["stage"]) is not str or row["stage"] not in STAGES
            or type(row["reason"]) is not str or row["reason"] not in REASONS):
        return None
    done, total = row["written_bytes"], row["expected_bytes"]
    if (type(done) is not int or type(total) is not int or not 0 <= done <= total <= 25 << 20
            or (row["stage"] == "headers" and done != 0)
            or (row["stage"] == "finish" and total - done > 128 * 1024)):
        return None
    return row


def summarize(stream, request_id=None):
    if request_id is not None and (type(request_id) is not str or not ID.fullmatch(request_id)):
        raise ValueError("화면의 요청 ID 32자리를 확인하세요.")
    counts = Counter()
    latest = None
    while raw := stream.readline(LINE_LIMIT + 1):
        if len(raw) > LINE_LIMIT:
            while raw and not raw.endswith(b"\n"):
                raw = stream.readline(LINE_LIMIT + 1)
            continue
        if EVENT.encode() not in raw:
            continue
        event = _event(raw)
        if not event or (request_id is not None and event["request_id"] != request_id):
            continue
        counts[event["stage"], event["reason"]] += 1
        latest = event
    output = dict(matches=sum(counts.values()), filtered=request_id is not None,
                  groups=[dict(stage=s, reason=r, count=n) for (s, r), n in sorted(counts.items())])
    if request_id is not None and output["matches"] == 1:
        output.update(written_bytes=latest["written_bytes"], expected_bytes=latest["expected_bytes"])
    return output


def explain(data):
    if not data["matches"]:
        return ("일치하는 서버 전송 중단 기록이 없습니다. 수신 완료를 뜻하지 않습니다. "
                "설치판과 로그 보관 범위, 프록시 및 실습실 연결 상태를 확인하세요.")
    rows = [f"첨부 전송 중단 기록 {data['matches']:,}건"]
    for group in data["groups"]:
        reason, help_text = REASONS[group["reason"]]
        rows.append(f"{STAGES[group['stage']]} · {reason} {group['count']:,}건 · {help_text}")
    if "written_bytes" in data:
        rows.append(f"서버의 쓰기 완료량 {data['written_bytes']:,} / {data['expected_bytes']:,}바이트")
    elif data["filtered"]:
        rows.append("같은 요청의 기록이 여러 건입니다. 로그 중복을 확인하세요.")
    rows.append("서버의 쓰기 기록만으로 학생 기기의 저장 여부를 판단할 수 없습니다.")
    return "\n".join(rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description="첨부 전송 중단 기록을 표준 입력에서 확인합니다.", allow_abbrev=False)
    parser.add_argument("--request-id", help="학생 화면의 요청 ID 32자리")
    parser.add_argument("--json", action="store_true", help="식별자를 제외한 집계 JSON 출력")
    args = parser.parse_args(argv)
    try:
        result = summarize(sys.stdin.buffer, args.request_id)
    except (OSError, ValueError):
        print("요청 ID 형식과 로그 입력을 확인하세요.", file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True) if args.json else explain(result))
    return 0 if result["matches"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
