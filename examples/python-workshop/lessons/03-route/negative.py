def visits(records):
    result = []
    for stop in records:
        if stop not in result:
            result.append(stop)
    return result


n = int(input())
records = list(map(int, input().split()))
print(*visits(records))
