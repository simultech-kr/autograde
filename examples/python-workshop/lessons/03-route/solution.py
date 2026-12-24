def visits(records):
    result = []
    for stop in records:
        if not result or result[-1] != stop:
            result.append(stop)
    return result


n = int(input())
records = list(map(int, input().split()))
print(*visits(records))
