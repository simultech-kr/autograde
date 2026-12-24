def item_total(price, quantity):
    return price * quantity


def reward_points(total):
    return total // 20


n = int(input())
total = 0
for _ in range(n):
    price, quantity = map(int, input().split())
    total += item_total(price, quantity)

points = reward_points(total)
print(f"TOTAL {total:,}")
print(f"POINTS {points:,}")
