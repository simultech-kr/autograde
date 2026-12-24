def order_total(americano, latte):
    # 두 음료의 가격을 합치고, 주문당 할인 조건을 적용하세요.
    # 계산한 금액을 정수로 반환하세요.
    return 0


n = int(input())
for _ in range(n):
    a, b = map(int, input().split())
    print(order_total(a, b))
