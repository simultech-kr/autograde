def longest_run(readings):
    current = 0
    best = 0
    for signal in readings:
        if signal >= 70:
            current += 1
            best = max(best, current)
        else:
            current = 0
    return best


n = int(input())
readings = list(map(int, input().split()))
print(longest_run(readings))
