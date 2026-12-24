def missing_numbers(roster, scans):
    return sorted(set(roster) ^ set(scans))


n, m = map(int, input().split())
roster = list(map(int, input().split()))
scans = [int(input()) for _ in range(m)]
missing = missing_numbers(roster, scans)
if missing:
    print(*missing)
else:
    print("ALL")
