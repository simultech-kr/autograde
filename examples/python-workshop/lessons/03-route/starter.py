def visits(records):
    result = []
    for stop in records:
        # 첫 방문 또는 직전과 다른 정류장이면 결과에 추가하세요.
        pass
    return result


n = int(input())
records = list(map(int, input().split()))
print(*visits(records))
