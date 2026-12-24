def missing_numbers(roster, scans):
    # 임시 값 [-1] 대신 입장 기록이 없는 등록 번호를 오름차순 리스트로 반환하세요.
    return [-1]


n, m = map(int, input().split())
roster = list(map(int, input().split()))
scans = [int(input()) for _ in range(m)]
missing = missing_numbers(roster, scans)
if missing:
    print(*missing)
else:
    print("ALL")
