def panel_totals(readings):
    totals = [0] * len(readings[0])
    for row in readings:
        # 각 열의 측정값을 확인해 해당 패널의 합계를 갱신하세요.
        pass
    return totals


days, panels = map(int, input().split())
readings = [list(map(int, input().split())) for _ in range(days)]
print(*panel_totals(readings))
