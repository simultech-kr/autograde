def summary(records):
    totals = {}
    for code, amount in records:
        # 이 매장의 순매출을 갱신하세요.
        pass
    # 정렬한 (매장 코드, 순매출) 쌍의 리스트를 반환하세요.
    return []


n = int(input())
records = []
for _ in range(n):
    code, amount = input().split()
    records.append((code, int(amount)))
for code, total in summary(records):
    print(code, total)
