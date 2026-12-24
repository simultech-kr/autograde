def item_total(price, quantity):
    # 한 품목의 금액을 반환하세요.
    return 0


def reward_points(total):
    # 총액의 5%를 규칙에 따라 한 번만 반올림하세요.
    return 0


n = int(input())
total = 0
for _ in range(n):
    price, quantity = map(int, input().split())
    total += item_total(price, quantity)

points = reward_points(total)
# 두 숫자에 각각 세 자리 구분 기호를 넣으세요.
print("TOTAL", total)
print("POINTS", points)
