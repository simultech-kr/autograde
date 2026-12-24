def summary(records):
    totals = {}
    for code, amount in records:
        totals[code] = totals.get(code, 0) + amount
    return sorted(totals.items(), key=lambda item: (item[1], item[0]), reverse=True)


n = int(input())
records = []
for _ in range(n):
    code, amount = input().split()
    records.append((code, int(amount)))
for code, total in summary(records):
    print(code, total)
