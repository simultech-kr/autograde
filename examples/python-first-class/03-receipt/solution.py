def item_total(price, quantity):
    return price * quantity


def reward_points(total):
    whole, remainder = divmod(total, 20)
    if remainder >= 10:
        whole += 1
    return whole


n = int(input())
total = 0
for _ in range(n):
    price, quantity = map(int, input().split())
    total += item_total(price, quantity)

points = reward_points(total)
print(f"TOTAL {total:,}")
print(f"POINTS {points:,}")
