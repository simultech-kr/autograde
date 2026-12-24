def order_total(americano, latte):
    amount = 2500 * americano + 3500 * latte
    if americano + latte >= 3:
        amount -= 500
    return amount


n = int(input())
for _ in range(n):
    a, b = map(int, input().split())
    print(order_total(a, b))
