def longest_run(readings):
    current = 0
    best = 0
    for signal in readings:
        # 현재 연속 길이와 최고 기록을 갱신하세요.
        pass
    # 임시 값 -1 대신 구한 최고 기록을 반환하세요.
    return -1


n = int(input())
readings = list(map(int, input().split()))
print(longest_run(readings))
