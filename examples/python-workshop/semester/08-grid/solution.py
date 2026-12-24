def panel_totals(readings):
    totals = [0] * len(readings[0])
    for row in readings:
        for column, value in enumerate(row):
            if value == -1:
                continue
            totals[column] += value
    return totals


days, panels = map(int, input().split())
readings = [list(map(int, input().split())) for _ in range(days)]
print(*panel_totals(readings))
