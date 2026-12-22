def rental_fee(minutes):
    return (minutes // 10) * 500


if __name__ == "__main__":
    minutes = int(input())
    print(rental_fee(minutes))
