def read_quantity(text):
    # 정수 변환을 시도하고 허용 범위를 확인하세요.
    # 유효하면 수량을, 나머지는 None을 반환하세요.
    return None


total = 0
invalid = 0
for token in input().split():
    quantity = read_quantity(token)
    if quantity is None:
        invalid += 1
    else:
        total += quantity
print(total, invalid)
