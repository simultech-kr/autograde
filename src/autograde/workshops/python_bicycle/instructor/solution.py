def rental_fee(minutes):
    extra_minutes = max(0, minutes - 30)
    blocks = extra_minutes // 10
    if extra_minutes % 10 != 0:
        blocks += 1
    return min(blocks * 500, 3000)


if __name__ == "__main__":
    minutes = int(input())
    print(rental_fee(minutes))
