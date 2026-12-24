def booking(seats, people, minutes):
    if seats < people:
        return "FULL"
    if minutes <= 30:
        return "SHORT"
    return "OK"


seats, people, minutes = map(int, input().split())
print(booking(seats, people, minutes))
